"""Admin paneli uchun hisob-kitob va loglar. Tugmalar va xabarlar bot.py da, sayt web.py da."""
import asyncio
import logging
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

import billing
import db
from config import ADMIN_IDS, BOT_TOKEN, DB_PATH, TASHKENT

log = logging.getLogger(__name__)
LOG_PATH = Path(DB_PATH).with_name("bot.log")
PAGE = 8
MAX_BONUS = 1_000_000

# Adminlarning o'z to'lovlari tushum emas. ID'lar config'da int ga aylantirilgan
_NOT_ADMIN = f"tg_id NOT IN ({','.join(map(str, sorted(ADMIN_IDS)))})"


async def _sum(conn, sql: str, args=()) -> int:
    return (await db.fetchone(conn, sql, args))["s"]


# ---------- moliya ----------

def period_starts() -> dict[str, float]:
    today = datetime.now(TASHKENT).replace(hour=0, minute=0, second=0, microsecond=0)
    return {"today": today.timestamp(), "week": (today - timedelta(days=6)).timestamp(),
            "month": (today - timedelta(days=29)).timestamp(), "all": float("-inf")}


async def finance(conn) -> dict:
    """Foyda = tushum (to'langan buyurtmalar) - xarajat. Bonus pul emas, shuning uchun tushumga kirmaydi."""
    out = {}
    for name, since in period_starts().items():
        income = await _sum(conn, f"SELECT COALESCE(SUM(pay_amount), 0) s FROM orders WHERE status='paid' AND {_NOT_ADMIN} "
                                  "AND COALESCE(paid_at, created)>=?", (since,))
        spent = await _sum(conn, "SELECT COALESCE(SUM(amount), 0) s FROM expenses WHERE ts>=?", (since,))
        out[name] = (income, spent, income - spent)
    row = await db.fetchone(conn, f"SELECT COUNT(*) n, COALESCE(SUM(amount), 0) s FROM charges WHERE status='done' AND {_NOT_ADMIN}")
    out["booked_n"], out["booked"] = row["n"], row["s"]
    out["bonus"] = await _sum(conn, f"SELECT COALESCE(SUM(amount), 0) s FROM bonuses WHERE {_NOT_ADMIN}")
    held = await _sum(conn, f"SELECT COALESCE(SUM(amount), 0) s FROM charges WHERE status='held' AND {_NOT_ADMIN}")
    subs = await _sum(conn, f"SELECT COALESCE(SUM(amount), 0) s FROM subs WHERE {_NOT_ADMIN}")
    out["left"] = out["all"][0] + out["bonus"] - out["booked"] - held - subs
    return out


async def daily(conn, days: int) -> list[tuple[str, int]]:
    """Kunlik tushum: [("26.11.2026", so'm)], eskisidan yangisiga."""
    today = datetime.now(TASHKENT).replace(hour=0, minute=0, second=0, microsecond=0)
    out = {f"{today - timedelta(days=i):%d.%m.%Y}": 0 for i in reversed(range(days))}
    for r in await db.fetchall(conn, f"SELECT pay_amount, COALESCE(paid_at, created) ts FROM orders WHERE status='paid' AND {_NOT_ADMIN} "
                                     "AND COALESCE(paid_at, created)>=?", ((today - timedelta(days=days - 1)).timestamp(),)):
        day = f"{datetime.fromtimestamp(r['ts'], TASHKENT):%d.%m.%Y}"
        if day in out:
            out[day] += r["pay_amount"]
    return list(out.items())


def parse_expense(text: str) -> tuple[int, str] | None:
    """"60 000 server" -> (60000, "server")."""
    m = re.fullmatch(r"(\d[\d .,]*?)\s+([^\d\s].*)", text.strip(), re.S)
    amount = m and billing.parse_topup(m[1])
    return (amount, " ".join(m[2].split())[:60]) if amount else None


async def add_expense(conn, amount: int, note: str):
    await conn.execute("INSERT INTO expenses (amount, note, ts) VALUES (?, ?, ?)", (amount, note, time.time()))
    await conn.commit()


async def last_expenses(conn, limit: int = 8):
    return await db.fetchall(conn, "SELECT * FROM expenses ORDER BY id DESC LIMIT ?", (limit,))


async def delete_expense(conn, expense_id: int):
    await conn.execute("DELETE FROM expenses WHERE id=?", (expense_id,))
    await conn.commit()


# ---------- foydalanuvchilar ----------

def user_name(u) -> str:
    """Ism va username. Ikkalasi ham noma'lum bo'lsa, odamlarni ajratish uchun ID'ning oxirgi 4 raqami."""
    if u["name"] and u["username"]:
        return f"{u['name']} (@{u['username']})"
    return u["name"] or (f"@{u['username']}" if u["username"] else f"Nomsiz …{str(u['tg_id'])[-4:]}")


async def display_name(conn, tg_id: int) -> str:
    u = await db.fetchone(conn, "SELECT * FROM users WHERE tg_id=?", (tg_id,))
    return user_name(u or {"name": None, "username": None, "tg_id": tg_id})


async def fill_profiles(conn, bot):
    """Ismi noma'lum foydalanuvchilarni Telegram'dan oladi. Shu botni hech ochmaganlar topilmaydi."""
    missing = 0
    for u in await db.fetchall(conn, "SELECT tg_id FROM users WHERE name IS NULL"):
        try:
            chat = await bot.get_chat(u["tg_id"])
            await db.save_profile(conn, u["tg_id"], chat.full_name, chat.username)
        except Exception as e:
            missing += 1
            log.info("profile not available: %s", type(e).__name__)
        await asyncio.sleep(0.1)
    if missing:
        log.info("profiles without a name: %s", missing)


