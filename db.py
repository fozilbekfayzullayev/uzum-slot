import asyncio
import time

import aiosqlite
from cryptography.fernet import Fernet

from config import DB_PATH, ENCRYPTION_KEY, SUB_PRICE

_fernet = Fernet(ENCRYPTION_KEY.encode())

# users -> accounts (Uzum logini) -> shops -> tasks
# accounts.tg_id = 0 - xizmat akkaunti: sotuvchilar uni do'koniga xodim qilib qo'shadi
SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    tg_id INTEGER PRIMARY KEY,
    lang TEXT,
    name TEXT,                              -- Telegram'dagi ism va username, admin paneli uchun
    username TEXT
);
CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id INTEGER NOT NULL,
    label TEXT NOT NULL,
    access_enc TEXT NOT NULL,
    refresh_enc TEXT NOT NULL,
    expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS shops (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id INTEGER NOT NULL,
    account_id INTEGER NOT NULL,
    shop_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    verified INTEGER NOT NULL DEFAULT 1,   -- 0: xodim huquqi olib tashlangan
    UNIQUE (tg_id, shop_id)
);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id INTEGER NOT NULL,
    shop_ref INTEGER,                      -- shops.id
    invoice_id INTEGER NOT NULL,
    invoice_number TEXT,
    stock_id INTEGER,
    pool_source TEXT NOT NULL DEFAULT 'FULLFILMENT',
    deadline_ms INTEGER NOT NULL,
    days TEXT,                             -- 2026-11-26,2026-11-28; bo'sh - deadline_ms gacha hamma kun
    mode TEXT NOT NULL DEFAULT 'notify',   -- notify | book
    status TEXT NOT NULL DEFAULT 'active', -- active | auth | unpaid | booked | stopped | error
    last_slot_ms INTEGER,
    booked_ms INTEGER,                     -- nakladnoyning joriy vaqti
    fail_slot_ms INTEGER,                  -- band qilib bo'lmagani haqida xabar berilgan vaqt
    next_check REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS attempts (       -- do'konni ulashdagi muvaffaqiyatsiz urinishlar
    tg_id INTEGER NOT NULL,
    shop_id INTEGER NOT NULL,
    ts REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS orders (         -- balansni to'ldirish
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id INTEGER NOT NULL,
    pay_amount INTEGER NOT NULL,            -- so'm
    card TEXT,                              -- kartaning oxirgi 4 raqami
    status TEXT NOT NULL,                   -- pending | paid
    created REAL NOT NULL,
    paid_at REAL,
    paid_by TEXT,                           -- auto | admin:<tg_id>
    review INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS incoming (       -- kartaga tushgan pullar (xabar matni saqlanmaydi)
    source_id TEXT PRIMARY KEY,
    amount INTEGER NOT NULL,
    ts REAL NOT NULL,
    order_id INTEGER,
    card TEXT
);
CREATE TABLE IF NOT EXISTS charges (        -- band qilish uchun yechimlar
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id INTEGER NOT NULL,
    task_id INTEGER,
    invoice_id INTEGER NOT NULL,
    amount INTEGER NOT NULL,
    status TEXT NOT NULL,                   -- held | done | released
    ts REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS subs (           -- oylik obunalar, balansdan olinadi
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id INTEGER NOT NULL,
    start REAL NOT NULL,
    end REAL NOT NULL,
    amount INTEGER NOT NULL,
    ts REAL NOT NULL,
    warned INTEGER NOT NULL DEFAULT 0       -- tugashi haqida eslatma: 0 - yo'q, 3 - 3 kun oldin, 1 - 1 kun oldin
);
CREATE TABLE IF NOT EXISTS bonuses (        -- admin bergan bonuslar (manfiy - qaytarib olingan)
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL UNIQUE,               -- tasdiq tugmasi ikki marta bosilsa ham bir marta yoziladi
    tg_id INTEGER NOT NULL,
    amount INTEGER NOT NULL,
    admin_id INTEGER NOT NULL,
    ts REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS bookings (       -- bot olib bergan vaqtlar, tekin (admin) bo'lganlari ham
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER,
    tg_id INTEGER NOT NULL,
    shop_id INTEGER,
    shop_title TEXT,                        -- do'kon keyin botdan olib tashlansa ham ko'rinsin
    invoice_number TEXT NOT NULL,
    slot_ms INTEGER NOT NULL,
    old_ms INTEGER,                         -- oldingi vaqti, bo'lmasa bo'sh
    amount INTEGER NOT NULL DEFAULT 0,      -- yechilgan summa
    verified INTEGER,                       -- 1 - Uzum'da tekshirildi, 0 - yo'q, bo'sh - eski yozuv
    ts REAL                                 -- qachon olindi, bo'sh - noma'lum (eski yozuv)
);
CREATE TABLE IF NOT EXISTS expenses (       -- xarajatlar (foydani hisoblash uchun)
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    amount INTEGER NOT NULL,
    note TEXT NOT NULL,
    ts REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS broadcasts (     -- admin hammaga yuborgan xabarlar
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    admin_id INTEGER NOT NULL,
    chat_id INTEGER NOT NULL,               -- asl xabar shu chatda turadi, mijozlarga nusxasi ketadi
    msg_id INTEGER NOT NULL,
    status TEXT NOT NULL,                   -- sending | done | lost (asl xabar o'chirilgan)
    created REAL NOT NULL,
    finished REAL,
    UNIQUE (chat_id, msg_id)                -- tasdiq tugmasi ikki marta bosilsa ham bir marta tarqatiladi
);
CREATE TABLE IF NOT EXISTS broadcast_sent (
    bc_id INTEGER NOT NULL,
    tg_id INTEGER NOT NULL,
    result TEXT NOT NULL,                   -- ok | blocked | failed
    PRIMARY KEY (bc_id, tg_id)
);
"""

SERVICE_TG_ID = 0

# Eski bazalarga yetishmagan ustunlar
COLUMNS = {
    "orders": {"card": "TEXT"},
    "incoming": {"card": "TEXT"},
    "users": {"lang": "TEXT", "name": "TEXT", "username": "TEXT"},
    "shops": {"verified": "INTEGER NOT NULL DEFAULT 1"},
    "tasks": {"booked_ms": "INTEGER", "invoice_number": "TEXT", "shop_ref": "INTEGER", "fail_slot_ms": "INTEGER", "days": "TEXT",
              "legacy": "INTEGER NOT NULL DEFAULT 0"},
}


def enc(s: str) -> str:
    return _fernet.encrypt(s.encode()).decode()


def dec(s: str) -> str:
    return _fernet.decrypt(s.encode()).decode()


async def fetchone(conn, sql, args=()):
    async with conn.execute(sql, args) as cur:
        return await cur.fetchone()


async def fetchall(conn, sql, args=()):
    async with conn.execute(sql, args) as cur:
        return await cur.fetchall()


async def connect() -> aiosqlite.Connection:
    conn = await aiosqlite.connect(DB_PATH)
    conn.row_factory = aiosqlite.Row
    await conn.executescript(SCHEMA)
    for table, cols in COLUMNS.items():
        have = {r["name"] for r in await fetchall(conn, f"PRAGMA table_info({table})")}
        for name, typ in cols.items():
            if name not in have:
                await conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {typ}")
    await _migrate_single_shop(conn)
    await _migrate_charges(conn)
    await _fill_bookings(conn)
    await _mark_legacy(conn)
    await conn.commit()
    return conn


async def _mark_legacy(conn):
    """Obuna yoqilgan birinchi ishga tushishda ochiq turgan kuzatuvlar eski narxda (har band qilish uchun) tugaydi."""
    if not SUB_PRICE or await fetchone(conn, "SELECT 1 FROM settings WHERE key='subs_started'"):
        return
    await conn.execute("UPDATE tasks SET legacy=1 WHERE status IN ('active','auth','unpaid','error')")
    await conn.execute("INSERT INTO settings VALUES ('subs_started', ?)", (str(int(time.time())),))


async def _fill_bookings(conn):
    """Bir marta: bookings jadvalidan oldin band qilinganlar. Olingan payti faqat pul yechilgan bo'lsa ma'lum."""
    if await fetchone(conn, "SELECT 1 FROM settings WHERE key='bookings_filled'"):
        return
    await conn.execute(
        "INSERT INTO bookings (task_id, tg_id, shop_id, shop_title, invoice_number, slot_ms, amount, verified, ts) "
        "SELECT t.id, t.tg_id, s.shop_id, s.title, COALESCE(t.invoice_number, t.invoice_id), t.booked_ms, COALESCE(c.amount, 0), "
        "CASE WHEN c.id IS NULL THEN NULL ELSE 1 END, c.ts FROM tasks t LEFT JOIN shops s ON s.id=t.shop_ref "
        "LEFT JOIN charges c ON c.task_id=t.id AND c.status='done' "
        "WHERE t.mode='book' AND t.booked_ms IS NOT NULL AND t.booked_ms=t.last_slot_ms")
    await conn.execute("INSERT INTO settings VALUES ('bookings_filled', '1')")


async def _migrate_charges(conn):
    """Eski sxemada bitta nakladnoyga bitta yechim bor edi."""
    if "task_id" in {r["name"] for r in await fetchall(conn, "PRAGMA table_info(charges)")}:
        return
    await conn.executescript("""
        BEGIN;
        ALTER TABLE charges RENAME TO charges_old;
        CREATE TABLE charges (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tg_id INTEGER NOT NULL,
            task_id INTEGER,
            invoice_id INTEGER NOT NULL,
            amount INTEGER NOT NULL,
            status TEXT NOT NULL,
            ts REAL NOT NULL
        );
        INSERT INTO charges (tg_id, invoice_id, amount, status, ts) SELECT tg_id, invoice_id, amount, status, ts FROM charges_old;
        DROP TABLE charges_old;
        COMMIT;
    """)


async def _migrate_single_shop(conn):
    """Eski sxema: token va bitta do'kon users jadvalida edi."""
    have = {r["name"] for r in await fetchall(conn, "PRAGMA table_info(users)")}
    if "access_enc" not in have:
        return
    for u in await fetchall(conn, "SELECT * FROM users WHERE access_enc IS NOT NULL AND refresh_enc IS NOT NULL"):
        cur = await conn.execute(
            "INSERT INTO accounts (tg_id, label, access_enc, refresh_enc, expires_at) VALUES (?, 'Uzum', ?, ?, ?)",
            (u["tg_id"], u["access_enc"], u["refresh_enc"], u["expires_at"] or 0))
        if u["shop_id"]:
            shop = await conn.execute(
                "INSERT INTO shops (tg_id, account_id, shop_id, title) VALUES (?, ?, ?, ?)",
                (u["tg_id"], cur.lastrowid, u["shop_id"], str(u["shop_id"])))
            await conn.execute("UPDATE tasks SET shop_ref=? WHERE tg_id=? AND shop_ref IS NULL",
                               (shop.lastrowid, u["tg_id"]))
        await conn.execute("UPDATE users SET access_enc=NULL, refresh_enc=NULL WHERE tg_id=?", (u["tg_id"],))


# ---------- users ----------

async def get_lang(conn, tg_id: int) -> str | None:
    row = await fetchone(conn, "SELECT lang FROM users WHERE tg_id=?", (tg_id,))
    return row["lang"] if row else None


async def set_lang(conn, tg_id: int, lang: str):
    await conn.execute("INSERT INTO users (tg_id, lang) VALUES (?, ?) ON CONFLICT(tg_id) DO UPDATE SET lang=excluded.lang",
                       (tg_id, lang))
    await conn.commit()


async def save_profile(conn, tg_id: int, name: str, username: str | None):
    u = await fetchone(conn, "SELECT name, username FROM users WHERE tg_id=?", (tg_id,))
    if u and (u["name"], u["username"]) != (name, username):
        await conn.execute("UPDATE users SET name=?, username=? WHERE tg_id=?", (name, username, tg_id))
        await conn.commit()


# ---------- accounts ----------

async def add_account(conn, tg_id: int, label: str, access: str, refresh: str, expires_at: int) -> int:
    cur = await conn.execute(
        "INSERT INTO accounts (tg_id, label, access_enc, refresh_enc, expires_at) VALUES (?, ?, ?, ?, ?)",
        (tg_id, label, enc(access), enc(refresh), expires_at))
    await conn.commit()
    return cur.lastrowid


async def save_tokens(conn, account_id: int, access: str, refresh: str, expires_at: int):
    await conn.execute("UPDATE accounts SET access_enc=?, refresh_enc=?, expires_at=? WHERE id=?",
                       (enc(access), enc(refresh), expires_at, account_id))
    await conn.commit()


async def get_account(conn, account_id: int, tg_id: int | None = None):
    if tg_id is None:
        return await fetchone(conn, "SELECT * FROM accounts WHERE id=?", (account_id,))
    return await fetchone(conn, "SELECT * FROM accounts WHERE id=? AND tg_id=?", (account_id, tg_id))


async def list_accounts(conn, tg_id: int):
    return await fetchall(conn, "SELECT * FROM accounts WHERE tg_id=? ORDER BY id", (tg_id,))


async def attach_shops(conn, tg_id: int, account_id: int, shops: list[tuple[int, str]]):
    """Do'konlarni akkauntga biriktiradi. Qayta ulashda do'konsiz qolgan eski akkaunt o'chiriladi."""
    ids = [s[0] for s in shops]
    marks = ",".join("?" * len(ids))
    old = await fetchall(conn, f"SELECT DISTINCT account_id FROM shops WHERE tg_id=? AND account_id<>? AND shop_id IN ({marks})",
                         (tg_id, account_id, *ids))
    for shop_id, title in shops:
        await upsert_shop(conn, tg_id, account_id, shop_id, title)
    for r in old:
        await conn.execute("DELETE FROM accounts WHERE id=? AND id NOT IN (SELECT account_id FROM shops)", (r["account_id"],))
    await conn.commit()


async def remove_account(conn, tg_id: int, account_id: int):
    for s in await fetchall(conn, "SELECT id FROM shops WHERE tg_id=? AND account_id=?", (tg_id, account_id)):
        await remove_shop(conn, tg_id, s["id"])
    await conn.execute("DELETE FROM accounts WHERE id=? AND tg_id=?", (account_id, tg_id))
    await conn.commit()


# ---------- shops ----------

async def upsert_shop(conn, tg_id: int, account_id: int, shop_id: int, title: str):
    await conn.execute(
        "INSERT INTO shops (tg_id, account_id, shop_id, title) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(tg_id, shop_id) DO UPDATE SET account_id=excluded.account_id, title=excluded.title, verified=1",
        (tg_id, account_id, shop_id, title))
    await conn.commit()


async def list_shops(conn, tg_id: int):
    return await fetchall(conn, "SELECT * FROM shops WHERE tg_id=? AND verified=1 ORDER BY title", (tg_id,))


async def get_shop(conn, tg_id: int, ref: int):
    return await fetchone(conn, "SELECT * FROM shops WHERE id=? AND tg_id=? AND verified=1", (ref, tg_id))


async def count_active(conn, shop_ref: int) -> int:
    row = await fetchone(conn, "SELECT COUNT(*) n FROM tasks WHERE shop_ref=? AND status IN ('active','auth')", (shop_ref,))
    return row["n"]


async def remove_shop(conn, tg_id: int, ref: int):
    await conn.execute("UPDATE tasks SET status='stopped' WHERE shop_ref=? AND tg_id=? AND status IN ('active','auth','unpaid','error')",
                       (ref, tg_id))
    await conn.execute("DELETE FROM shops WHERE id=? AND tg_id=?", (ref, tg_id))
    await conn.commit()


# ---------- tasks ----------

TASK_SQL = ("SELECT t.*, s.shop_id, s.title AS shop_title, s.account_id, s.verified, u.lang FROM tasks t "
            "JOIN shops s ON s.id=t.shop_ref LEFT JOIN users u ON u.tg_id=t.tg_id ")


async def resume_auth_tasks(conn, tg_id: int, account_id: int) -> int:
    cur = await conn.execute(
        "UPDATE tasks SET status='active', next_check=0 WHERE tg_id=? AND status='auth' AND shop_ref IN "
        "(SELECT id FROM shops WHERE account_id=? AND verified=1)", (tg_id, account_id))
    await conn.commit()
    return cur.rowcount


# ---------- xizmat (xodim) akkaunti ----------

async def get_service(conn):
    return await fetchone(conn, "SELECT * FROM accounts WHERE tg_id=?", (SERVICE_TG_ID,))


async def save_service(conn, phone: str, label: str, access: str, refresh: str, expires_at: int) -> int:
    acc = await get_service(conn)
    if acc:
        await save_tokens(conn, acc["id"], access, refresh, expires_at)
        await conn.execute("UPDATE accounts SET label=? WHERE id=?", (label, acc["id"]))
        acc_id = acc["id"]
    else:
        acc_id = await add_account(conn, SERVICE_TG_ID, label, access, refresh, expires_at)
    await conn.execute("INSERT INTO settings VALUES ('service_phone', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                       (phone,))
    await conn.commit()
    return acc_id


async def service_phone(conn) -> str | None:
    row = await fetchone(conn, "SELECT value FROM settings WHERE key='service_phone'")
    return row["value"] if row else None


_attempt_lock = asyncio.Lock()


async def reserve_attempt(conn, tg_id: int, shop_id: int) -> int | None:
    """Urinishni oldindan yozadi va id qaytaradi; limit tugagan bo'lsa None.

    Bir kunda: bitta odamdan 10 ta yoki bitta do'konga (hammadan) 20 ta xato. Tekshiruvdan oldin yozilishi shart,
    aks holda bir vaqtda yuborilgan ko'p xabar limitni aylanib o'tadi. Xato bo'lmasa release_attempt o'chiradi.
    """
    async with _attempt_lock:
        since = time.time() - 86400
        mine = await fetchone(conn, "SELECT COUNT(*) n FROM attempts WHERE tg_id=? AND ts>?", (tg_id, since))
        total = await fetchone(conn, "SELECT COUNT(*) n FROM attempts WHERE shop_id=? AND ts>?", (shop_id, since))
        if mine["n"] >= 10 or total["n"] >= 20:
            return None
        cur = await conn.execute("INSERT INTO attempts VALUES (?, ?, ?)", (tg_id, shop_id, time.time()))
        await conn.commit()
        return cur.lastrowid


async def release_attempt(conn, attempt_id: int):
    await conn.execute("DELETE FROM attempts WHERE rowid=?", (attempt_id,))
    await conn.commit()


async def unverify_shop(conn, ref: int) -> None:
    await conn.execute("UPDATE shops SET verified=0 WHERE id=?", (ref,))
    await conn.execute("UPDATE tasks SET status='auth' WHERE shop_ref=? AND status='active'", (ref,))
    await conn.commit()
