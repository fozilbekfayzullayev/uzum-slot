"""Soxta Telegram va Uzum bilan to'liq oqim. Ishga tushirish: .venv/Scripts/python tests/test_flow.py"""
import asyncio
import json
import logging
import os
import re
import sqlite3
import string
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from cryptography.fernet import Fernet

TMP = tempfile.mkdtemp()
os.environ.update(BOT_TOKEN="123:x", ENCRYPTION_KEY=Fernet.generate_key().decode(),
                  DB_PATH=str(Path(TMP) / "t.db"), ALLOWED_USERS="", ADMIN_IDS="1", KEEP_UPDATES="1",
                  PRICE_BOOKING="0", PAY_CARD="", ADMIN_URL="", TG_API_ID="", TG_API_HASH="", LOCALAPPDATA=TMP)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aiogram import Bot, Dispatcher  # noqa: E402
from aiogram.client.default import DefaultBotProperties  # noqa: E402
from aiogram.client.session.base import BaseSession  # noqa: E402
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError  # noqa: E402
from aiogram.methods import AnswerCallbackQuery, CopyMessage, DeleteMessage, EditMessageText, SendMessage  # noqa: E402
from aiogram.types import CallbackQuery, Chat, Message, Update, User  # noqa: E402

import billing  # noqa: E402
import broadcast  # noqa: E402
import bot as app  # noqa: E402
import db  # noqa: E402
import i18n  # noqa: E402
import payments  # noqa: E402
import service  # noqa: E402
from uzum import UzumApiError, UzumAuthError  # noqa: E402

service.VERIFY_DELAY = service.BOOK_DELAY = 0
service.PACING = False
DAY = 86_400_000
NOW = int(time.time() * 1000)
FAR, NEAR = NOW + 40 * DAY, NOW + 5 * DAY
checks = 0


def ok(cond, what):
    global checks
    checks += 1
    assert cond, what


class FakeSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.calls, self.mid, self.fail_delete = [], 1000, False
        self.blocked, self.copy_lost = set(), False

    async def close(self):
        pass

    async def stream_content(self, *a, **k):
        yield b""

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        if isinstance(method, DeleteMessage) and self.fail_delete:
            raise RuntimeError("cannot delete")
        if isinstance(method, CopyMessage):
            if method.chat_id in self.blocked:
                raise TelegramForbiddenError(method=method, message="Forbidden: bot was blocked by the user")
            if self.copy_lost:
                raise TelegramBadRequest(method=method, message="Bad Request: message to copy not found")
        if isinstance(method, (SendMessage, EditMessageText)):
            if isinstance(method, SendMessage):
                self.mid += 1
                mid = self.mid
            else:
                mid = method.message_id
            return Message(message_id=mid, date=datetime.now(timezone.utc),
                           chat=Chat(id=method.chat_id, type="private"), text=method.text).as_(bot)
        return True


class FakeUzum:
    def __init__(self):
        self.shops = {"svc": [(58006, "Asil <shop>"), (900, "Boshqa")], "old": [(58006, "Asil <shop>")]}
        self.empty, self.dead_shops, self.refreshed = False, set(), 0
        self.slots, self.sets, self.reservation, self.left = [], [], None, 3
        self.auth_dead, self.set_fails, self.shops_fail, self.logins = False, False, False, []
        self.extra = []  # shu do'kondagi qo'shimcha nakladnoylar (bir omborda bir nechta kuzatuv)
        self.hidden = {}  # invoice_id -> shu nakladnoyga chiqmaydigan vaqtlar (hajmiga sig'maydi)

    async def login(self, login, password):
        self.logins.append((login, password))
        if password == "bad":
            raise UzumAuthError("HTTP 400")
        return "svc", "ref", int(time.time()) + 3600

    async def refresh(self, r):
        self.refreshed += 1
        if self.auth_dead:
            raise UzumAuthError("dead")
        return "svc", "ref2", int(time.time()) + 3600

    async def list_shops(self, token):
        if self.auth_dead:
            raise UzumAuthError("HTTP 401")
        if self.shops_fail:
            raise UzumApiError("HTTP 500", 500)
        return self.shops[token]

    async def list_invoices(self, token, shop):
        if self.auth_dead:
            raise UzumAuthError("HTTP 401")
        if shop not in dict(self.shops[token]):
            raise UzumApiError("HTTP 403", 403)
        if self.empty:
            return []
        return [{"fullPrice": 162000.0, "id": i, "invoiceNumber": 1100000000000 + (shop if i == shop * 10 else i), "invoiceStatus": {"value": "CREATED"},
                 "timeSlotReservation": self.reservation and {"timeFrom": self.reservation},
                 "remainingAmountOfUpdates": self.left, "stock": {"id": 34, "poolSource": "FULLFILMENT"}}
                for i in [shop * 10] + self.extra]

    async def get_slots(self, token, shop, inv, pool):
        if self.auth_dead or shop in self.dead_shops:
            raise UzumAuthError("HTTP 401")
        return [{"timeFrom": s, "timeTo": s + 1} for s in self.slots if s not in self.hidden.get(inv, ())]

    async def set_slot(self, token, shop, inv, stock, pool, t):
        if self.set_fails:
            raise UzumApiError("HTTP 400 busy <x>", 400)
        if t in self.hidden.get(inv, ()):
            raise UzumApiError('HTTP 400: {"errors":[{"code":"time-slot-003"}]}', 400)
        self.sets.append((token, shop, inv, stock, t))
        self.reservation = t
        self.left -= 1


class Client:
    """Bitta Telegram foydalanuvchisi."""

    def __init__(self, dp, bot, session, uid, lang_code="uz"):
        self.dp, self.bot, self.s, self.uid, self.n, self.out = dp, bot, session, uid, 0, []
        self.user = User(id=uid, is_bot=False, first_name="T", language_code=lang_code)

    async def _feed(self, **kw):
        self.n += 1
        before = len(self.s.calls)
        await self.dp.feed_update(self.bot, Update(update_id=self.n, **kw))
        self.out = [c for c in self.s.calls[before:] if isinstance(c, (SendMessage, EditMessageText))]
        for c in self.out:
            ok("{" not in c.text, f"to'ldirilmagan o'rin: {c.text}")
            ok("Kutilmagan xato" not in c.text and "Непредвиденная" not in c.text, "handler xatosi")
        for data in self.buttons():
            ok(len(data.encode()) <= 64, f"callback uzun: {data}")
        return "\n".join(c.text for c in self.out)

    async def say(self, text):
        return await self._feed(message=Message(message_id=self.n + 1, date=datetime.now(timezone.utc), text=text,
                                                chat=Chat(id=self.uid, type="private"), from_user=self.user))

    async def tap(self, data, mid=500):
        m = Message(message_id=mid, date=datetime.now(timezone.utc), text="x", chat=Chat(id=self.uid, type="private"),
                    from_user=User(id=1, is_bot=True, first_name="b"))
        return await self._feed(callback_query=CallbackQuery(id="1", from_user=self.user, chat_instance="1",
                                                             message=m, data=data))

    def buttons(self):
        return [b.callback_data for c in self.out if getattr(c.reply_markup, "inline_keyboard", None)
                for row in c.reply_markup.inline_keyboard for b in row if b.callback_data]


def test_texts():
    for key, item in i18n.TEXTS.items():
        ok(set(item) == set(i18n.LANGS), f"tarjima yetishmaydi: {key}")
        fields = {lang: tuple(sorted({f for _, f, _, _ in string.Formatter().parse(t) if f})) for lang, t in item.items()}
        ok(len(set(fields.values())) == 1, f"o'rinlar farqli: {key} {fields}")
        for t in item.values():
            for tag in ("b", "code"):
                ok(t.count(f"<{tag}>") == t.count(f"</{tag}>"), f"teg: {key}")


async def test_migration():
    path = str(Path(TMP) / "old.db")
    c = sqlite3.connect(path)
    c.executescript("""
      CREATE TABLE users (tg_id INTEGER PRIMARY KEY, shop_id INTEGER, access_enc TEXT, refresh_enc TEXT, expires_at INTEGER);
      CREATE TABLE tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, tg_id INTEGER NOT NULL, invoice_id INTEGER NOT NULL,
        stock_id INTEGER, pool_source TEXT NOT NULL DEFAULT 'FULLFILMENT', deadline_ms INTEGER NOT NULL,
        mode TEXT NOT NULL DEFAULT 'notify', status TEXT NOT NULL DEFAULT 'active', last_slot_ms INTEGER,
        next_check REAL NOT NULL DEFAULT 0, booked_ms INTEGER, invoice_number TEXT);""")
    c.execute("INSERT INTO users VALUES (5, 58006, ?, ?, 99)", (db.enc("a"), db.enc("r")))
    c.execute("INSERT INTO tasks (tg_id, invoice_id, deadline_ms, mode, booked_ms) VALUES (5, 42, 1, 'book', 7)")
    c.commit()
    c.close()
    old, db.DB_PATH = db.DB_PATH, path
    for _ in range(2):  # ikkinchi ishga tushishda hech narsa takrorlanmasin
        conn = await db.connect()
        accs, shops = await db.list_accounts(conn, 5), await db.list_shops(conn, 5)
        ok(len(accs) == 1 and db.dec(accs[0]["refresh_enc"]) == "r", "akkaunt ko'chmadi")
        ok(len(shops) == 1 and shops[0]["shop_id"] == 58006, "do'kon ko'chmadi")
        t = await db.fetchone(conn, db.TASK_SQL)
        ok(t["shop_id"] == 58006 and t["booked_ms"] == 7 and t["mode"] == "book", "kuzatuv ko'chmadi")
        await conn.close()
    # eski yechimlar saqlanadi, ikkinchi ishga tushishda takrorlanmaydi
    c = sqlite3.connect(path)
    c.executescript("""DROP TABLE charges;
      CREATE TABLE charges (tg_id INTEGER NOT NULL, invoice_id INTEGER NOT NULL, amount INTEGER NOT NULL, status TEXT NOT NULL,
        ts REAL NOT NULL, PRIMARY KEY (tg_id, invoice_id));
      INSERT INTO charges VALUES (5, 42, 20000, 'done', 1);""")
    c.commit()
    c.close()
    for _ in range(2):
        conn = await db.connect()
        ok([tuple(x) for x in await db.fetchall(conn, "SELECT tg_id, invoice_id, amount, status FROM charges")] == [(5, 42, 20000, "done")], "yechim ko'chmadi")
        ok(await billing.balance(conn, 5) == -20000, "eski yechim balansda yo'q")
        await conn.close()
    # avval band qilinganlar bir marta ko'chadi; faqat ko'rilgan (xabar) yoki saytda qo'yilgan vaqtlar ko'chmaydi
    c = sqlite3.connect(path)
    c.executescript("""DELETE FROM bookings; DELETE FROM settings WHERE key='bookings_filled';
      INSERT INTO tasks (id, tg_id, invoice_id, invoice_number, deadline_ms, mode, booked_ms, last_slot_ms) VALUES
        (900, 5, 1, '111', 1, 'book', 50, 50), (901, 5, 2, '222', 1, 'book', 50, NULL), (902, 5, 3, '333', 1, 'notify', 60, 60),
        (903, 5, 4, '444', 1, 'book', 70, 70);
      INSERT INTO charges (tg_id, task_id, invoice_id, amount, status, ts) VALUES (5, 903, 4, 20000, 'done', 123), (5, 900, 1, 20000, 'released', 9);""")
    c.commit()
    c.close()
    for _ in range(2):
        conn = await db.connect()
        ok([tuple(x) for x in await db.fetchall(conn, "SELECT invoice_number, slot_ms, amount, verified, ts FROM bookings ORDER BY id")]
           == [("111", 50, 0, None, None), ("444", 70, 20000, 1, 123.0)], "eski band qilishlar")
        await conn.close()
    db.DB_PATH = old


def day(ms):
    return service.day_of(ms)