async def user_page(conn, page: int, q: str = "", size: int = PAGE):
    """(foydalanuvchilar, jami soni). q - ism, username yoki ID bo'lagi."""
    where, args = "", ()
    if q:
        like = "%" + re.sub(r"([\\%_])", r"\\\1", q.lstrip("@")) + "%"
        where = "WHERE (u.name LIKE ? ESCAPE '\\' OR u.username LIKE ? ESCAPE '\\' OR CAST(u.tg_id AS TEXT) LIKE ? ESCAPE '\\') "
        args = (like, like, like)
    total = (await db.fetchone(conn, f"SELECT COUNT(*) n FROM users u {where}", args))["n"]
    rows = await db.fetchall(
        conn, "SELECT u.*, (SELECT COALESCE(SUM(pay_amount), 0) FROM orders o WHERE o.tg_id=u.tg_id AND o.status='paid') paid "
              f"FROM users u {where}ORDER BY paid DESC, u.tg_id LIMIT ? OFFSET ?", (*args, size, page * size))
    return rows, total


async def find_user(conn, text: str):
    q = text.strip().lstrip("@")
    if q.isascii() and q.isdigit():
        return await db.fetchone(conn, "SELECT * FROM users WHERE tg_id=?", (int(q),)) if len(q) < 19 else None
    return await db.fetchone(conn, "SELECT * FROM users WHERE username=? COLLATE NOCASE", (q,)) if q else None


async def user_stats(conn, tg_id: int) -> dict | None:
    u = await db.fetchone(conn, "SELECT * FROM users WHERE tg_id=?", (tg_id,))
    if not u:
        return None
    one = (tg_id,)
    return {
        "user": u, "shops": [s["title"] for s in await db.list_shops(conn, tg_id)], "bal": await billing.balance(conn, tg_id),
        "active": await _sum(conn, "SELECT COUNT(*) s FROM tasks WHERE tg_id=? AND status IN ('active','auth','unpaid')", one),
        "booked": await _sum(conn, "SELECT COUNT(*) s FROM charges WHERE tg_id=? AND status='done'", one),
        "paid": await _sum(conn, "SELECT COALESCE(SUM(pay_amount), 0) s FROM orders WHERE tg_id=? AND status='paid'", one),
        "bonus": await _sum(conn, "SELECT COALESCE(SUM(amount), 0) s FROM bonuses WHERE tg_id=?", one),
        "spent": await _sum(conn, "SELECT COALESCE(SUM(amount), 0) s FROM charges WHERE tg_id=? AND status='done'", one)
        + await _sum(conn, "SELECT COALESCE(SUM(amount), 0) s FROM subs WHERE tg_id=?", one),
    }


def parse_bonus(text: str) -> int | None:
    """"5000" - berish, "-5000" - qaytarib olish."""
    s = text.strip()
    n = billing.parse_topup(s[1:] if s.startswith("-") else s)
    if not n or n > MAX_BONUS:
        return None
    return -n if s.startswith("-") else n


# ---------- olib berilgan vaqtlar ----------

async def bookings(conn, page: int = 0, size: int = PAGE, tg_id: int | None = None):
    """(yozuvlar, jami soni), yangisi birinchi."""
    where, args = ("WHERE b.tg_id=?", (tg_id,)) if tg_id is not None else ("", ())
    total = (await db.fetchone(conn, f"SELECT COUNT(*) n FROM bookings b {where}", args))["n"]
    rows = await db.fetchall(
        conn, f"SELECT b.*, u.name, u.username FROM bookings b LEFT JOIN users u ON u.tg_id=b.tg_id {where} "
              "ORDER BY COALESCE(b.ts, 0) DESC, b.id DESC LIMIT ? OFFSET ?", (*args, size, page * size))
    return rows, total


# ---------- amallar va loglar ----------

async def events(conn, limit: int = 20):
    """Oxirgi pul amallari: to'lov, yechim, bonus."""
    return await db.fetchall(
        conn, "SELECT e.*, u.name, u.username FROM ("
              "SELECT 'paid' kind, tg_id, pay_amount amount, COALESCE(paid_at, created) ts FROM orders WHERE status='paid' "
              "UNION ALL SELECT 'charge', tg_id, amount, ts FROM charges WHERE status='done' "
              "UNION ALL SELECT 'bonus', tg_id, amount, ts FROM bonuses) e "
              "LEFT JOIN users u ON u.tg_id=e.tg_id ORDER BY e.ts DESC LIMIT ?", (limit,))


_RECORD = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d+ (\w+) ")


def read_log(errors: bool, path: Path | None = None, size: int = 3000, limit: int = 40) -> str:
    """Logning oxiri. errors - faqat WARNING va undan jiddiylari: sarlavha va xatoning oxirgi qatori."""
    path = path or LOG_PATH
    if not path.exists():
        return ""
    with path.open("rb") as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 400_000))
        lines = f.read().decode("utf-8", "replace").replace(BOT_TOKEN, "***").splitlines()
    if errors:
        records = []
        for line in lines:
            if _RECORD.match(line):
                records.append([line])
            elif records and line.strip():
                records[-1][1:] = [line]
        lines = [x for r in records if _RECORD.match(r[0])[1] in ("WARNING", "ERROR", "CRITICAL") for x in r]
    return "\n".join(x[:300] for x in lines[-limit:])[-size:]
