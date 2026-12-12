"""Kartaga tushgan pulni avtomatik taniydi.

Bank xabarlarini oddiy Telegram bot o'qiy olmaydi (botlar bir-birining xabarini ko'rmaydi), shuning uchun alohida
Telegram akkaunti sessiyasi ishlatiladi. Faqat PAY_BOT bilan yozishma o'qiladi, xabar matni saqlanmaydi va logga yozilmaydi.
Sessiyani bir marta payment_login.py yaratadi.
"""
import asyncio
import logging
import re
import time
from datetime import datetime, timedelta, timezone

from telethon import TelegramClient
from telethon.errors import AuthKeyError, UnauthorizedError

import billing
import db
from config import ADMIN_IDS, PAY_BOT, PAY_SESSION, TG_API_HASH, TG_API_ID
from i18n import tr

log = logging.getLogger(__name__)

FAST, SLOW = 10, 60      # kutilayotgan buyurtma bor / yo'q paytdagi oraliq, soniya
_last_ok = 0.0
_wake = asyncio.Event()
_polled = asyncio.Event()


class SessionLost(Exception):
    pass


def configured() -> bool:
    return bool(billing.enabled() and TG_API_ID and TG_API_HASH and PAY_SESSION.with_suffix(".session").exists())


def alive() -> bool:
    """Tinglovchi yaqinda muvaffaqiyatli ishlagan. Aks holda mijozga avtomatik tasdiq va'da qilinmaydi."""
    return time.time() - _last_ok < SLOW * 3


def new_client() -> TelegramClient:
    PAY_SESSION.parent.mkdir(parents=True, exist_ok=True)
    return TelegramClient(str(PAY_SESSION), TG_API_ID, TG_API_HASH, receive_updates=False)


# ---------- xabarni tahlil qilish ----------

_CUR = r"(?:UZS|so\W?m|сум|sum)\b"
_PLUS = re.compile(rf"^\W*?[➕+]\s*(\d[\d\s.,]*?)\s*{_CUR}", re.I)
_MINUS = re.compile(rf"^\W*?[➖−–-]\s*\d[\d\s.,]*\s*{_CUR}", re.I)
_REVERSAL = re.compile(r"отмен|возврат|сторно|bekor|qaytar|reversal|cancel|refund|declin|отклон|неуспеш|muvaffaqiyatsiz", re.I)


def parse_amount(s: str) -> int | None:
    """5 037,00 / 5.037,00 / 5,037.00 / 5037 -> 5037. Tiyinli yoki noaniq yozuv - None."""
    s = re.sub(r"\s", "", s)
    m = re.fullmatch(r"(\d{1,3}(?:[.,]\d{3})+|\d+)(?:[.,](\d{1,2}))?", s)
    if not m or (m[2] and int(m[2])):
        return None
    return int(re.sub(r"[.,]", "", m[1])) or None


def parse_income(text: str, cards) -> tuple[int, str] | None:
    """(summa, kartaning oxirgi 4 raqami). Shubha bo'lsa - None: noto'g'ri tasdiqdan ko'ra admin tekshirgani yaxshi."""
    if _REVERSAL.search(text):
        return None
    lines = text.splitlines()
    plus = [m for m in map(_PLUS.match, lines) if m]
    if len(plus) != 1 or any(_MINUS.match(x) for x in lines):
        return None
    mine = {n for n in re.findall(r"[*•xX·]\s*(\d{4})(?!\d)", text) if n in cards}
    amount = parse_amount(plus[0][1])
    return (amount, mine.pop()) if amount and len(mine) == 1 else None


# ---------- tinglash ----------

async def resolve(client):
    peer = await client.get_entity(PAY_BOT)
    if not getattr(peer, "bot", False):
        raise ValueError(f"PAY_BOT bot emas: {PAY_BOT}")
    return peer


async def poll_once(conn, client, peer, on_paid):
    """Oxirgi ko'rilgan xabardan keyingilarini ko'radi. Bot o'chiq turganda kelganlari ham shu yerda topiladi."""
    global _last_ok
    key = f"pay_last_id:{peer.id}"
    row = await db.fetchone(conn, "SELECT value FROM settings WHERE key=?", (key,))
    start = {"min_id": int(row["value"])} if row else \
        {"offset_date": datetime.now(timezone.utc) - timedelta(seconds=billing.MATCH_WINDOW)}
    async for m in client.iter_messages(peer, reverse=True, **start):
        if not m.out and m.sender_id == peer.id and not m.fwd_from:
            income = parse_income(m.raw_text or "", billing.CARDS)
            if income:
                amount, card = income
                kind, order = await billing.match_incoming(conn, f"{peer.id}:{m.id}", amount, m.date.timestamp(), card)
                log.info("income message=%s: %s order=%s", m.id, kind, order["id"] if order else None)
                if kind == "paid":
                    try:
                        await on_paid(order)
                    except Exception:
                        log.exception("notify order=%s", order["id"])  # pul hisoblangan, faqat xabar yetmagan
        await conn.execute("INSERT INTO settings VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                           (key, str(m.id)))
        await conn.commit()
    _last_ok = time.time()


async def check_now(timeout: float = 8):
    """To'lovni tekshirish tugmasi: navbatni kutmasdan tekshiradi."""
    if not alive():
        return
    _polled.clear()
    _wake.set()
    try:
        await asyncio.wait_for(_polled.wait(), timeout)
    except asyncio.TimeoutError:
        pass


async def _warn_admins(conn, bot):
    for admin in ADMIN_IDS:
        try:
            await bot.send_message(admin, tr(await db.get_lang(conn, admin), "adm_pay_lost"))
        except Exception:
            log.exception("pay_lost notify")


async def run(conn, bot, on_paid):
    global _last_ok
    client = new_client()
    peer = None
    try:
        while True:
            try:
                if not client.is_connected():
                    await client.connect()
                if peer is None:
                    if not await client.is_user_authorized():
                        raise SessionLost
                    peer = await resolve(client)
                    log.info("listening to @%s", PAY_BOT)
                await asyncio.wait_for(poll_once(conn, client, peer, on_paid), 60)
            except (SessionLost, UnauthorizedError, AuthKeyError) as e:
                _last_ok = 0.0
                log.error("payment session is not valid: %s", type(e).__name__)
                return await _warn_admins(conn, bot)
            except Exception as e:
                # Matnda bank ma'lumoti bo'lishi mumkin, shuning uchun faqat xato turi yoziladi
                log.warning("payment poll: %s", type(e).__name__)
            _polled.set()
            try:
                row = await db.fetchone(conn, "SELECT COUNT(*) n FROM orders WHERE status='pending' AND created>?",
                                        (time.time() - 3600,))
                await asyncio.wait_for(_wake.wait(), FAST if row["n"] else SLOW)
            except asyncio.TimeoutError:
                pass
            _wake.clear()
    finally:
        await client.disconnect()
