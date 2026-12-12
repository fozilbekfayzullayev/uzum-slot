"""Balans va to'lovlar.

Balans alohida saqlanmaydi: to'langan buyurtmalar va bonuslar yig'indisi minus (ushlab turilgan + yechilgan) to'lovlar
va obunalar. SUB > 0 bo'lsa, kuzatuv uchun oylik obuna kerak, band qilishda pul yechilmaydi. Obunadan oldin ochilgan
(legacy) kuzatuvlar uchun eski tartib: har band qilish uchun PRICE, faqat u Uzum'da tekshirilgandan keyin yechiladi.
"""
import asyncio
import re
import time
from datetime import datetime

import db
from config import ADMIN_IDS, PAY_CARD, PRICE_BOOKING, SUB_DAYS, SUB_PRICE, TASHKENT

PRICE = PRICE_BOOKING
SUB, SUB_DAYS = SUB_PRICE, SUB_DAYS
DAY = 86400


def parse_cards(text: str) -> dict[str, str]:
    """Oxirgi 4 raqam -> karta. Bank xabarida faqat oxirgi 4 raqam bo'ladi, shuning uchun ular takrorlanmasligi shart."""
    cards = {}
    for part in filter(str.strip, text.split(",")):
        digits = "".join(part.split())
        if not (digits.isascii() and digits.isdigit() and len(digits) == 16):
            raise ValueError("PAY_CARD: har bir karta 16 ta raqam bo'lsin, kartalar orasida vergul")
        if digits[-4:] in cards:
            raise ValueError("PAY_CARD: ikki kartaning oxirgi 4 raqami bir xil, bittasini almashtiring")
        cards[digits[-4:]] = " ".join(digits[i:i + 4] for i in range(0, 16, 4))
    return cards


CARDS = parse_cards(PAY_CARD)
ORDER_MINUTES = 10        # mijozga aytiladigan muddat
RESERVE = 20 * 60         # summa shu vaqt band turadi: biroz kechikkan to'lov ham o'z egasini topadi
MATCH_WINDOW = 86400      # bot o'chiq turgandan keyin qancha orqadagi xabarlar ko'riladi
MIN_TOPUP, MAX_TOPUP = 1000, 10_000_000
MAX_ORDERS_PER_DAY = 10
_lock = asyncio.Lock()


def enabled() -> bool:
    return (PRICE > 0 or SUB > 0) and bool(CARDS)


def subscription() -> bool:
    return SUB > 0 and bool(CARDS)


def is_free(tg_id: int) -> bool:
    return not enabled() or tg_id in ADMIN_IDS