async def test_flow():
    session, uz = FakeSession(), FakeUzum()
    bot = Bot("123:x", session=session, default=DefaultBotProperties(parse_mode="HTML"))
    dp = Dispatcher()
    dp.include_router(app.router)
    app.conn, app.uz = await db.connect(), uz
    conn = app.conn
    # Nakladnoy keshi o'chiq: soxta Uzum holati testlarda darhol o'zgaradi. Kesh alohida tekshiriladi
    service.INVOICE_TTL = 0
    a, admin = Client(dp, bot, session, 10), Client(dp, bot, session, 1)

    # sozlanmagan bo'lsa mijozga aytiladi; begona odam /service ni ocholmaydi
    await a.say("/start")
    ok("lang:ru" in a.buttons(), "til so'ralmadi")
    ok("Assalomu" in await a.tap("lang:uz"), "xush kelibsiz")
    ok("sozlanmagan" in await a.tap("login"), "sozlanmagan holat")
    ok("Xizmat akkaunti" not in await a.say("/service"), "begona admin bo'lib oldi")
    await a.say("+998901112233")
    ok(not uz.logins and await db.get_service(conn) is None, "begona xizmat akkauntini almashtirdi")

    # admin sozlaydi
    await admin.say("/start")
    await admin.tap("lang:uz")
    ok("1/3" in await admin.say("/service"), "admin")
    ok("ko'rinishida" in await admin.say("12"), "yomon raqam")
    await admin.say("+998 99 111-22-33")
    await admin.say("svc@mail.uz")
    await admin.say("📋 Kuzatuvlarim")
    ok(not uz.logins, "menyu tugmasi parol bo'lib ketdi")
    await admin.say("/service")
    await admin.say("+998991112233")
    await admin.say("svc@mail.uz")
    ok("Kirib bo'lmadi" in await admin.say("bad"), "xato parol")
    await admin.say("svc@mail.uz")
    session.fail_delete = True
    out = await admin.say("good")
    session.fail_delete = False
    ok("o'chira olmadim" in out and "do'konlar: 2" in out, out)
    ok(await db.service_phone(conn) == "+998991112233", "raqam saqlanmadi")

    # eski (parolli) akkaunt va uning kuzatuvi: xodim usuliga o'tsin
    old_acc = await db.add_account(conn, 10, "old***", "old", "r", int(time.time()) + 9999)
    await db.upsert_shop(conn, 10, old_acc, 58006, "58006")
    refs = {58006: (await db.list_shops(conn, 10))[0]["id"]}
    await conn.execute("INSERT INTO tasks (tg_id, shop_ref, invoice_id, deadline_ms, status) VALUES (10, ?, 1, ?, 'auth')",
                       (refs[58006], FAR))

    # ulash: xodim -> do'kon ID -> egalik
    out = await a.tap("login")
    ok("+998991112233" in out and "parol" in out and "emp:done" in a.buttons(), out)
    await a.tap("emp:done")
    ok("raqam yuboring" in await a.say("abc"), "raqam emas")
    ok("ko'rmayapti" in await a.say("777"), "xodim qilinmagan do'kon o'tdi")
    out = await a.say("58006")  # birinchi ulagan odamdan tasdiq so'ralmaydi
    ok("Asil &lt;shop&gt;" in out and "qayta yoqildi" in out, out)
    shops = await db.list_shops(conn, 10)
    svc_acc = await db.get_service(conn)
    ok(len(shops) == 1 and shops[0]["id"] == refs[58006] and shops[0]["account_id"] == svc_acc["id"], "ko'chmadi")
    ok(await db.list_accounts(conn, 10) == [], "eski token o'chmadi")
    await conn.execute("UPDATE tasks SET status='stopped'")

    # ikkinchi do'kon
    await a.tap("login")
    await a.tap("emp:done")
    uz.empty = True
    ok("Boshqa" in await a.say("900"), "ikkinchi do'kon, nakladnoysiz ham")
    uz.empty = False
    refs = {s["shop_id"]: s["id"] for s in await db.list_shops(conn, 10)}
    await a.say("🏪 Do'konlarim")
    ok(f"sh:{refs[900]}" in a.buttons() and "login" in a.buttons(), "do'kon tugmalari")
    ok("xodim orqali" in await a.tap(f"sh:{refs[900]}"), "do'kon kartasi")
    await a.tap(f"shdel:{refs[900]}")
    ok(len(await db.list_shops(conn, 10)) == 2, "tasdiqsiz o'chdi")

    # kuzatuv: do'kon -> nakladnoy -> oraliq -> rejim
    await a.say("📦 Nakladnoylar")
    ok(f"ps:{refs[58006]}" in a.buttons(), "do'kon tanlash")
    await a.tap(f"ps:{refs[58006]}")
    ok(f"inv:{refs[58006]}:580060" in a.buttons(), "nakladnoy")
    await a.tap(f"inv:{refs[58006]}:580060", mid=600)
    ok(f"cal:{day(FAR)}" in a.buttons() and f"cal:{day(NOW - DAY)}" not in a.buttons(), "kalendar")
    ok(len(a.out[0].reply_markup.inline_keyboard) == 11 and all(len(r) == 7 for r in a.out[0].reply_markup.inline_keyboard[:9]), "panjara")
    ok("eskirgan" in await a.tap(f"cal:{day(FAR)}", mid=599) and "eskirgan" in await a.tap("dl:7", mid=600), "eski tugma ishladi")
    ok(await a.tap("cal:go", mid=600) == "" and await a.tap("mode:book", mid=600) != "Kuzatuv", "kunsiz o'tdi")
    for bad in ("cal:x", "cal:abc", f"cal:{day(NOW - DAY)}", f"cal:{day(NOW + 80 * DAY)}"):
        ok(await a.tap(bad, mid=600) in ("", None), bad)
    ok(await a.tap("cal:go", mid=600) == "", "yaroqsiz kun saqlandi")
    # tez bosilgan kunlar yo'qolmasin, ikki marta bosilgani olib tashlansin
    await asyncio.gather(*(a.tap(f"cal:{day(NOW + i * DAY)}", mid=600) for i in range(3, 8)))
    await a.tap(f"cal:{day(FAR)}", mid=600)
    await a.tap(f"cal:{day(NOW + 3 * DAY)}", mid=600)
    ok(await a.tap("cal:back", mid=599) != "", "eski orqaga")
    out = await a.tap("cal:go", mid=600)
    ok("mode:book" in a.buttons() and app.days_text([day(NOW + i * DAY) for i in range(4, 8)]) in out, out)
    out = await a.tap("mode:book", mid=600)
    ok("Kuzatuv boshlandi" in out and "Asil &lt;shop&gt;" in out, out)
    ok(app.days_text(["2026-11-28", "2026-11-26", "2026-11-30", "2026-12-01", "2026-12-03"]) == "26.11, 28.11, 30.11-01.12, 03.12", "kunlar matni")

    async def tick():
        n = len(session.calls)
        for r in await db.fetchall(conn, db.TASK_SQL + "WHERE t.status='active'"):
            await service.check_one(conn, uz, bot, r)
        return "\n".join(c.text for c in session.calls[n:] if isinstance(c, SendMessage))

    async def st():
        return await db.fetchone(conn, "SELECT * FROM tasks WHERE invoice_id=580060 ORDER BY id DESC")

    ok(await tick() == "", "slot yo'q")
    uz.slots, uz.set_fails = [FAR], True
    ok("rad etdi" in await tick(), "rad etish haqida xabar")
    ok(await tick() == "", "rad etish bir marta yozilsin")
    uz.set_fails = False
    m = await tick()
    ok("Band qilindi" in m and "Uzum'da tekshirildi" in m, m)
    ok(uz.sets[-1] == ("svc", 58006, 580060, 34, FAR), "noto'g'ri set")
    ok("Kuzatuv yakunlandi" in m and (await st())["status"] == "booked", "band qilgach yakunlanmadi")
    bk = [dict(x) for x in await db.fetchall(conn, "SELECT * FROM bookings")]
    ok(len(bk) == 1 and bk[0]["tg_id"] == 10 and bk[0]["slot_ms"] == FAR and bk[0]["old_ms"] is None and bk[0]["verified"] == 1
       and bk[0]["amount"] == 0 and bk[0]["shop_title"] == "Asil <shop>" and abs(bk[0]["ts"] - time.time()) < 60, f"yozilmadi: {bk}")
    uz.slots = [NEAR, FAR]
    ok(await tick() == "" and len(uz.sets) == 1, "oldinroq kunga almashtirdi")
    # eski xabardagi tugmalar yakunlangan kuzatuvni qayta yoqmasin
    for act in ("resume", "book", "notify", "stop"):
        ok("eskirgan" in await a.tap(f"t:{act}:{(await st())['id']}") and (await st())["status"] == "booked", f"yakunlangan: {act}")

    async def again(days, **kw):  # shu nakladnoyga yangi kuzatuv: hozirgi vaqt FAR
        await a.tap(f"inv:{refs[58006]}:580060", mid=601)
        for x in days:
            await a.tap(f"cal:{day(x)}", mid=601)
        await a.tap("cal:go", mid=601)
        return await a.tap("mode:book", mid=601)

    await again([NEAR, FAR])
    uz.slots = [NOW + 2 * DAY]
    ok(await tick() == "" and len(uz.sets) == 1, "tanlanmagan kunga band qildi")
    uz.slots = [NEAR, FAR]
    m = await tick()
    ok("→" in m and uz.sets[-1][-1] == NEAR and len(uz.sets) == 2 and (await st())["status"] == "booked", "yangi kuzatuvda ko'chirmadi")
    await again([NEAR - DAY])
    uz.slots = [NEAR - DAY]
    ok("1 ta qoldi" in await tick() and len(uz.sets) == 2 and (await st())["status"] == "booked", "limit")

    # boshqa tildagi foydalanuvchi begona kuzatuv va do'konga tega olmasin
    r = Client(dp, bot, session, 20, "ru")
    await r.say("/start")
    ok("Здравствуйте" in await r.tap("lang:ru"), "ru")
    ok("отслеживаний нет" in await r.say("📋 Мои отслеживания"), "ru menyu")
    await r.tap(f"t:resume:{(await st())['id']}")
    ok((await st())["status"] == "booked", "begona kuzatuv o'zgardi")
    await r.tap(f"shdelyes:{refs[900]}")
    await r.tap(f"acclogoutyes:{svc_acc["id"]}")
    ok(await r.tap(f"acc:{svc_acc["id"]}") == "" and await r.tap(f"ps:{refs[900]}") == "", "begona do'kon ochildi")
    ok(await r.tap(f"inv:{refs[900]}:9000") == "", "begona nakladnoy ochildi")
    ok(len(await db.list_shops(conn, 10)) == 2 and await db.get_service(conn), "begona narsa o'chdi")

    # taxminlash cheklangan, bir vaqtda yuborilsa ham
    x = Client(dp, bot, session, 30)
    await x.tap("login")
    await x.tap("emp:done")
    ok("boshqa Telegram" in await x.say("900"), "birovning do'koni tasdiqsiz ulandi")
    n = len(session.calls)
    await asyncio.gather(*(x.say(f"1100000000900 {i}") for i in range(40)))
    tried = sum("Mos kelmadi" in c.text for c in session.calls[n:] if isinstance(c, SendMessage))
    ok(tried == 10, f"limit aylanib o'tildi: {tried}")
    await x.tap("emp:done")
    ok("24 soat" in await x.say("900"), "limitdan keyin to'g'ri javob ham o'tmasin")
    ok(await db.list_shops(conn, 30) == [], "begona ulandi")

    # ikkinchi foydalanuvchi ulasa, birinchisi xabar oladi
    await r.tap("login")
    await r.tap("emp:done")
    ok("другом аккаунте" in await r.say("900"), "ru ulash")
    n = len(session.calls)
    ok("Магазин добавлен" in await r.say("1100000000900 162000"), "ru ulash")
    ok(any(c.chat_id == 10 and "yana bir" in c.text for c in session.calls[n:] if isinstance(c, SendMessage)), "ogohlantirish")

    # xabar rejimi hech narsani band qilmasin
    uz.reservation, uz.left, uz.slots = None, 3, [FAR]
    ref = (await db.list_shops(conn, 20))[0]["id"]
    await r.say("📦 Накладные")
    await r.tap(f"inv:{ref}:9000", mid=700)
    await r.tap(f"cal:{day(FAR)}", mid=700)
    await r.tap(f"cal:{day(NEAR)}", mid=700)
    await r.tap("cal:go", mid=700)
    ok("запущено" in await r.tap("mode:notify", mid=700), "ru kuzatuv")
    n = len(uz.sets)
    ok("Найдено" in await tick() and await tick() == "" and len(uz.sets) == n, "xabar rejimi band qildi")

    async def status(tg):
        return (await db.fetchone(conn, "SELECT status FROM tasks WHERE tg_id=? ORDER BY id DESC", (tg,)))["status"]

    # a ham kuzatadi (58006)
    await a.tap(f"inv:{refs[58006]}:580060", mid=800)
    await a.tap(f"cal:{day(FAR)}", mid=800)
    await a.tap(f"cal:{day(NEAR)}", mid=800)
    await a.tap("cal:go", mid=800)
    await a.tap("mode:notify", mid=800)
    await tick()

    # bitta do'konda 401 - boshqalar ishlayversin, do'kon ko'rinib turgan bo'lsa uzilmasin
    uz.dead_shops = {900}
    ok(await tick() == "" and await status(20) == "active" and await status(10) == "active", "401 hammaga ta'sir qildi")
    uz.dead_shops = set()

    # xodim olib tashlandi: faqat shu do'kon uziladi, egasi va boshqa ulagan odam xabar oladi
    uz.shops["svc"] = [(58006, "Asil <shop>")]
    uz.dead_shops = {900}
    m = await tick()
    ok("не видит магазин" in m and "ko'rmayapti" in m, m)
    ok(await status(20) == "auth" and await status(10) == "active", "noto'g'ri do'kon uzildi")
    ok(await db.list_shops(conn, 20) == [] and len(await db.list_shops(conn, 10)) == 1, "uzilgan do'kon ko'rinyapti")
    tid = (await db.fetchone(conn, "SELECT id FROM tasks WHERE tg_id=20"))["id"]
    await r.tap(f"t:book:{tid}")
    ok(await status(20) == "auth", "uzilgan do'konda kuzatuv yoqildi")
    ok("аккаунт отключён" in await r.say("📋 Мои отслеживания"), "auth kartasi")
    # xodim qaytarilsa ham o'zi ulanib qolmaydi, qayta ulash kerak
    uz.shops["svc"].append((900, "Boshqa"))
    uz.dead_shops = set()
    await service.sweep_service(conn, uz, bot)
    ok(await db.list_shops(conn, 20) == [], "tekshiruvsiz qayta ulandi")
    await r.tap("login")
    await r.tap("emp:done")
    ok("Возобновлено" in await r.say("900") and await status(20) == "active", "qayta yoqilmadi")
    # bir vaqtda ulashda faqat bittasi tasdiqsiz o'tadi
    uz.shops["svc"].append((901, "Yangi"))
    racers = [Client(dp, bot, session, 40 + i) for i in range(6)]
    for z in racers:
        await z.tap("login")
        await z.tap("emp:done")
    await asyncio.gather(*(z.say("901") for z in racers))
    ok(len(await db.fetchall(conn, "SELECT * FROM shops WHERE shop_id=901")) == 1, "poygada bir nechtasi ulandi")
    await conn.execute("DELETE FROM shops WHERE shop_id=901")
    uz.shops["svc"].pop()

    # ro'yxat bo'sh kelsa - hammani uzib yubormaydi
    keep, uz.shops["svc"] = uz.shops["svc"], []
    await service.sweep_service(conn, uz, bot)
    uz.shops["svc"] = keep
    ok(await status(20) == "active" and await status(10) == "active", "bo'sh ro'yxat hammani uzdi")

    # xizmat akkaunti uzildi: mijozlar to'xtamaydi, adminga bitta xabar
    uz.auth_dead = True
    n = len(session.calls)
    m = await tick()
    ok(m.count("/service") == 1 and "Uzum akkaunti bilan" not in m, m)
    ok(await tick() == "" and await status(10) == "active" and await status(20) == "active", "mijozlar to'xtadi")
    uz.auth_dead = False
    await admin.say("/service")
    await admin.say("+998991112233")
    await admin.say("svc@mail.uz")
    await admin.say("good")
    ok(len(await db.fetchall(conn, "SELECT * FROM accounts WHERE tg_id=0")) == 1, "xizmat akkaunti ikkilandi")
    uz.slots = [NEAR]
    ok("topildi" in await tick(), "qayta ulangach ishlamadi")

    # bir vaqtda kelgan so'rovlar tokenni bir marta yangilasin
    await conn.execute("UPDATE accounts SET expires_at=0, access_enc=?", (db.enc("expired"),))
    uz.refreshed = 0
    await asyncio.gather(*(service.with_token(conn, uz, service_id, uz.list_shops)
                           for service_id in [svc_acc["id"]] * 10))
    ok(uz.refreshed == 1, f"token {uz.refreshed} marta yangilandi")

    # ---------- to'lov ----------
    ok("Balans" not in str([b.text for row in app.menu("uz").keyboard for b in row]), "to'lov o'chiq, tugma bor")
    billing.PRICE, billing.CARDS = 5000, billing.parse_cards("0000 0000 0000 0000")
    await conn.execute("UPDATE tasks SET status='stopped'")
    uz.reservation, uz.left, uz.slots = None, 3, []
    ok("Баланс: 0" in await r.say("💳 Баланс"), "balans")
    await r.tap("pay")
    ok([b for b in r.buttons()] == ["pay:20000", "pay:30000", "pay:40000", "pay:50000", "pay:other", "cancel"] and "5 000" in r.out[0].text, "summalar")
    ok("0000 0000" in await r.tap("pay:5000") and "пополнить" in await r.tap("pay:1"), "buyurtma")
    o1 = await db.fetchone(conn, "SELECT * FROM orders WHERE tg_id=20 ORDER BY id DESC")
    ok(o1["pay_amount"] == 5000 and "<b>5 000 сум" in await r.tap("pay:5000"), "summa o'zgartirildi")
    ok((await db.fetchone(conn, "SELECT COUNT(*) n FROM orders WHERE tg_id=20"))["n"] == 1, "qayta bosishda yangi buyurtma")

    # balanssiz kuzatuv ochilmaydi: na yangi, na to'xtatilgani
    ref2 = (await db.list_shops(conn, 20))[0]["id"]
    ok("Недостаточно" in await r.tap(f"inv:{ref2}:9000", mid=900) and "pay" in r.buttons(), "balanssiz kalendar ochildi")
    old_id = (await db.fetchone(conn, "SELECT id FROM tasks WHERE tg_id=20 ORDER BY id DESC"))["id"]
    for act in ("resume", "book", "notify"):
        ok("Недостаточно" in await r.tap(f"t:{act}:{old_id}"), f"balanssiz {act}")
    ok(await status(20) == "stopped", "balanssiz yoqildi")
    # oldin ochilgani to'xtab turadi, bir marta aytadi va hech narsa so'ramaydi
    await conn.execute("INSERT INTO tasks (tg_id, shop_ref, invoice_id, stock_id, deadline_ms, days, mode) VALUES (20, ?, 9000, 34, ?, ?, 'book')",
                       (ref2, FAR + 2 * DAY, f"{day(NEAR)},{day(FAR)}"))
    uz.slots, n = [FAR], len(uz.sets)
    ok("приостановлено" in await tick() and await tick() == "" and len(uz.sets) == n, "balanssiz kuzatdi")
    ok(await status(20) == "unpaid" and "недостаточно" in await r.say("📋 Мои отслеживания") and "pay" in r.buttons(), "unpaid kartasi")

    # begona summa, kechikkan, takror va soxta tasdiq
    ts = time.time()
    ok((await billing.match_incoming(conn, "m0", o1["pay_amount"] + 1, ts, "0000"))[0] == "unmatched", "boshqa summa o'tdi")
    ok((await billing.match_incoming(conn, "m00", o1["pay_amount"], ts - 3600, "0000"))[0] == "unmatched", "buyurtmadan oldingi pul o'tdi")
    ok((await billing.match_incoming(conn, "m000", o1["pay_amount"], ts + 2 * 86400, "0000"))[0] == "unmatched", "2 kundan keyin o'tdi")
    await a.tap(f"adm:yes:{o1['id']}")
    ok(await a.tap(f"paychk:{o1['id']}") == "" and await billing.balance(conn, 20) == 0, "mijoz o'zini tasdiqladi")
    kinds = await asyncio.gather(*(billing.match_incoming(conn, "m1", o1["pay_amount"], ts, "0000") for _ in range(5)))
    ok(sorted(k[0] for k in kinds) == ["duplicate"] * 4 + ["paid"], "bitta xabar ko'p hisoblandi")
    ok((await billing.match_incoming(conn, "m2", o1["pay_amount"], ts, "0000"))[0] == "unmatched", "to'langan buyurtma qayta o'tdi")
    paid = o1["pay_amount"]
    ok(await billing.balance(conn, 20) == paid, "balans")
    await app.notify_paid(bot, o1)
    ok(await status(20) == "active", "to'lovdan keyin yoqilmadi")
    out = await r.tap(f"inv:{ref2}:9000", mid=901)
    ok(f"cal:{day(FAR)}" in r.buttons(), "to'lovdan keyin kalendar ochilmadi")

    # rad etilsa va tekshirilmasa - pul qaytadi; tekshirilsa - bir marta yechiladi
    uz.set_fails = True
    await tick()
    ok(await billing.balance(conn, 20) == paid, "rad etilganda yechildi")
    uz.set_fails = False

    class Boom(Exception):
        pass

    real_set = uz.set_slot

    async def broken(*args):
        raise Boom()

    uz.set_slot = broken
    await tick()
    ok(await billing.balance(conn, 20) == paid, "tarmoq xatosida yechildi")

    async def lost(*args):  # Uzum 200 qaytardi, lekin vaqt o'zgarmadi
        pass

    uz.set_slot = lost
    ok(not await db.fetchone(conn, "SELECT 1 FROM bookings WHERE tg_id=20"), "rad etilgan band qilish yozildi")
    ok("не удалось" in await tick() and await billing.balance(conn, 20) == paid and await status(20) == "booked", "tekshirilmagan uchun yechildi")
    uz.set_slot = real_set
    last = await db.fetchone(conn, "SELECT * FROM bookings WHERE tg_id=20 ORDER BY id DESC")
    ok(last["verified"] == 0 and last["amount"] == 0, "tekshirilmagani noto'g'ri yozildi")

    # Uzum ro'yxati kechikib yangilansa ham tekshiruv o'tadi
    async def days_task(booked, days=(FAR,)):
        await conn.execute("UPDATE tasks SET status='stopped' WHERE tg_id=20")
        await conn.execute("INSERT INTO tasks (tg_id, shop_ref, invoice_id, stock_id, deadline_ms, days, mode, booked_ms) "
                           "VALUES (20, ?, 9000, 34, ?, ?, 'book', ?)", (ref2, FAR + 2 * DAY, ",".join(map(day, days)), booked))

    real_list, lag = uz.list_invoices, [0]

    async def lagging(token, shop):
        items = await real_list(token, shop)
        if uz.reservation == FAR and lag[0] < 1:
            lag[0] += 1
            for i in items:
                i["timeSlotReservation"] = None
        return items

    uz.list_invoices = lagging
    await days_task(None, (NEAR, FAR))
    m = await tick()
    ok("Списано" in m and "завершено" in m and await billing.balance(conn, 20) == paid - 5000, "yechilmadi")
    last = await db.fetchone(conn, "SELECT * FROM bookings WHERE tg_id=20 ORDER BY id DESC")
    ok(last["verified"] == 1 and last["amount"] == 5000, "pullik band qilish yozilmadi")
    uz.list_invoices = real_list
    uz.slots, n = [NEAR], len(uz.sets)
    ok(await tick() == "" and len(uz.sets) == n and await billing.balance(conn, 20) == paid - 5000, "oldinroq kunga almashtirdi")
    # shu nakladnoyga yangi kuzatuv yana pullik: balanssiz ochilmaydi, balans bilan yana yechiladi
    ok("Недостаточно" in await r.tap(f"inv:{ref2}:9000", mid=902), "qayta kuzatuv bepul ochildi")
    await conn.execute("INSERT INTO orders (tg_id, pay_amount, status, created) VALUES (20, 15000, 'paid', 1)")
    before = await billing.balance(conn, 20)
    uz.left = 3
    await days_task(FAR, (NEAR, FAR))
    ok("Списано" in await tick() and await billing.balance(conn, 20) == before - 5000, "qayta band qilish yechilmadi")

    # hozirgi vaqt tanlanmagan kunda: kechroq bo'lsa ham ko'chadi; sotuvchi qo'lda o'zgartirgan bo'lsa tegilmaydi
    uz.reservation, uz.left, uz.slots = NEAR, 3, [NEAR - DAY, FAR]
    await days_task(NEAR)
    ok("→" in await tick() and uz.sets[-1][-1] == FAR, "tanlangan kunga ko'chmadi")
    ok(await tick() == "", "ko'chgandan keyin qayta urindi")
    uz.reservation, n = NEAR, len(uz.sets)
    await days_task(None)
    ok("отличается" in await tick() and len(uz.sets) == n and await status(20) == "stopped", "qo'lda o'zgartirilgan vaqtga tegdi")

    # vaqtni boshqasi oldi: shu zahoti boshqa tanlangan vaqt sinaladi, mijozga xom javob ko'rsatilmaydi
    TAKEN = 'HTTP 400 /x: {"errors":[{"code":"time-slot-003"}],"error":"Time slot cannot be reserved"}'
    await conn.execute("INSERT INTO orders (tg_id, pay_amount, status, created) VALUES (20, 20000, 'paid', 1)")
    before, calls = await billing.balance(conn, 20), []

    def taken(bad, msg=TAKEN, after=None):
        async def f(token, shop, inv, stock, pool, t):
            calls.append(t)
            if after:
                await after()
            if t in bad:
                raise UzumApiError(msg, 400)
            return await real_set(token, shop, inv, stock, pool, t)
        return f

    async def run(slots, bad, days=(NEAR, FAR), **kw):
        calls.clear()
        uz.reservation, uz.left, uz.slots, uz.set_slot = None, 3, slots, taken(bad, **kw)
        await days_task(None, days)
        return await tick()

    m = await run([NEAR, FAR], {NEAR})
    ok(calls == [NEAR, FAR] and "Забронировано" in m, f"ikkinchi vaqt olinmadi: {calls} {m}")
    ok(await billing.balance(conn, 20) == before - 5000 and await status(20) == "booked", "bir marta yechilmadi")
    m = await run([NEAR, FAR], {NEAR, FAR})
    # har vaqt bir martadan sinaladi (rad etilgan vaqt shu urinishda qayta sinalmaydi)
    ok(calls == [NEAR, FAR] and m == "", f"boshqasi olgani haqida mijozga yozildi: {calls} {m}")
    ok(await billing.balance(conn, 20) == before - 5000 and await status(20) == "active", "rad etilganda yechildi")
    # rad etilgan vaqtlar FAILED_TTL davomida shu kuzatuv uchun qayta sinalmaydi, keyin yana sinaladi
    ok(await tick() == "" and len(calls) == 2, f"rad etilgan vaqt darhol qayta sinaldi: {calls}")
    service._failed.clear()
    ok(await tick() == "" and len(calls) == 4, "muddatdan keyin qayta sinalmadi")
    m = await run([NEAR], {NEAR}, days=(FAR,))
    ok(calls == [] and m == "", "tanlanmagan kun sinaldi")
    # boshqa xato: qayta urinilmaydi, qisqa sabab chiqadi
    m = await run([NEAR, FAR], {NEAR}, msg='HTTP 400 /x: {"payload":null,"error":"Some <b>"}')
    ok(calls == [NEAR] and "Some &lt;b&gt;" in m and "payload" not in m, m)

    # urinish orasida foydalanuvchi to'xtatsa, band qilinmaydi va pul qaytadi
    async def stop_now():
        await conn.execute("UPDATE tasks SET status='stopped' WHERE tg_id=20 AND status='active'")

    ok(await run([NEAR, FAR], {NEAR}, after=stop_now) == "", "to'xtatilgandan keyin yozdi")
    ok(calls == [NEAR] and await status(20) == "stopped" and await billing.balance(conn, 20) == before - 5000, "to'xtatilgan bo'lsa ham band qildi")
    uz.set_slot = real_set

    # tekshiruv oralig'i: kamida 3 soniya, akkauntdan 1.4 soniyada ko'pi bilan 1 tekshiruv, 429 dan keyin sekin rejim
    ROOT = Path(__file__).resolve().parent.parent
    src = (ROOT / "config.py").read_text(encoding="utf8") + (ROOT / "service.py").read_text(encoding="utf8")
    ok('getenv("CHECK_INTERVAL", "3")' in src and 'getenv("CHECK_GAP", "1.4")' in src and "BOOK_TRIES, BOOK_DELAY = 3, 0.3" in src,
       "standart 3 s / 1.4 s / 0.3 s emas")
    keep_gap, service.CHECK_GAP = service.CHECK_GAP, 1.0
    svc = (await db.get_service(conn))["id"]
    have = (await db.fetchone(conn, "SELECT COUNT(*) n FROM tasks t JOIN shops s ON s.id=t.shop_ref WHERE t.status='active' "
                                    "AND s.verified=1 AND s.account_id=?", (svc,)))["n"]
    keep_interval, service.CHECK_INTERVAL = service.CHECK_INTERVAL, 5
    ok(have < 5 and all([4 <= await service.check_delay(conn, svc) <= 6 for _ in range(20)]), "5 soniya emas")
    shown = []
    for n in (7, 12, 50):
        await conn.executemany("INSERT INTO tasks (tg_id, shop_ref, invoice_id, deadline_ms, mode) VALUES (4000, ?, ?, 1, 'book')",
                               [(ref2, 10000 + n * 100 + i) for i in range(n - have)])
        d = [await service.check_delay(conn, svc) for _ in range(200)]
        ok(0.8 * n <= min(d) and max(d) <= 1.2 * n, f"{n} kuzatuvda oraliq {min(d):.1f}-{max(d):.1f}")
        # har bir kuzatuv n soniyada bir: akkauntdan o'rtacha soniyasiga 1 so'rovdan oshmaydi
        ok(n / (sum(d) / len(d)) <= 1.05, f"{n} kuzatuvda cheklovdan oshdi")
        shown.append(f"{n} ta kuzatuv: har biri ~{sum(d) / len(d):.1f} s, jami {n / (sum(d) / len(d)):.2f} so'rov/s")
        await conn.execute("DELETE FROM tasks WHERE tg_id=4000")
    print("  " + "; ".join([f"{have} ta kuzatuv: har biri ~5 s"] + shown))
    real_slots = uz.get_slots

    async def limited(*args):
        raise service.UzumRateLimited()

    # tezkor sinov: 2 soniya, akkauntdan 0.25 soniyada bitta so'rov
    service.CHECK_INTERVAL, service.CHECK_GAP = 2, 0.25
    ok(await admin.say("/fast") and "tezkor rejimda: har kuzatuv 2 soniyadan" in admin.out[0].text, "/fast holati")
    await conn.executemany("INSERT INTO tasks (tg_id, shop_ref, invoice_id, deadline_ms, mode) VALUES (4000, ?, ?, 1, 'book')",
                           [(ref2, 20000 + i) for i in range(6 - have)])
    ok(all([1.6 <= await service.check_delay(conn, svc) <= 2.4 for _ in range(20)]), "2 soniya emas")
    await conn.execute("UPDATE tasks SET status='stopped' WHERE tg_id=4000")
    uz.get_slots = limited
    uz.reservation = None
    await days_task(None)
    n = len(session.calls)
    logging.disable(logging.CRITICAL)
    await tick()
    await tick()  # ikkinchi 429 adminga yana yozmasin
    logging.disable(logging.NOTSET)
    uz.get_slots = real_slots
    warned = [c for c in session.calls[n:] if isinstance(c, SendMessage) and c.chat_id == 1]
    ok(len(warned) == 1 and "429" in warned[0].text and "/fast" in warned[0].text, f"adminga 429 xabari: {warned}")
    leaked = [(c.chat_id, c.text[:80]) for c in session.calls[n:] if isinstance(c, SendMessage) and c.chat_id != 1]
    ok(not leaked, f"429 haqida mijozga yozildi: {leaked}")
    ok(service._backoff.get(svc, 0) > time.time() + 250 and all([36 <= await service.check_delay(conn, svc) <= 54 for _ in range(20)]), "429 dan keyin sekinlashmadi")
    # bir soatlik sekin rejim tugadi, bot qayta ishga tushdi: baribir tezlashmaydi
    service._slow.clear()
    service._backoff.clear()
    await conn.execute("UPDATE tasks SET status='active' WHERE tg_id=4000")
    safe = 7 * service.SAFE_GAP  # 7 ta kuzatuv, akkauntdan 1.4 soniyada bitta so'rov
    ok(await service.is_safe(conn) and all([0.8 * safe <= await service.check_delay(conn, svc) <= 1.2 * safe for _ in range(20)]),
       "429 dan keyin o'zi tezlashdi")
    # admin qaytaradi
    await admin.say("/fast")
    ok("Tezkor rejim qaytarildi" in admin.out[0].text and not await service.is_safe(conn), "/fast ishlamadi")
    ok(all([1.6 <= await service.check_delay(conn, svc) <= 2.4 for _ in range(20)]), "/fast dan keyin tezlashmadi")
    await a.say("/fast")
    ok(not any("Tezkor" in c.text or "tezkor" in c.text for c in a.out), "mijoz /fast ishlatdi")
    await conn.execute("DELETE FROM tasks WHERE tg_id=4000")
    service.CHECK_INTERVAL, service.CHECK_GAP = keep_interval, keep_gap

    # kuni yaqin kuzatuv tez-tez, uzoqlari va "xabar berish" kamroq; jami tezlik oshmaydi
    from datetime import date, timedelta
    today = date(2026, 11, 27)

    def wt(days, mode="book"):
        return service.weight({"days": ",".join((today + timedelta(d)).isoformat() for d in days), "deadline_ms": 0, "mode": mode}, today)

    ok([wt([1]), wt([4, 20]), wt([10]), wt([1], "notify"), wt([-3])] == [3, 2, 1, 1.5, 1], "og'irliklar")
    service.CHECK_INTERVAL, service.CHECK_GAP = 3, 1.4
    plan = [("ertaga", [1], "book"), ("3 kundan keyin", [3], "book"), ("2 haftadan keyin", [14], "book"),
            ("2 haftadan keyin", [14], "book"), ("ertaga, xabar berish", [1], "notify"),
            ("2 haftadan keyin", [14], "book"), ("2 haftadan keyin", [14], "book")]
    ids = []
    for _, days, mode in plan:
        cur = await conn.execute("INSERT INTO tasks (tg_id, shop_ref, invoice_id, deadline_ms, days, mode) VALUES (4000, ?, 1, ?, ?, ?)",
                                 (ref2, NOW + 30 * DAY, ",".join((date.today() + timedelta(d)).isoformat() for d in days), mode))
        ids.append(cur.lastrowid)
    avg = []
    for i in ids:
        d = [await service.check_delay(conn, svc, i) for _ in range(300)]
        avg.append(sum(d) / len(d))
    rate = sum(1 / x for x in avg)
    ok(avg[0] < avg[1] < avg[2] and rate <= 1 / 1.4 * 1.05, f"budjet bo'linmadi: {avg} {rate}")
    print("  7 ta kuzatuv, jami %.2f so'rov/s (oldin ham 0.70): " % rate +
          "; ".join(f"{name}: ~{x:.1f} s" for (name, _, _), x in zip(plan, avg)) + "  (hammasi teng bo'lsa har biri ~9.8 s)")
    await conn.execute("DELETE FROM tasks WHERE tg_id=4000")

    # bir ombor: bitta so'rov butun omborni tekshiradi, ko'rilgan vaqt shu kunni kutayotganlarning birinchi qo'yganiga beriladi
    service.CHECK_INTERVAL, service.CHECK_GAP = keep_interval, keep_gap
    await conn.execute("UPDATE tasks SET status='stopped' WHERE status='active'")
    await conn.execute("INSERT INTO orders (tg_id, pay_amount, status, created) VALUES (20, 90000, 'paid', 1)")
    mk = []
    for inv, d in ((9001, NEAR), (9002, NEAR), (9003, FAR)):
        cur = await conn.execute("INSERT INTO tasks (tg_id, shop_ref, invoice_id, stock_id, deadline_ms, days, mode, legacy) "
                                 "VALUES (20, ?, ?, 34, ?, ?, 'book', 1)", (ref2, inv, FAR + 2 * DAY, day(d)))
        mk.append(cur.lastrowid)
    await conn.commit()
    uz.extra, uz.reservation, uz.left, uz.sets = [9001, 9002, 9003], None, 3, []
    real_get, gets = uz.get_slots, []

    async def counted(token, shop, inv, pool):
        gets.append(inv)
        return await real_get(token, shop, inv, pool)

    uz.get_slots = counted

    async def check(i):
        await service.check_one(conn, uz, bot, await db.fetchone(conn, db.TASK_SQL + "WHERE t.id=?", (i,)))

    async def task_st(i):
        return (await db.fetchone(conn, "SELECT status FROM tasks WHERE id=?", (i,)))["status"]

    def to20(n):
        return [c.text for c in session.calls[n:] if isinstance(c, SendMessage) and c.chat_id == 20]

    # oxirgi qo'yilgan (FAR kutyapti) tekshirdi, NEAR chiqdi: NEAR ni kutayotganlarning birinchisi oladi
    uz.slots = [NEAR]
    await check(mk[2])
    # navbatdagi o'z ro'yxatini so'ramaydi: darhol band qiladi
    ok(gets == [9003] and [x[2] for x in uz.sets] == [9001] and await task_st(mk[0]) == "booked"
       and await task_st(mk[1]) == "active" and await task_st(mk[2]) == "active",
       f"vaqt birinchi qo'yganga berilmadi: gets={gets} sets={uz.sets}")
    # vaqtni boshqa sotuvchi olib qo'ygan: navbatdagisi urinadi, mijozga yozilmaydi
    gets.clear()
    uz.sets, uz.reservation = [], None
    real_set2 = uz.set_slot

    async def taken(token, shop, inv, stock, pool, t):
        raise UzumApiError('HTTP 400: {"errors":[{"code":"time-slot-003"}]}', 400)

    uz.set_slot = taken
    n = len(session.calls)
    logging.disable(logging.CRITICAL)
    await check(mk[2])
    logging.disable(logging.NOTSET)
    ok(await task_st(mk[1]) == "active" and not to20(n) and gets[0] == 9003 and set(gets[1:]) <= {9002},
       f"band qilingan vaqt: {gets} {to20(n)}")
    uz.set_slot = real_set2
    # o'zi ham navbatda: o'ziga mos vaqtni o'zi oladi
    gets.clear()
    uz.slots, uz.reservation = [FAR], None
    await check(mk[2])
    ok(gets == [9003] and [x[2] for x in uz.sets] == [9003] and await task_st(mk[2]) == "booked", f"o'zi olmadi: {uz.sets}")
    # boshqa nakladnoy ko'rgan vaqt bunga sig'madi (boshqa xato): mijozga yozilmaydi; o'z tekshiruvida xato bir marta aytiladi
    await conn.execute("UPDATE tasks SET status='active', booked_ms=NULL, last_slot_ms=NULL, fail_slot_ms=NULL WHERE id=?", (mk[2],))
    await conn.commit()
    uz.set_fails, uz.reservation = True, None
    n = len(session.calls)
    logging.disable(logging.CRITICAL)
    await check(mk[1])
    shared_msgs = to20(n)
    await check(mk[2])
    logging.disable(logging.NOTSET)
    own_msgs = to20(n)[len(shared_msgs):]
    uz.set_fails = False
    ok(not shared_msgs and len(own_msgs) == 1, f"sig'magan vaqt haqida: {shared_msgs} / {own_msgs}")
    # vaqt birinchi navbatdagiga sig'maydi (Uzum "cannot be reserved"): keyingisi oladi, birinchisi 10 daqiqa shu vaqtga urinmaydi
    service._failed.clear()
    await conn.execute("UPDATE tasks SET status='active', booked_ms=NULL, last_slot_ms=NULL, fail_slot_ms=NULL, days=? "
                       "WHERE id IN (?, ?, ?)", (day(NEAR), *mk))
    await conn.commit()
    # vaqtni ko'rgan kuzatuv (eng oxirgi qo'yilgan bo'lsa ham) birinchi urinadi
    gets.clear()
    uz.sets, uz.slots, uz.reservation = [], [NEAR], None
    await check(mk[2])
    ok(gets == [9003] and [x[2] for x in uz.sets] == [9003] and await task_st(mk[2]) == "booked"
       and await task_st(mk[0]) == "active", f"ko'rgan birinchi olmadi: {gets} {uz.sets}")
    await conn.execute("UPDATE tasks SET status='active', booked_ms=NULL, last_slot_ms=NULL, days=? WHERE id=?", (day(FAR), mk[2]))
    await conn.commit()
    gets.clear()
    uz.sets, uz.slots, uz.reservation, uz.hidden = [], [NEAR], None, {9001: {NEAR}}
    await check(mk[2])
    ok(gets == [9003] and [x[2] for x in uz.sets] == [9002] and await task_st(mk[1]) == "booked"
       and await task_st(mk[0]) == "active" and service.failed_recently(mk[0], NEAR),
       f"sig'magan nakladnoy navbatni to'sdi: gets={gets} sets={uz.sets}")
    await conn.execute("UPDATE tasks SET status='active', booked_ms=NULL, last_slot_ms=NULL WHERE id=?", (mk[1],))
    await conn.execute("UPDATE tasks SET days=? WHERE id=?", (day(FAR), mk[2]))
    await conn.commit()
    gets.clear()
    uz.sets, uz.reservation = [], None
    await check(mk[2])
    ok(gets == [9003] and [x[2] for x in uz.sets] == [9002], f"sig'maganiga qayta urinildi: {gets} {uz.sets}")
    # bitta tekshiruvda ko'pi bilan SHARE_MAX ta boshqa kuzatuv so'raladi
    service._failed.clear()
    keep_max, service.SHARE_MAX = service.SHARE_MAX, 1
    await conn.execute("UPDATE tasks SET status='active', booked_ms=NULL, last_slot_ms=NULL WHERE id IN (?, ?)", (mk[0], mk[1]))
    await conn.commit()
    uz.hidden, uz.sets, uz.reservation = {9001: {NEAR}, 9002: {NEAR}}, [], None
    gets.clear()
    await check(mk[2])
    first = (service.failed_recently(mk[0], NEAR), service.failed_recently(mk[1], NEAR))
    await check(mk[2])
    second = (service.failed_recently(mk[0], NEAR), service.failed_recently(mk[1], NEAR))
    ok(first == (True, False) and second == (True, True) and not uz.sets, f"SHARE_MAX: {first} {second}")
    service.SHARE_MAX, uz.hidden = keep_max, {}
    service._failed.clear()
    await conn.execute("UPDATE tasks SET days=? WHERE id=?", (day(FAR), mk[2]))
    await conn.execute("UPDATE tasks SET status='active', booked_ms=NULL, last_slot_ms=NULL WHERE id=?", (mk[1],))
    await conn.commit()
    # navbatdagi birinchisi vaqtni ko'radi, lekin Uzum "cannot be reserved" deydi: vaqt keyingisiga beriladi,
    # birinchisi FAILED_TTL davomida shu vaqtga urinmaydi va navbatni to'smaydi
    await conn.execute("UPDATE tasks SET status='active', booked_ms=NULL, last_slot_ms=NULL, fail_slot_ms=NULL, days=? "
                       "WHERE id IN (?, ?)", (day(NEAR), mk[0], mk[1]))
    await conn.commit()
    real_set3 = uz.set_slot

    async def not_for_9001(token, shop, inv, stock, pool, t):
        if inv == 9001:
            raise UzumApiError('HTTP 400: {"errors":[{"code":"time-slot-003"}]}', 400)
        return await real_set3(token, shop, inv, stock, pool, t)

    uz.set_slot = not_for_9001
    gets.clear()
    uz.sets, uz.slots, uz.reservation = [], [NEAR], None
    n = len(session.calls)
    logging.disable(logging.CRITICAL)
    await check(mk[2])
    logging.disable(logging.NOTSET)
    ok(gets == [9003] and [x[2] for x in uz.sets] == [9002] and await task_st(mk[1]) == "booked"
       and await task_st(mk[0]) == "active" and service.failed_recently(mk[0], NEAR) and len(to20(n)) == 1,
       f"rad etilgan birinchi navbatni to'sdi: gets={gets} sets={uz.sets}")
    await conn.execute("UPDATE tasks SET status='active', booked_ms=NULL, last_slot_ms=NULL WHERE id=?", (mk[1],))
    await conn.commit()
    gets.clear()
    uz.sets, uz.reservation = [], None
    await check(mk[2])
    ok(gets == [9003] and [x[2] for x in uz.sets] == [9002], f"rad etilgan vaqt yana birinchisiga berildi: {gets}")
    uz.set_slot = real_set3
    service._failed.clear()
    await conn.execute("UPDATE tasks SET days=? WHERE id=?", (day(FAR), mk[0]))
    await conn.execute("UPDATE tasks SET status='active', booked_ms=NULL, last_slot_ms=NULL WHERE id=?", (mk[1],))
    await conn.commit()
    # kutadigani yo'q: faqat o'zi tekshiriladi, boshqasiga so'rov ketmaydi
    gets.clear()
    uz.sets, uz.slots, uz.reservation = [], [NOW + 100 * DAY], None
    await check(mk[1])
    ok(gets == [9002] and not uz.sets, f"keraksiz so'rov: {gets} {uz.sets}")
    # nakladnoy keshi: worker oldindan to'ldiradi, vaqt ko'ringanda band qilishdan oldin nakladnoy so'ralmaydi,
    # band qilingandan keyingi tasdiqlash esa yangisini o'qiydi
    keep_ttl, keep_pacing = service.INVOICE_TTL, service.PACING
    service.INVOICE_TTL, service.PACING = 600, False
    service._inv_cache.clear()
    service._warm_next.clear()
    real_list3, lists = uz.list_invoices, []

    async def counted_list(token, shop):
        lists.append(len(uz.sets))  # shu paytgacha nechta band qilish bo'lgan
        return await real_list3(token, shop)

    uz.list_invoices = counted_list
    for _ in range(10):
        await service.warm_invoices(conn, uz)
    warmed = list(lists)
    ok(warmed and all(x == 0 for x in warmed)
       and any(k[1] == 900 for k in service._inv_cache), f"kesh to'lmadi: {warmed} {list(service._inv_cache)}")
    await conn.execute("UPDATE tasks SET status='active', booked_ms=NULL, last_slot_ms=NULL, days=? WHERE id=?", (day(NEAR), mk[1]))
    await conn.commit()
    lists.clear()
    uz.sets, uz.slots, uz.reservation = [], [NEAR], None
    await check(mk[2])
    ok([x[2] for x in uz.sets] == [9002] and lists and all(x >= 1 for x in lists),
       f"band qilishdan oldin nakladnoy so'raldi: {lists} {uz.sets}")
    lists.clear()
    await service.warm_invoices(conn, uz)
    ok(not lists, f"yangi kesh qayta so'raldi: {lists}")
    uz.list_invoices = real_list3
    service.INVOICE_TTL, service.PACING = keep_ttl, keep_pacing
    service._inv_cache.clear()
    uz.get_slots, uz.extra = real_get, []
    await conn.execute("DELETE FROM tasks WHERE invoice_id IN (9001, 9002, 9003)")
    await conn.execute("DELETE FROM bookings WHERE invoice_number IN ('9001', '9002', '9003')")
    await conn.commit()

    # Cloudflare "Just a moment": hamma so'rov 10 daqiqa to'xtaydi, do'konlarni qayta tekshirish (sweep) qilinmaydi
    await days_task(None)
    shop_calls = []
    real_shops = uz.list_shops

    async def cf(*a):
        raise UzumApiError("HTTP 403 /seller/shop/1/v1/invoice/time-slot/get: <!DOCTYPE html><title>Just a moment...</title>", 403)

    async def shops_count(token):
        shop_calls.append(1)
        return await real_shops(token)

    uz.get_slots, uz.list_shops = cf, shops_count
    logging.disable(logging.CRITICAL)
    await tick()
    logging.disable(logging.NOTSET)
    ok(service._backoff.get(svc, 0) > time.time() + 500 and not shop_calls, f"Cloudflare: {service._backoff} {shop_calls}")
    uz.get_slots, uz.list_shops = real_get, real_shops
    service._backoff.clear()

    # akkauntdan so'rovlar orasida pauza: navbati bir vaqtga to'g'ri kelsa ham birdaniga ketmaydi
    service.PACING, keep_gap2, service.CHECK_GAP = True, service.CHECK_GAP, 0.2
    service._last_check.clear()
    await service.set_safe(conn, False)
    t0 = time.monotonic()
    for _ in range(3):
        await service.pace(conn, svc)
    ok(0.35 <= time.monotonic() - t0 < 1, f"pauza: {time.monotonic() - t0:.2f}")
    service._backoff[svc] = time.time() + 60
    t0 = time.monotonic()
    await service.pace(conn, svc)
    ok(time.monotonic() - t0 < 0.1, "tanaffusda kutdi")
    service._backoff.clear()
    service.PACING, service.CHECK_GAP = False, keep_gap2

    # bitta kreditga parallel ikki band qilish bo'lmasin
    await conn.execute("INSERT INTO orders (tg_id, pay_amount, status, created) VALUES (77, 5000, 'paid', 1)")
    holds = await asyncio.gather(*(billing.hold(conn, 77, i, 9) for i in range(5)))
    ok(sum(holds) == 1, f"bitta kreditga {sum(holds)} ta")
    await billing.release_stale(conn)
    ok(await billing.balance(conn, 77) == 5000, "qotgan pul qaytmadi")

    # admin orqali zaxira tasdiq: bir marta, faqat admin
    await r.tap("pay:10000")
    o2 = await db.fetchone(conn, "SELECT * FROM orders WHERE tg_id=20 ORDER BY id DESC")
    await r.tap(f"paychk:{o2['id']}")
    ok(not (await billing.get_order(conn, o2["id"]))["review"], "juda erta adminga ketdi")
    await conn.execute("UPDATE orders SET created=created-300 WHERE id=?", (o2["id"],))
    n = len(session.calls)
    await r.tap(f"paychk:{o2['id']}")
    await r.tap(f"paychk:{o2['id']}")
    sent = [c for c in session.calls[n:] if isinstance(c, SendMessage) and c.chat_id == 1]
    ok(len(sent) == 1 and "o'zingiz tekshirib" in sent[0].text, "admin xabari")
    before = await billing.balance(conn, 20)
    before_ok = await billing.balance(conn, 20)
    out = await admin.tap(f"adm:ok:{o2['id']}")
    ok("bank ilovasida o'zingiz ko'rdingizmi" in out and await billing.balance(conn, 20) == before_ok
       and admin.buttons() == [f"adm:yes:{o2['id']}", f"adm:back:{o2['id']}"], f"birinchi bosishda tasdiqlandi: {out}")
    out = await admin.tap(f"adm:back:{o2['id']}")
    ok("ko'rdingizmi" not in out and admin.buttons() == [f"adm:ok:{o2['id']}", f"adm:no:{o2['id']}"], f"ortga: {out}")
    await admin.tap(f"adm:ok:{o2['id']}")
    await admin.tap(f"adm:yes:{o2['id']}")
    await admin.tap(f"adm:yes:{o2['id']}")
    ok(await billing.balance(conn, 20) == before + o2["pay_amount"], "ikki marta qo'shildi")
    ok(await billing.hold(conn, 1, 5, 5) and await billing.balance(conn, 1) == 0, "admin uchun bepul emas")

    # bank xabarini tahlil qilish: faqat aniq tushum o'tadi
    card = {"1234": ""}
    good = "🎉 Пополнение\n➕ {} UZS\n📍 P2P\n💳 HUMOCARD *1234\n🕓 12:00\n💰 1.000.000,00 UZS"
    for s in ("5.037,00", "5 037,00", "5\u00a0037.00", "5,037.00", "5037", "5037.00"):
        ok(payments.parse_income(good.format(s), card) == (5037, "1234"), f"tanilmadi: {s}")
    for s in ("5.037,50", "50.37", "5.03.7", "", "0"):
        ok(payments.parse_income(good.format(s), card) is None, f"noto'g'ri summa: {s}")
    base = good.format("5.037,00")
    for bad in (base.replace("➕", "➖"), base.replace("*1234", "*9999"), base.replace("*1234", "*12345"),
                base.replace("💳 HUMOCARD *1234", ""), base.replace("Пополнение", "Отмена"), base + "\n➕ 1,00 UZS",
                base + "\n➖ 100,00 UZS", base.replace("UZS", "USD"), "1234 ➕ 5037", ""):
        ok(payments.parse_income(bad, card) is None, f"o'tib ketdi: {bad!r}")
    ok(payments.parse_income(base, {}) is None, "kartasiz o'tdi")
    ok(payments.parse_income(base, {"1234": "", "9999": ""}) == (5037, "1234"), "kartalardan biri")
    ok(payments.parse_income(base + "\n💳 *9999", {"1234": "", "9999": ""}) is None, "ikki kartali xabar o'tdi")
    ok(billing.parse_cards("9860 0000 0000 1234, 9860000000005678,") == {"1234": "9860 0000 0000 1234", "5678": "9860 0000 0000 5678"}, "kartalar")
    for bad in ("9860 1234", "karta raqami", "9860000000001234,9860111111111234"):
        try:
            billing.parse_cards(bad)
            ok(False, f"yaroqsiz karta o'tdi: {bad}")
        except ValueError:
            pass
    ok(billing.parse_cards("") == {}, "bo'sh")

    # tinglovchi: begona, chiquvchi va uzatilgan xabar o'tmaydi, takror hisoblanmaydi
    class Msg:
        def __init__(self, i, text, sender=500, out=False, fwd=None):
            self.id, self.raw_text, self.sender_id, self.out, self.fwd_from = i, text, sender, out, fwd
            self.date = datetime.now(timezone.utc)

    class FakeClient:
        msgs = []

        async def iter_messages(self, peer, reverse, min_id=0, offset_date=None):
            for m in self.msgs:
                if m.id > min_id:
                    yield m

    class Peer:
        id = 500

    await r.tap("pay:5000")
    ok("подтвердит админ" in r.out[0].text, "tinglovchisiz avtomatik va'da qilindi")
    o3 = await db.fetchone(conn, "SELECT * FROM orders WHERE tg_id=20 ORDER BY id DESC")
    msg3 = f"➕ {o3['pay_amount']} UZS\n💳 *0000"
    notified = []

    async def on_paid(order):
        notified.append(order["id"])
        raise RuntimeError("mijoz botni bloklagan")

    logging.disable(logging.CRITICAL)
    fc, before = FakeClient(), await billing.balance(conn, 20)
    fc.msgs = [Msg(1, msg3, out=True), Msg(2, msg3, sender=7), Msg(3, msg3, fwd=object())]
    await payments.poll_once(conn, fc, Peer, on_paid)
    ok(await billing.balance(conn, 20) == before and payments.alive(), "soxta xabar o'tdi")
    fc.msgs += [Msg(4, msg3), Msg(5, msg3), Msg(6, "oddiy xabar")]
    await payments.poll_once(conn, fc, Peer, on_paid)
    await payments.poll_once(conn, fc, Peer, on_paid)
    ok(await billing.balance(conn, 20) == before + o3["pay_amount"] and notified == [o3["id"]], "avtomatik tasdiq")
    await conn.execute("DELETE FROM settings WHERE key='pay_last_id:500'")
    await payments.poll_once(conn, fc, Peer, on_paid)
    ok(await billing.balance(conn, 20) == before + o3["pay_amount"] and len(notified) == 1, "qayta o'qishda takror hisoblandi")
    ok("Оплата получена" in await r.tap(f"paychk:{o3['id']}"), "to'langan buyurtma")
    await r.tap("pay:5000")
    ok("автоматически" in r.out[0].text, "avtomatik matn")
    sent = json.dumps(session.prepare_value(r.out[0].reply_markup, bot, {}, _dumps_json=False))
    ok('"copy_text": {"text": "0000000000000000"}' in sent and "paychk:" in sent, "nusxalash tugmasi")

    # to'liq aylanish: sessiya uzilsa, adminga yoziladi; tekshirish tugmasi darhol so'raydi
    class LiveClient(FakeClient):
        auth = True

        def is_connected(self):
            return True

        async def is_user_authorized(self):
            return self.auth

        async def get_entity(self, name):
            return type("E", (), {"id": 500, "bot": True})

        async def disconnect(self):
            pass

    o4 = await db.fetchone(conn, "SELECT * FROM orders WHERE tg_id=20 ORDER BY id DESC")
    live, real_new = LiveClient(), payments.new_client
    payments.new_client = lambda: live
    loop = asyncio.create_task(payments.run(conn, bot, lambda o: app.notify_paid(bot, o)))
    await asyncio.sleep(0.2)
    live.msgs = [Msg(50, f"+ {o4['pay_amount']}.00 UZS\n*0000")]
    ok("Оплата получена" in await r.tap(f"paychk:{o4['id']}"), "tugma darhol tekshirmadi")
    loop.cancel()
    await asyncio.gather(loop, return_exceptions=True)
    live.auth, n = False, len(session.calls)
    await asyncio.wait_for(payments.run(conn, bot, None), 5)
    ok(any("payment_login" in (c.text or "") for c in session.calls[n:]) and not payments.alive(), "uzilish xabari")
    payments.new_client = real_new
    logging.disable(logging.NOTSET)

    # aynan so'ralgan summa; bir vaqtda bitta summani faqat bitta mijoz kutadi
    for s, want in (("25000", 25000), ("25 000", 25000), ("25.000", 25000), ("1000", 1000), ("999", None), ("10000001", None),
                    ("-5000", None), ("5000.5", None), ("abc", None), ("", None), ("٥٠٠٠", None)):
        ok(billing.parse_topup(s) == want, f"summa: {s!r}")
    await conn.execute("UPDATE orders SET created=created-90000")
    await a.tap("pay:other")
    ok("25000" in await a.say("salom"), "yomon summa")
    ok("<b>33 333 so'm" in await a.say("33 333"), "o'zi yozgan summa")
    await a.tap("pay:other")
    await a.say("📋 Kuzatuvlarim")
    ok("Karta orqali" not in await a.say("44000"), "menyudan keyin summa qabul qilindi")

    async def race(tg):
        try:
            return (await billing.create_order(conn, tg, 7000))["tg_id"]
        except billing.AmountBusy as e:
            return e

    res = await asyncio.gather(*(race(600 + i) for i in range(5)))
    won = [x for x in res if isinstance(x, int)]
    ok(len(won) == 1 and all(x.free == 7001 and 19 <= x.minutes <= 21 for x in res if not isinstance(x, int)), f"summa band emas: {res}")
    n = len(session.calls)
    ok("boshqa mijoz" in await a.tap("pay:7000") and {"pay:7000", "pay:7001"} <= set(a.buttons()), "band summa matni")
    ok("<b>7 001 so'm" in await a.tap("pay:7001"), "taklif qilingan summa")
    o7 = await db.fetchone(conn, "SELECT * FROM orders WHERE pay_amount=7000")
    # kechikkan to'lov keyingi mijozga o'tib ketmasin: avvalgi muddat tugamaguncha summa band
    await conn.execute("UPDATE orders SET created=? WHERE id=?", (time.time() - 15 * 60, o7["id"]))
    ok(not isinstance(await race(700), int), "muddat tugamay summa bo'shadi")
    ok((await billing.match_incoming(conn, "l1", 7000, time.time(), "0000"))[1]["tg_id"] == won[0], "kechikkan to'lov egasi")
    ok(await race(700) == 700, "to'langach summa bo'shamadi")
    ok((await billing.match_incoming(conn, "l2", 7000, time.time() + 21 * 60, "0000"))[0] == "unmatched", "20 daqiqadan keyin o'tdi")
    # bitta mijozning ikki buyurtmasi: bitta to'lov bitta buyurtma
    await conn.execute("UPDATE orders SET created=created-500 WHERE tg_id=700")
    await race(700)
    ok((await billing.match_incoming(conn, "l3", 7000, time.time(), "0000"))[0] == "paid" and await billing.balance(conn, 700) == 7000, "ikki buyurtma")
    # har xil mijozlarning bir xil ochiq buyurtmasi (eski baza): hech kimga yozilmaydi
    await conn.executemany("INSERT INTO orders (tg_id, pay_amount, status, created) VALUES (?, 8000, 'pending', ?)",
                           [(801, time.time()), (802, time.time())])
    ok((await billing.match_incoming(conn, "l4", 8000, time.time(), "0000"))[0] == "unmatched", "noaniq to'lov yozildi")
    o8 = await db.fetchone(conn, "SELECT * FROM orders WHERE tg_id=801")
    ok(len(await billing.unmatched(conn, o8)) == 1, "egasiz tushum ko'rinmadi")
    await admin.tap(f"adm:yes:{o8['id']}")
    ok(await billing.balance(conn, 801) == 8000 and not await billing.unmatched(conn, o8), "tasdiqlangan tushum qayta ko'rindi")
    # 3 karta: navbat bilan, bitta summani uch mijoz bir vaqtda kutadi, to'lov kartasi bo'yicha egasiga tushadi
    billing.CARDS = billing.parse_cards("9860000000001111,9860000000002222,9860000000003333")
    res = await asyncio.gather(*(race(1000 + i) for i in range(5)), return_exceptions=True)
    rows = await db.fetchall(conn, "SELECT * FROM orders WHERE tg_id BETWEEN 1000 AND 1004 AND pay_amount=7000")
    ok(len(rows) == 3 and {x["card"] for x in rows} == set(billing.CARDS), f"kartalar taqsimoti: {[tuple(x) for x in rows]}")
    busy = [x for x in res if isinstance(x, billing.AmountBusy)]
    ok(len(busy) == 2 and busy[0].free == 7001, "uchala karta band bo'lganda")
    ts = time.time()
    for i, x in enumerate(rows):
        kind, o = await billing.match_incoming(conn, f"c{i}", 7000, ts, x["card"])
        ok(kind == "paid" and o["tg_id"] == x["tg_id"], "to'lov boshqa mijozga yozildi")
        ok((await billing.match_incoming(conn, f"d{i}", 7000, ts, x["card"]))[0] == "unmatched", "ikkinchi to'lov o'tdi")
    ok(await race(1003) == 1003 and (await billing.match_incoming(conn, "e1", 7000, time.time(), "9999"))[0] == "unmatched", "begona karta")
    seq = [(await billing.create_order(conn, 1100 + i, 9000 + i))["card"] for i in range(6)]
    ok(seq[:3] == seq[3:] and len(set(seq)) == 3, f"navbat: {seq}")
    # .env dan olib tashlangan karta qayta ko'rsatilmaydi
    o9 = await billing.create_order(conn, 1200, 9500)
    billing.CARDS = {k: v for k, v in billing.CARDS.items() if k != o9["card"]}
    ok((await billing.create_order(conn, 1200, 9500))["card"] in billing.CARDS, "o'chirilgan karta berildi")
    ok("9860 0000 0000" in await a.tap("pay:9700"), "karta matni")
    for i in range(10):
        ok(await billing.create_order(conn, 900, 50000 + i), "buyurtma")
    ok(await billing.create_order(conn, 900, 60000) is None, "buyurtma limiti")
    # admin paneli
    async def bal(uid):
        return await billing.balance(conn, uid)

    anon = Client(dp, bot, session, 4242)
    for text in ("/admin",):
        ok("Admin paneli" not in await a.say(text) and "Admin paneli" not in await anon.say(text), "begona panelni ochdi")
    before = await bal(10)
    for data in ("ap:home", "ap:fin", "ap:log:all", "ap:give:10:5000"):
        ok(await a.tap(data, mid=900) == "", f"begona tugma ishladi: {data}")
    ok(await bal(10) == before, "begona o'ziga bonus berdi")
    a.user = User(id=10, is_bot=False, first_name="Ali <b>", username="ali_shop", language_code="uz")
    await a.say("/start")
    ok("Admin paneli" in await admin.say("/admin") and "ap:users:0" in admin.buttons(), "panel")
    await admin.tap("ap:users:0")
    ok("ap:user:10" in admin.buttons(), "ro'yxat")
    out = await admin.tap("ap:user:10")
    ok("Ali &lt;b&gt;" in out and "@ali_shop" in out and "ap:bonus:10" in admin.buttons(), out)
    await admin.tap("ap:find")
    ok("Topilmadi" in await admin.say("@yoq"), "topilmadi")
    ok("@ali_shop" in await admin.say("@Ali_Shop"), "username bo'yicha qidiruv")
    await admin.tap("ap:find")
    ok("@ali_shop" in await admin.say("10"), "ID bo'yicha qidiruv")
    # bonus: tasdiqlanmaguncha yozilmaydi, ikki marta bosilsa ham bir marta
    await admin.tap("ap:bonus:10")
    for bad in ("abc", "0", "999", "1000001", "--5000", "5000x"):
        ok("Bonus summasini" in await admin.say(bad), f"yomon bonus: {bad}")
    ok("Tasdiqlaysizmi" in await admin.say("5 000") and await bal(10) == before, "tasdiqsiz yozildi")
    ok("ap:give:10:5000" in admin.buttons(), "tasdiq tugmasi")
    t_un = (await conn.execute("INSERT INTO tasks (tg_id, shop_ref, invoice_id, deadline_ms, status) VALUES (10, ?, 77, ?, 'unpaid')",
                               (refs[58006], FAR))).lastrowid
    await conn.commit()
    out = await admin.tap("ap:give:10:5000", mid=901)
    ok("Sizga <b>5 000" in out and "Bajarildi" in out and await bal(10) == before + 5000, out)
    ok((await db.fetchone(conn, "SELECT status FROM tasks WHERE id=?", (t_un,)))["status"] == "active", "kutgan kuzatuv yoqilmadi")
    await conn.execute("DELETE FROM tasks WHERE id=?", (t_un,))
    await conn.commit()
    await asyncio.gather(*(billing.give_bonus(conn, "race", 10, 1000, 1) for _ in range(5)))
    await admin.tap("ap:give:10:5000", mid=901)
    ok(await bal(10) == before + 6000, "bonus ikki marta yozildi")
    # qaytarib olish: noldan pastga tushmaydi, mijozga xabar bormaydi
    await admin.tap(f"ap:give:10:-{before + 6001}", mid=902)
    ok(await bal(10) == before + 6000, "balans manfiy bo'ldi")
    out = await admin.tap("ap:give:10:-6000", mid=903)
    ok("bonus berildi" not in out and await bal(10) == before, "qaytarib olish")
    # xabar yetmasa ham bonus yoziladi
    real_send = session.make_request

    async def blocked(b, method, timeout=None):
        if isinstance(method, SendMessage) and method.chat_id == 10:
            raise RuntimeError("blocked")
        return await real_send(b, method, timeout)
    session.make_request = blocked
    ok("xabar yetmadi" in await admin.tap("ap:give:10:1000", mid=904) and await bal(10) == before + 1000, "bloklagan mijoz")
    session.make_request = real_send
    # moliya: bonus va admin to'lovi tushum emas, xarajat foydani kamaytiradi
    f0 = await app.admin.finance(conn)
    await conn.execute("INSERT INTO orders (tg_id, pay_amount, status, created, paid_at) VALUES (10, 30000, 'paid', 1, ?)", (time.time(),))
    await conn.execute("INSERT INTO orders (tg_id, pay_amount, status, created, paid_at) VALUES (1, 99000, 'paid', 1, ?)", (time.time(),))
    await conn.execute("INSERT INTO orders (tg_id, pay_amount, status, created, paid_at) VALUES (10, 7000, 'paid', 1, ?)", (time.time() - 10 * 86400,))
    await conn.commit()
    await admin.tap("ap:exp")
    for bad in ("server", "60000", "abc 60000"):
        ok("Summa va izoh" in await admin.say(bad), f"yomon xarajat: {bad}")
    ok("Tushum va foyda" in await admin.say("12 000 server <1>"), "xarajat")
    f1 = await app.admin.finance(conn)
    d = {p: tuple(y - x for x, y in zip(f0[p], f1[p])) for p in ("today", "week", "month", "all")}
    ok(d["today"] == d["week"] == (30000, 12000, 18000) and d["month"] == d["all"] == (37000, 12000, 25000), d)
    ok(f1["left"] - f0["left"] == 37000 and f1["bonus"] == f0["bonus"], "qoldiq")
    total = 0
    for u in await db.fetchall(conn, "SELECT DISTINCT tg_id FROM (SELECT tg_id FROM orders UNION SELECT tg_id FROM bonuses UNION SELECT tg_id FROM charges)"):
        total += await bal(u["tg_id"]) if u["tg_id"] != 1 else 0
    ok(f1["left"] == total, f"qoldiq balanslar yig'indisiga teng emas: {f1['left']} {total}")
    await admin.tap("ap:exps")
    expdel = [b for b in admin.buttons() if b.startswith("ap:expdel:")]
    ok(len(expdel) == 1 and "yozilmagan" in await admin.tap(expdel[0]), "xarajat o'chmadi")
    out = await admin.tap("ap:books:0")
    ok("5 000 so'm" in out and "Asil &lt;shop&gt;" in out and "@ali_shop" in out and "tekshirilmadi" in out, out)
    await conn.executemany("INSERT INTO bookings (tg_id, shop_title, invoice_number, slot_ms, verified, ts) VALUES (10, 'S', '55', ?, 1, ?)",
                           [(FAR, time.time() + i) for i in range(app.admin.PAGE)])
    await conn.commit()
    out = await admin.tap("ap:books:0")
    ok(out.count("№55") == app.admin.PAGE and "ap:books:1" in admin.buttons(), out)
    out = await admin.tap("ap:books:1")
    ok("№55" not in out and "Asil &lt;shop&gt;" in out and "ap:books:0" in admin.buttons(), out)
    await conn.execute("DELETE FROM bookings WHERE invoice_number='55'")
    await conn.commit()
    n0 = len(session.calls)
    await a.tap("ap:books:0")
    ok(not any("nakladnoylar:" in (getattr(x, "text", "") or "") for x in session.calls[n0:]), "begona ko'rdi")
    out = await admin.tap("ap:events")
    ok("🎁 bonus" in out and "💳 to'lov" in out and "@ali_shop" in out, out)
    # log: token ko'rinmaydi, xatolar alohida
    log_file = Path(TMP) / "bot.log"
    log_file.write_text("2026-01-01 10:00:00,000 INFO a: oddiy\n2026-01-01 10:00:01,000 ERROR b: buzildi 123:x <t>\nTraceback\n  x\nValueError: oxiri\n", encoding="utf-8")
    out = await admin.tap("ap:log:err")
    ok("buzildi *** &lt;t&gt;" in out and "ValueError: oxiri" in out and "oddiy" not in out and "Traceback" not in out, out)
    ok("oddiy" in await admin.tap("ap:log:all"), "log")
    log_file.unlink()
    ok("bo'sh" in await admin.tap("ap:log:err"), "bo'sh log")
    # sahifalash
    await conn.executemany("INSERT INTO users (tg_id, lang, name) VALUES (?, 'uz', 'N')", [(70000 + i,) for i in range(20)])
    await conn.commit()
    await admin.tap("ap:users:0")
    ok("ap:users:1" in admin.buttons(), "keyingi sahifa")
    await admin.tap("ap:users:1")
    ok("ap:users:0" in admin.buttons(), "oldingi sahifa")
    await conn.execute("DELETE FROM users WHERE tg_id>=70000")
    await conn.commit()
    # menyu tugmasi kutilayotgan summa bo'lib ketmaydi
    await admin.tap("ap:bonus:10")
    await admin.say("📋 Kuzatuvlarim")
    ok("Tasdiqlaysizmi" not in await admin.say("5000"), "eski holat qoldi")
    # admin sayti
    await conn.execute("UPDATE orders SET created=100000 WHERE created<0")  # Windows manfiy vaqtni o'qiy olmaydi
    await conn.commit()
    web = app.web
    granted = []

    async def grant(*args):
        granted.append(args)
        return await app.grant_bonus(bot, *args)

    from aiohttp.test_utils import TestClient, TestServer
    async with TestClient(TestServer(web.create_app(lambda: conn, grant))) as http:
        http.session._cookie_jar.clear()
        cookie = {}

        async def req(method, path, hdr=None, **data):
            r = await http.request(method, path, data=data or None, headers=hdr if hdr is not None else cookie, allow_redirects=False)
            body = await r.text()
            ok("default-src 'none'" in r.headers["Content-Security-Policy"] and r.headers["Cache-Control"] == "no-store", f"sarlavhalar: {path}")
            http.session._cookie_jar.clear()
            return r, body

        # kirmagan odam hech narsa ko'rmaydi va qila olmaydi
        for path in ("/", "/users", "/users/10", "/bookings", "/finance", "/events", "/logs", "/yoq"):
            r, body = await req("GET", path)
            ok(r.status == 401 and "@ali_shop" not in body, f"himoyasiz sahifa: {path}")
        for path in ("/users/10/bonus", "/expenses", "/expenses/1/delete", "/logout"):
            ok((await req("POST", path, amount="5000", key="web:" + "a" * 24, note="x"))[0].status == 401, f"himoyasiz amal: {path}")
        ok(not granted, "kirmasdan bonus")
        for bad in ("", "xato"):
            ok((await req("POST", "/login", t=bad))[0].status == 403, "soxta token")
        stranger = web.login_link(10).split("t=")[1]
        ok((await req("POST", "/login", t=stranger))[0].status == 403, "admin bo'lmagan kirdi")
        expired = web.login_link(1).split("t=")[1]
        web._logins[web._hash(expired)] = (1, time.time() - 1)
        ok((await req("POST", "/login", t=expired))[0].status == 403, "eskirgan havola")

        # havola: ochish tokenni sarflamaydi, kirish faqat bir marta
        old_url, app.ADMIN_URL, web.ADMIN_URL = app.ADMIN_URL, "https://p.example", "https://p.example"
        await admin.say("/admin")
        ok("ap:site" in admin.buttons(), "sayt tugmasi")
        await a.tap("ap:site")
        ok(not a.out, "begona havola oldi")
        await admin.tap("ap:site")
        url = admin.out[-1].reply_markup.inline_keyboard[0][0].url
        ok(url.startswith("https://p.example/login?t="), url)
        token = url.split("t=")[1]
        for _ in range(2):
            ok((await req("GET", f"/login?t={token}"))[0].status == 200, "kirish sahifasi")
        ok("<script" not in (await req("GET", "/login?t=%22%3E%3Cscript%3E"))[1], "token orqali HTML")
        r, _ = await req("POST", "/login", t=token)
        raw = r.headers["Set-Cookie"]
        ok(r.status == 303 and all(x in raw for x in ("__Host-admin=", "HttpOnly", "Secure", "SameSite=Lax", "Path=/")), raw)
        ok((await req("POST", "/login", t=token))[0].status == 403, "havola ikki marta ishladi")
        cookie["Cookie"] = raw.split(";")[0]

        # sahifalar
        for path, want in (("/", "Kunlik tushum"), ("/users", "@ali_shop"), ("/users?q=ALI_s", "@ali_shop"), ("/users?q=%40ali", "@ali_shop"),
                           ("/users?p=999", "Topilmadi"), ("/users?p=-1", "@ali_shop"), ("/users?q=%25", "Topilmadi"), ("/users/10", "Ali &lt;b&gt;"),
                           ("/finance", "Xarajatlar"), ("/events", "🎁 Bonus"), ("/logs", "Hozircha"), ("/logs?errors=1", "Hozircha")):
            r, body = await req("GET", path)
            ok(r.status == 200 and want in body and "<b>\" " not in body and "Ali <b>" not in body, f"{path}: {r.status}")
        ok((await req("GET", "/users/999999"))[0].status == 404 and (await req("GET", "/users/abc"))[0].status == 404, "yo'q foydalanuvchi")
        log_file.write_text("2026-01-01 10:00:01,000 ERROR b: 123:x <img>\n", encoding="utf-8")
        body = (await req("GET", "/logs?errors=1"))[1]
        ok("*** &lt;img&gt;" in body and "123:x" not in body, "logda token yoki HTML")
        log_file.unlink()

        # olib berilganlar: kimga, qachon, qaysi nakladnoy; HTML ekranlanadi
        await conn.execute("INSERT INTO bookings (tg_id, shop_title, invoice_number, slot_ms, verified, ts) VALUES (10, '<b>x</b>', '77001', ?, NULL, NULL)", (FAR,))
        await conn.commit()
        seen = ""
        for p in range(3):
            r, body = await req("GET", f"/bookings?p={p}")
            ok(r.status == 200, "olib berilganlar")
            seen += body
        ok("№77001" in seen and "&lt;b&gt;x" in seen and "<b>x</b>" not in seen and "noma&#x27;lum" not in seen and "eski yozuv" in seen, "eski yozuv")
        ok("Asil &lt;shop&gt;" in seen and "@ali_shop" in seen and "✅ tekshirildi" in seen and "tekshirilmadi" in seen and "5 000" in seen, "olib berilganlar")
        ok((await req("GET", "/bookings?p=abc"))[0].status == 200 and (await req("GET", "/bookings?p=-1"))[0].status == 200, "yomon sahifa")
        body = (await req("GET", "/users/10"))[1]
        ok("№77001" in body and "Olib berilgan nakladnoylar:" in body, "foydalanuvchi sahifasi")
        ok("№9000" not in body, "birovning band qilishi ko'rindi")
        ok("Oxirgi olib berilganlar" in (await req("GET", "/"))[1], "bosh sahifa")
        await conn.execute("DELETE FROM bookings WHERE invoice_number='77001'")
        await conn.commit()

        # CSRF tokensiz amal o'tmaydi
        sess = next(iter(web._sessions.values()))
        ok((await req("POST", "/users/10/bonus", amount="5000", key="web:" + "a" * 24))[0].status == 403, "CSRF")
        ok((await req("POST", "/expenses", amount="5000", note="x", csrf="soxta"))[0].status == 403, "CSRF xarajat")
        ok(not granted, "CSRF orqali bonus")

        # bonus: tasdiq sahifasi, keyin bir marta
        c0 = sess["csrf"]
        b0 = await bal(10)
        for bad in ("abc", "999", "1000001"):
            ok((await req("POST", "/users/10/bonus", csrf=c0, amount=bad))[0].status == 400, f"yomon summa {bad}")
        r, body = await req("POST", "/users/10/bonus", csrf=c0, amount="5 000")
        ok(r.status == 200 and "Tasdiqlash" in body and await bal(10) == b0, "tasdiqsiz yozildi")
        key = body.split('name=key value="')[1].split('"')[0]
        ok((await req("POST", "/users/10/bonus", csrf=c0, amount="5000", key="1:1"))[0].status == 400, "begona kalit")
        for want in ("ok", "duplicate"):
            r, _ = await req("POST", "/users/10/bonus", csrf=c0, amount="5000", key=key)
            ok(r.status == 303 and r.headers["Location"] == f"/users/10?done={want}", r.headers["Location"])
        ok(await bal(10) == b0 + 5000, "saytdagi bonus")
        ok("allaqachon" in (await req("GET", "/users/10?done=duplicate"))[1], "natija yozuvi")
        ok((await req("POST", "/users/999999/bonus", csrf=c0, amount="5000", key=key))[0].status == 404, "yo'q odamga bonus")

        # xarajat
        ok((await req("POST", "/expenses", csrf=c0, amount="abc", note="x"))[0].status == 400, "yomon xarajat")
        ok((await req("POST", "/expenses", csrf=c0, amount="60 000", note="<i>server"))[0].status == 303, "xarajat")
        body = (await req("GET", "/finance"))[1]
        ok("&lt;i&gt;server" in body and "60 000" in body, "xarajat ko'rinmadi")
        eid = body.split('action="/expenses/')[1].split("/")[0]
        await req("POST", f"/expenses/{eid}/delete", csrf=c0)
        ok("yozilmagan" in (await req("GET", "/finance"))[1], "xarajat o'chmadi")
        days = await app.admin.daily(conn, 30)
        ok(len(days) == 30 and sum(v for _, v in days) == (await app.admin.finance(conn))["month"][0], "grafik yig'indisi")
        ok(web.chart([("01.01.2026", 0)] * 30) and web.chart([("01.01.2026", 12_345_678)] * 30), "grafik")

        # adminlikdan chiqarilgan odamning sessiyasi ishlamaydi; chiqish sessiyani o'chiradi
        sess["tg"] = 10
        ok((await req("GET", "/"))[0].status == 401, "sobiq admin kirdi")
        sess["tg"] = 1
        ok((await req("POST", "/logout", csrf=c0))[0].status == 303 and (await req("GET", "/"))[0].status == 401, "chiqish")
        app.ADMIN_URL = web.ADMIN_URL = old_url
        await admin.say("/admin")
        ok("ap:site" not in admin.buttons(), "sayt o'chiq, tugma bor")
    # ismlar: ID o'rniga ism va username; yo'qlari Telegram'dan olinadi
    class Chats:
        async def get_chat(self, uid):
            if uid == 81002:
                raise RuntimeError("chat not found")
            return Chat(id=uid, type="private", first_name="Vali", last_name="<Savdo>", username="vali_s")

    await conn.executemany("INSERT INTO users (tg_id, lang) VALUES (?, 'uz')", [(81001,), (81002,)])
    await conn.commit()
    await app.admin.fill_profiles(conn, Chats())
    ok(await app.admin.display_name(conn, 81001) == "Vali <Savdo> (@vali_s)", "ism olinmadi")
    ok(await app.admin.display_name(conn, 81002) == "Nomsiz …1002" and await app.admin.display_name(conn, 5551234) == "Nomsiz …1234", "nomsiz")
    out = await admin.tap("ap:user:81001")
    ok("Vali &lt;Savdo&gt;" in out and "@vali_s" in out and "81001" not in out, out)
    ok("81002" not in await admin.tap("ap:user:81002"), "ID ko'rindi")
    await admin.tap("ap:users:0")
    labels = [b.text for row in admin.out[-1].reply_markup.inline_keyboard for b in row]
    ok(any("Vali <Savdo> (@vali_s)" in x for x in labels) and not any("81001" in x for x in labels), labels)
    old_orders = await db.fetchone(conn, "SELECT MAX(id) m FROM orders")
    await conn.execute("INSERT INTO orders (tg_id, pay_amount, status, created) VALUES (81001, 4321, 'pending', ?)", (time.time() - 300,))
    await conn.commit()
    vali = Client(dp, bot, session, 81001)
    vali.user = User(id=81001, is_bot=False, first_name="Vali", last_name="<Savdo>", username="vali_s", language_code="uz")
    out = await vali.tap(f"paychk:{old_orders['m'] + 1}")
    ok("Mijoz: Vali &lt;Savdo&gt; (@vali_s)" in out and "81001" not in out, out)
    await conn.execute("DELETE FROM orders WHERE id>?", (old_orders["m"],))
    await conn.commit()
    async with TestClient(TestServer(web.create_app(lambda: conn, grant))) as http:
        tok = web.login_link(1).split("t=")[1]
        r = await http.post("/login", data={"t": tok}, allow_redirects=False)
        hdr = {"Cookie": r.headers["Set-Cookie"].split(";")[0]}
        http.session._cookie_jar.clear()
        for path in ("/users", "/users?q=vali", "/users/81001", "/events"):
            visible = re.sub(r"<[^>]*>", " ", await (await http.get(path, headers=hdr)).text())
            ok("81001" not in visible and "81002" not in visible, f"ID ko'rindi: {path}")
            if path != "/events":
                ok("Vali &lt;Savdo&gt;" in visible and "@vali_s" in visible, f"ism yo'q: {path}")
    await conn.execute("DELETE FROM users WHERE tg_id>81000")
    await conn.commit()

    # bekor qilingan buyurtma eski tugma yoki kechikkan bank xabari bilan to'lanmaydi
    cur = await conn.execute("INSERT INTO orders (tg_id, pay_amount, card, status, created) VALUES (90003, 43217, '0000', 'cancelled', ?)",
                             (time.time(),))
    oc = cur.lastrowid
    await conn.commit()
    ok("bekor qilingan" in await admin.tap(f"adm:yes:{oc}") and not await billing.mark_paid(conn, oc, "x"), "bekor qilingan to'landi")
    mi = await billing.match_incoming(conn, "c:1", 43217, time.time(), "0000")
    ok(mi[0] == "unmatched", f"bekor qilinganga tushum bog'landi: {mi[0]} {mi[1] and dict(mi[1])}")
    ok(await billing.balance(conn, 90003) == 0, "bekor qilingan balansga qo'shildi")

    # kanalga e'lon: faqat tasdiqlangan band qilish, mijoz ismi/ID siz; kanal xatosi jarayonni buzmaydi
    async def news_run(channel, verify_ok=True, fail=False):
        service.NEWS_CHANNEL = channel
        await conn.execute("UPDATE tasks SET status='stopped' WHERE status='active'")
        await conn.execute("INSERT INTO orders (tg_id, pay_amount, status, created) VALUES (20, 50000, 'paid', 1)")
        await days_task(None)
        uz.reservation, uz.left, uz.slots, uz.set_slot = None, 3, [FAR], real_set
        real_list2 = uz.list_invoices

        async def never(token, shop):
            items = await real_list2(token, shop)
            for i in items:
                i["timeSlotReservation"] = None
            return items

        if not verify_ok:
            uz.list_invoices = never
        real_send = bot.send_message

        async def send(chat_id, *args, **kw):
            if fail and chat_id == channel:
                raise RuntimeError("kanal yo'q")
            return await real_send(chat_id, *args, **kw)

        bot.send_message = send
        n = len(session.calls)
        logging.disable(logging.CRITICAL)
        try:
            await tick()
        finally:
            logging.disable(logging.NOTSET)
            bot.send_message, uz.list_invoices = real_send, real_list2
            service.NEWS_CHANNEL = ""
        sent = [c for c in session.calls[n:] if isinstance(c, SendMessage)]
        return [c for c in sent if c.chat_id == channel], [c for c in sent if c.chat_id == 20]

    keep_verify = service.VERIFY_TRIES
    keep_user = await db.fetchone(conn, "SELECT name, username FROM users WHERE tg_id=20")
    await conn.execute("UPDATE users SET name=?, username=? WHERE tg_id=20", ("Ali <V>", "alivali1234"))
    news, mine = await news_run("@test_news")
    post = news[0].text if news else ""
    ok(len(news) == 1 and "slot olindi" in post and "№9000" in post and service.fmt_ms(FAR) in post and "@yukkhati_bot" in post
       and "👤 Ali &lt;V&gt; — @alival***\n🏪" in post and "alivali" not in post and "20" not in post.split("№")[0]
       and mine and "Забронировано" in mine[0].text, f"kanal posti: {post}")
    await conn.execute("UPDATE users SET name=NULL, username=NULL WHERE tg_id=20")
    news, mine = await news_run("@test_news")
    post = news[0].text if news else ""
    ok(len(news) == 1 and "👤" not in post and "olindi!</b>\n🏪" in post, f"ismsiz kanal posti: {post}")
    await conn.execute("UPDATE users SET name=?, username=? WHERE tg_id=20", (keep_user["name"], keep_user["username"]) if keep_user else (None, None))
    ok(service.mask_username("ab") == "a***" and service.mask_username("abcdef") == "abc***", "username yashirish")
    service.VERIFY_TRIES = 1
    news, mine = await news_run("@test_news", verify_ok=False)
    ok(not news and mine, "tasdiqlanmagan band qilish kanalga chiqdi")
    service.VERIFY_TRIES = keep_verify
    news, mine = await news_run("@test_news", fail=True)
    ok(not news and mine and "Забронировано" in mine[0].text, "kanal xatosi mijoz xabarini buzdi")
    news, mine = await news_run("")
    ok(mine and not [c for c in session.calls[-5:] if isinstance(c, SendMessage) and c.chat_id == ""], "kanal bo'sh bo'lsa ham yuborildi")

    # ---------- hammaga xabar ----------
    broadcast.GAP = 0
    rec = await broadcast.recipients(conn)
    ok(len(rec) >= 2 and 1 not in rec and 0 not in rec, f"qabul qiluvchilar: {rec}")
    ok(f"{len(rec)} ta" in await admin.tap("ap:bc"), "tarqatish so'rovi")
    out = await admin.say("Yangilik <b>test</b>")
    mid = admin.n
    ok(f"{len(rec)} ta" in out and admin.buttons() == [f"ap:bcgo:{mid}", "ap:home"], f"tasdiq: {out}")
    session.blocked = {rec[0]}
    n = len(session.calls)
    ok("Yuborilmoqda" in await admin.tap(f"ap:bcgo:{mid}"), "boshlandi")
    await broadcast._task
    copies = [c for c in session.calls[n:] if isinstance(c, CopyMessage)]
    ok(sorted(c.chat_id for c in copies) == rec and all(c.from_chat_id == 1 and c.message_id == mid for c in copies),
       f"nusxalar: {[c.chat_id for c in copies]}")
    rep = [c.text for c in session.calls[n:] if isinstance(c, SendMessage) and c.chat_id == 1]
    ok(rep and f"Yetkazildi: {len(rec) - 1}" in rep[-1] and "bloklagan: 1" in rep[-1] and "Xato: 0" in rep[-1], f"hisobot: {rep}")
    session.blocked = set()
    n = len(session.calls)
    await admin.tap(f"ap:bcgo:{mid}")
    alerts = [c.text for c in session.calls[n:] if isinstance(c, AnswerCallbackQuery)]
    ok(not [c for c in session.calls[n:] if isinstance(c, CopyMessage)] and "allaqachon" in str(alerts), "ikki marta tarqatildi")
    # bot o'rtada qayta ishga tushsa: qolganlarga davom etadi, yuborilganlarga takror ketmaydi
    cur = await conn.execute("INSERT INTO broadcasts (admin_id, chat_id, msg_id, status, created) VALUES (1, 1, 77777, 'sending', 0)")
    bid = cur.lastrowid
    await conn.execute("INSERT INTO broadcast_sent VALUES (?, ?, 'ok')", (bid, rec[0]))
    await conn.commit()
    ok("hali tarqatilmoqda: 1 / " in await admin.tap("ap:bc"), "jarayon ko'rinmadi")
    n = len(session.calls)
    await admin.tap("ap:bcgo:88888")
    ok("hali tarqatilmoqda" in str([c.text for c in session.calls[n:] if isinstance(c, AnswerCallbackQuery)])
       and not await db.fetchone(conn, "SELECT 1 FROM broadcasts WHERE msg_id=88888"), "parallel tarqatish")
    n = len(session.calls)
    broadcast.start(conn, bot)
    await broadcast._task
    ok(sorted(c.chat_id for c in session.calls[n:] if isinstance(c, CopyMessage)) == rec[1:], "davom etish")
    # asl xabar o'chirilgan bo'lsa to'xtaydi va adminga aytadi
    session.copy_lost = True
    await conn.execute("INSERT INTO broadcasts (admin_id, chat_id, msg_id, status, created) VALUES (1, 1, 77778, 'sending', 0)")
    await conn.commit()
    n = len(session.calls)
    broadcast.start(conn, bot)
    await broadcast._task
    session.copy_lost = False
    ok(len([c for c in session.calls[n:] if isinstance(c, CopyMessage)]) == 1
       and "o'chirilgani" in str([c.text for c in session.calls[n:] if isinstance(c, SendMessage)])
       and (await db.fetchone(conn, "SELECT status FROM broadcasts WHERE msg_id=77778"))["status"] == "lost", "o'chirilgan xabar")

    # ---------- oylik obuna ----------
    r = Client(dp, bot, session, 20, "ru")
    billing.SUB, billing.SUB_DAYS = 70000, 30
    real_set_sub = uz.set_slot

    async def give(tg, amount):
        await conn.execute("INSERT INTO orders (tg_id, pay_amount, status, created) VALUES (?, ?, 'paid', 1)", (tg, amount))
        await conn.commit()

    s1 = Client(dp, bot, session, 90001)
    await give(90001, 50000)
    out = await s1.say("💳 Balans")
    ok("Obuna: <b>yo'q</b>" in out and "70 000 so'm / 30 kun" in out and "istalgancha" in out, out)
    ok(s1.buttons() == ["sub", "pay"] and "Obunani yoqish — 70 000" in s1.out[0].reply_markup.inline_keyboard[0][0].text, "obuna tugmasi")
    out = await s1.tap("sub")
    ok("Balansda 50 000 so'm" in out and "yana <b>20 000 so'm</b>" in out and s1.buttons() == ["pay:20000", "pay"], out)
    ok(await billing.sub_until(conn, 90001) == 0, "pul yetmasa ham obuna yoqildi")
    out = await s1.tap("pay")
    ok("Oylik obuna 70 000" in out and s1.buttons()[:2] == ["pay:70000", "pay:140000"], out)
    await give(90001, 20000)
    out = await s1.tap("sub")
    until = await billing.sub_until(conn, 90001)
    ok("Obuna yoqildi" in out and billing.fmt_day(until) in out and "Balans: 0 so'm" in out, out)
    ok(29.9 * 86400 < until - time.time() < 30.1 * 86400 and await billing.balance(conn, 90001) == 0, "30 kun emas")
    await give(90001, 70000)
    await s1.tap("sub")
    ok(59.9 * 86400 < await billing.sub_until(conn, 90001) - time.time() < 60.1 * 86400, "uzaytirish tugash sanasidan emas")
    out = await s1.say("💳 Balans")
    ok("gacha faol" in out and "uzaytirish" in s1.out[0].reply_markup.inline_keyboard[0][0].text, out)
    ok(await billing.can_watch(conn, 90001, False) and await billing.hold(conn, 90001, 99, 9, False), "obunada kuzatib bo'lmadi")
    ok(not await db.fetchone(conn, "SELECT 1 FROM charges WHERE tg_id=90001"), "obunada pul ushlandi")
    ok(await billing.can_watch(conn, 1, False), "admin uchun obuna so'raldi")

    # obunasiz yangi kuzatuv to'xtaydi, eski (legacy) kuzatuv eski narxda band qilinadi
    await conn.execute("DELETE FROM subs WHERE tg_id=20")
    await conn.execute("UPDATE tasks SET status='stopped' WHERE status='active'")
    await give(20, 20000)
    bal20 = await billing.balance(conn, 20)
    uz.reservation, uz.left, uz.slots, uz.set_slot = None, 3, [FAR], real_set_sub
    await days_task(None)
    m = await tick()
    ok("Подписка закончилась" in m and await status(20) == "unpaid" and await billing.balance(conn, 20) == bal20, m)
    tid = (await db.fetchone(conn, "SELECT id FROM tasks WHERE tg_id=20 ORDER BY id DESC"))["id"]
    out = await r.tap(f"t:resume:{tid}")
    ok("нужна подписка" in out and "70 000 сум / 30 дней" in out, out)
    await conn.execute("UPDATE tasks SET status='active', legacy=1 WHERE id=?", (tid,))
    m = await tick()
    ok("Забронировано" in m and await billing.balance(conn, 20) == bal20 - billing.PRICE, f"eski narxda band qilinmadi: {m}")
    # obuna bilan: band qilinadi, pul yechilmaydi
    await give(20, 70000)
    bal20 = await billing.balance(conn, 20)
    await days_task(None)
    m = await tick()
    ok(await status(20) == "unpaid", "obunasiz kuzatildi")
    out = await r.tap("sub")
    ok("Подписка включена" in out and await status(20) == "active", f"obuna yoqilganda kuzatuv davom etmadi: {out}")
    bal20 = await billing.balance(conn, 20)
    uz.reservation = None  # oldingi band qilishdan qolgan
    m = await tick()
    last = await db.fetchone(conn, "SELECT * FROM bookings ORDER BY id DESC")
    ok("Забронировано" in m and "Списано" not in m and await billing.balance(conn, 20) == bal20 and last["amount"] == 0, m)
    # obuna tugadi
    await conn.execute("UPDATE subs SET end=? WHERE tg_id=20", (time.time() - 1,))
    await days_task(None)
    m = await tick()
    ok("Подписка закончилась" in m and await status(20) == "unpaid", m)

    # eslatma: 3 kun va 1 kun oldin, har biri bir marta; adminga yo'q
    now = time.time()
    await conn.execute("DELETE FROM subs")
    await conn.executemany("INSERT INTO subs (tg_id, start, end, amount, ts) VALUES (?, ?, ?, 70000, ?)",
                           [(90001, now, now + 2.5 * 86400, now), (1, now, now + 2 * 86400, now), (90002, now, now + 10 * 86400, now)])
    await conn.commit()
    n = len(session.calls)
    await service.remind_subs(conn, bot)
    sent = [c for c in session.calls[n:] if isinstance(c, SendMessage)]
    ok(len(sent) == 1 and sent[0].chat_id == 90001 and "tugaydi" in sent[0].text and "Obunani uzaytirish" in sent[0].text, sent)
    ok(await billing.due_reminders(conn) == [], "eslatma takrorlandi")
    await conn.execute("UPDATE subs SET end=? WHERE tg_id=90001", (now + 0.5 * 86400,))
    ok([t for t, _ in await billing.due_reminders(conn)] == [90001] and await billing.due_reminders(conn) == [], "1 kunlik eslatma")

    # migratsiya: obuna yoqilgan kuni ochiq kuzatuvlar eski narxda qoladi, keyingilari yo'q
    keep_sub = db.SUB_PRICE
    db.SUB_PRICE = 70000
    await conn.execute("DELETE FROM settings WHERE key='subs_started'")
    await conn.execute("UPDATE tasks SET legacy=0")
    await days_task(None)
    await db._mark_legacy(conn)
    ok((await db.fetchone(conn, "SELECT legacy FROM tasks WHERE tg_id=20 ORDER BY id DESC"))["legacy"] == 1, "ochiq kuzatuv eski narxga o'tmadi")
    await days_task(None)
    await db._mark_legacy(conn)
    ok((await db.fetchone(conn, "SELECT legacy FROM tasks WHERE tg_id=20 ORDER BY id DESC"))["legacy"] == 0, "keyingi kuzatuv ham eski narxga o'tdi")
    ok((await db.fetchone(conn, "SELECT COUNT(*) n FROM tasks WHERE legacy=1 AND status='stopped' AND tg_id<>20"))["n"] == 0, "to'xtaganlar belgilandi")
    db.SUB_PRICE = keep_sub
    await conn.execute("UPDATE tasks SET status='stopped' WHERE tg_id=20")
    await conn.execute("DELETE FROM subs")
    await conn.commit()
    billing.SUB = 0
    billing.PRICE = 0

    # qolgan ekranlar va tilni almashtirish
    for d in ("shops", f"sh:{refs[58006]}", f"shdel:{refs[58006]}", "cancel"):
        ok(await a.tap(d), f"bo'sh javob: {d}")
    ok("Sozlamalar" in await a.say("⚙️ Sozlamalar"), "sozlamalar")
    await a.tap("set:lang")
    ok("русский" in await a.tap("lang:ru"), "til")
    ok("Как это" in await a.say("❓ Помощь"), "ru yordam")
    ok("Настройки" in await a.say("⚙️ Sozlamalar"), "eski tildagi tugma ishlamadi")
    ok("Сотрудники" in await a.tap(f"shdelyes:{refs[58006]}"), "olib tashlash eslatmasi")
    ok(await db.get_service(conn), "do'kon bilan xizmat akkaunti o'chdi")

    # Uzum'ning HTML javobi (Cloudflare) foydalanuvchiga xom holda ko'rsatilmaydi
    from types import SimpleNamespace as NS
    got = []

    async def answer(text, **kw):
        got.append(text)
    msg = NS(answer=answer)
    user = NS(id=1001)
    for err, want, bad in (
        (UzumApiError('HTTP 403 /seller/shop/1/invoice: <!DOCTYPE html><html lang="en-US"><head><title>Just a moment...</title>', 403),
         "javob bermayapti", "<"),
        (UzumApiError("HTTP 502 /x: <html><body>Bad Gateway</body></html>", 502), "javob bermayapti", "<html"),
        (UzumApiError('HTTP 400 /x: {"error":"Bad"}', 400), "xato qaytardi", None),
    ):
        got.clear()
        await app.on_error(NS(exception=err, update=NS(message=NS(answer=answer, from_user=user), callback_query=None)))
        text = got[0] if got else ""
        ok(want in text, f"xato matni: {text[:80]}")
        if bad:
            ok(bad not in text, f"xom HTML ketdi: {text[:80]}")
    await conn.close()


async def main():
    logging.disable(logging.CRITICAL)
    test_texts()
    await test_migration()
    try:
        await test_flow()
    finally:
        if app.conn:
            await app.conn.close()
    print(f"OK: {checks} tekshiruv")


asyncio.run(main())