def money(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def packages() -> list[int]:
    return [SUB, 2 * SUB] if subscription() else [20_000, 30_000, 40_000, 50_000]


def fmt_day(ts: float) -> str:
    return datetime.fromtimestamp(ts, TASHKENT).strftime("%d.%m.%Y")


def parse_topup(text: str) -> int | None:
    """"25000", "25 000", "25.000" -> 25000; chegaradan tashqari yoki tushunarsiz - None."""
    s = "".join(text.split())
    if not re.fullmatch(r"\d{1,9}|\d{1,3}([.,]\d{3})+", s, re.ASCII):
        return None
    n = int(re.sub(r"[.,]", "", s))
    return n if MIN_TOPUP <= n <= MAX_TOPUP else None


async def balance(conn, tg_id: int) -> int:
    row = await db.fetchone(
        conn, "SELECT (SELECT COALESCE(SUM(pay_amount), 0) FROM orders WHERE tg_id=? AND status='paid') + "
              "(SELECT COALESCE(SUM(amount), 0) FROM bonuses WHERE tg_id=?) - "
              "(SELECT COALESCE(SUM(amount), 0) FROM charges WHERE tg_id=? AND status IN ('held','done')) - "
              "(SELECT COALESCE(SUM(amount), 0) FROM subs WHERE tg_id=?) b", (tg_id, tg_id, tg_id, tg_id))
    return row["b"]


# ---------- buyurtmalar ----------

class AmountBusy(Exception):
    """Shu summani hamma kartada boshqa mijozlar kutyapti: yana bittasi to'lasa, kimniki ekanini bilib bo'lmaydi."""

    def __init__(self, wait: float, free: int):
        self.minutes, self.free = int(wait // 60) + 1, free


async def create_order(conn, tg_id: int, amount: int):
    """Aynan so'ralgan summaga buyurtma. Bitta karta va summani bir vaqtda faqat bitta mijoz kutadi. None - kunlik limit."""
    async with _lock:
        now = time.time()
        mine = await db.fetchone(
            conn, "SELECT * FROM orders WHERE tg_id=? AND pay_amount=? AND status='pending' AND created>? ORDER BY id DESC",
            (tg_id, amount, now - ORDER_MINUTES * 60 + 180))
        if mine and mine["card"] in CARDS:
            return mine
        n = await db.fetchone(conn, "SELECT COUNT(*) n FROM orders WHERE tg_id=? AND created>?", (tg_id, now - 86400))
        if n["n"] >= MAX_ORDERS_PER_DAY:
            return None
        busy = {(r["card"], r["pay_amount"]): r["t"] for r in await db.fetchall(
            conn, "SELECT card, pay_amount, MAX(created) t FROM orders WHERE status='pending' AND tg_id<>? AND created>? "
                  "GROUP BY card, pay_amount", (tg_id, now - RESERVE))}

        def since(card, a):  # kartasi yozilmagan eski buyurtma hamma kartani band qiladi
            return max(busy.get((card, a), 0), busy.get((None, a), 0))

        free = [c for c in CARDS if not since(c, amount)]
        if not free:
            wait = min(since(c, amount) for c in CARDS) + RESERVE - now
            raise AmountBusy(wait, next(a for a in range(amount + 1, amount + len(busy) + 2) if any(not since(c, a) for c in CARDS)))
        # Kartalar navbat bilan beriladi: eng uzoq ishlatilmagani birinchi
        used = {r["card"]: r["id"] for r in await db.fetchall(conn, "SELECT card, MAX(id) id FROM orders GROUP BY card")}
        cur = await conn.execute("INSERT INTO orders (tg_id, pay_amount, card, status, created) VALUES (?, ?, ?, 'pending', ?)",
                                 (tg_id, amount, min(free, key=lambda c: used.get(c, 0)), now))
        await conn.commit()
        return await get_order(conn, cur.lastrowid)


def minutes_left(order) -> int:
    return max(1, round((order["created"] + ORDER_MINUTES * 60 - time.time()) / 60))


async def get_order(conn, order_id: int, tg_id: int | None = None):
    if tg_id is None:
        return await db.fetchone(conn, "SELECT * FROM orders WHERE id=?", (order_id,))
    return await db.fetchone(conn, "SELECT * FROM orders WHERE id=? AND tg_id=?", (order_id, tg_id))


async def mark_paid(conn, order_id: int, how: str) -> bool:
    """True faqat birinchi marta: ikki marta tasdiqlansa, balans ikki marta oshmaydi."""
    # Faqat kutilayotgan buyurtma: bekor qilingani eski tugma yoki kechikkan xabar bilan qayta to'lanmasin
    cur = await conn.execute("UPDATE orders SET status='paid', paid_at=?, paid_by=? WHERE id=? AND status='pending'",
                             (time.time(), how, order_id))
    await conn.commit()
    return cur.rowcount == 1


async def claim_review(conn, order_id: int) -> bool:
    """Adminga bitta buyurtma haqida bir marta yoziladi."""
    cur = await conn.execute("UPDATE orders SET review=1 WHERE id=? AND review=0 AND status='pending'", (order_id,))
    await conn.commit()
    return cur.rowcount == 1


async def match_incoming(conn, source_id: str, amount: int, ts: float, card: str):
    """Kartaga tushgan pulni buyurtmaga bog'laydi.

    Qaytaradi: ("duplicate" | "unmatched" | "paid", order | None). source_id bank xabarining noyob belgisi:
    bitta xabar qayta kelsa ham ikkinchi marta hisoblanmaydi.
    """
    async with _lock:
        if await db.fetchone(conn, "SELECT 1 FROM incoming WHERE source_id=?", (source_id,)):
            return "duplicate", None
        rows = await db.fetchall(
            conn, "SELECT * FROM orders WHERE pay_amount=? AND (card=? OR card IS NULL) AND status='pending' "
                  "AND created BETWEEN ? AND ? ORDER BY id", (amount, card, ts - RESERVE, ts + 10))
        # Bitta mijozning bir xil ikki buyurtmasi bo'lishi mumkin; har xil mijozlarniki bo'lsa - admin hal qiladi
        order_id = rows[0]["id"] if len({r["tg_id"] for r in rows}) == 1 else None
        # Xabar va buyurtma bitta commit bilan yoziladi: orada bot o'chsa, to'lov yo'qolib qolmaydi
        await conn.execute("INSERT INTO incoming (source_id, amount, ts, order_id, card) VALUES (?, ?, ?, ?, ?)",
                           (source_id, amount, ts, order_id, card))
        if order_id is None:
            await conn.commit()
            return "unmatched", None
        if not await mark_paid(conn, order_id, "auto"):
            return "unmatched", None
        return "paid", await get_order(conn, order_id)


async def unmatched(conn, order):
    """Shu summadagi, egasi topilmagan tushumlar (buyurtmadan keyingilari)."""
    return await db.fetchall(
        conn, "SELECT * FROM incoming WHERE amount=? AND order_id IS NULL AND ts>? AND (card=? OR card IS NULL OR ? IS NULL) ORDER BY ts",
        (order["pay_amount"], order["created"] - 10, order["card"], order["card"]))


async def claim_incoming(conn, order):
    """Admin tasdiqlagan tushum boshqa buyurtma uchun ham ko'rsatilmasin."""
    rows = await unmatched(conn, order)
    if rows:
        await conn.execute("UPDATE incoming SET order_id=? WHERE source_id=?", (order["id"], rows[0]["source_id"]))
        await conn.commit()


# ---------- bonus ----------

async def give_bonus(conn, key: str, tg_id: int, amount: int, admin_id: int) -> str:
    """ok | duplicate | low. Qaytarib olishda (manfiy summa) balans noldan pastga tushmaydi."""
    async with _lock:
        if await db.fetchone(conn, "SELECT 1 FROM bonuses WHERE key=?", (key,)):
            return "duplicate"
        if amount < 0 and await balance(conn, tg_id) + amount < 0:
            return "low"
        await conn.execute("INSERT INTO bonuses (key, tg_id, amount, admin_id, ts) VALUES (?, ?, ?, ?, ?)",
                           (key, tg_id, amount, admin_id, time.time()))
        await conn.commit()
        return "ok"


# ---------- obuna ----------

async def sub_until(conn, tg_id: int) -> float:
    """Obuna tugash vaqti (unix). Obuna yo'q yoki tugagan bo'lsa - 0."""
    row = await db.fetchone(conn, "SELECT MAX(end) e FROM subs WHERE tg_id=?", (tg_id,))
    return row["e"] if row and row["e"] and row["e"] > time.time() else 0


async def buy_sub(conn, tg_id: int) -> tuple[float, int]:
    """Balansdan obuna oladi: (tugash vaqti, 0). Balans yetmasa: (0, yetmagan summa).
    Faol obuna bo'lsa, tugash sanasidan uzaytiriladi."""
    async with _lock:
        bal = await balance(conn, tg_id)
        if bal < SUB:
            return 0, SUB - bal
        now = time.time()
        start = max(now, await sub_until(conn, tg_id))
        end = start + SUB_DAYS * DAY
        await conn.execute("INSERT INTO subs (tg_id, start, end, amount, ts) VALUES (?, ?, ?, ?, ?)", (tg_id, start, end, SUB, now))
        await conn.commit()
        return end, 0


async def due_reminders(conn) -> list[tuple[int, float]]:
    """Obunasi 3 kun va 1 kun ichida tugaydiganlar: [(tg_id, tugash)]. Har bir eslatma bir marta."""
    now, out = time.time(), []
    rows = await db.fetchall(conn, "SELECT s.* FROM subs s JOIN (SELECT tg_id, MAX(end) e FROM subs GROUP BY tg_id) m "
                                   "ON m.tg_id=s.tg_id AND m.e=s.end WHERE s.end>? AND s.end<=?", (now, now + 3 * DAY))
    for r in rows:
        level = 1 if r["end"] - now <= DAY else 3
        if is_free(r["tg_id"]) or r["warned"] == 1 or r["warned"] == level:
            continue
        await conn.execute("UPDATE subs SET warned=? WHERE id=?", (level, r["id"]))
        out.append((r["tg_id"], r["end"]))
    await conn.commit()
    return out


# ---------- band qilish uchun to'lov ----------

async def can_watch(conn, tg_id: int, legacy: bool = True) -> bool:
    """Obuna bo'lsa - faol obuna kerak. Eski (legacy) kuzatuvga yoki obunasiz tartibda balans bitta band qilishga yetsin."""
    if is_free(tg_id):
        return True
    if subscription():
        if await sub_until(conn, tg_id):
            return True
        if not legacy or PRICE <= 0:
            return False
    return await balance(conn, tg_id) >= PRICE


async def hold(conn, tg_id: int, task_id: int, invoice_id: int, legacy: bool = True) -> bool:
    """Band qilishdan oldin pulni ushlab turadi. False - balans yoki obuna yo'q. Faol obunada pul yechilmaydi."""
    if is_free(tg_id):
        return True
    if subscription():
        if await sub_until(conn, tg_id):
            return True
        if not legacy or PRICE <= 0:
            return False
    async with _lock:
        if await db.fetchone(conn, "SELECT 1 FROM charges WHERE task_id=? AND status='held'", (task_id,)):
            return True
        if await balance(conn, tg_id) < PRICE:
            return False
        await conn.execute("INSERT INTO charges (tg_id, task_id, invoice_id, amount, status, ts) VALUES (?, ?, ?, ?, 'held', ?)",
                           (tg_id, task_id, invoice_id, PRICE, time.time()))
        await conn.commit()
        return True


async def settle(conn, task_id: int, ok: bool) -> bool:
    """Tekshirilgan band qilishda yechadi, aks holda ushlangan pulni qaytaradi."""
    cur = await conn.execute("UPDATE charges SET status=? WHERE task_id=? AND status='held'",
                             ("done" if ok else "released", task_id))
    await conn.commit()
    return cur.rowcount == 1


async def release_stale(conn):
    """Bot o'chib qolganda ushlab turilgan pullar mijozga qaytadi."""
    await conn.execute("UPDATE charges SET status='released' WHERE status='held'")
    await conn.commit()
