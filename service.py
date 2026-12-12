import asyncio
import html
import logging
import random
import re
import time
from datetime import date, datetime

from aiogram import Bot

import billing
import db
from config import ADMIN_IDS, CHECK_GAP, CHECK_INTERVAL, KEEP_UPDATES, NEWS_CHANNEL, TASHKENT
from i18n import tr
from keyboards import connect_kb, found_kb, sub_kb, topup_kb
from uzum import UzumApiError, UzumAuthError, UzumClient, UzumRateLimited

log = logging.getLogger(__name__)

BOOK_TRIES, BOOK_DELAY = 3, 0.3        # vaqtni boshqasi olib qo'ysa, shu zahoti yana necha marta urinadi
VERIFY_TRIES, VERIFY_DELAY = 3, 2      # Uzum ro'yxati band qilishdan keyin biroz kechikib yangilanishi mumkin


def fmt_ms(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, TASHKENT).strftime("%d.%m.%Y %H:%M")


def day_of(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, TASHKENT).date().isoformat()


def parse_reservation(res) -> int | None:
    """timeSlotReservation dan boshlanish vaqtini (ms) oladi: {"timeFrom": ms, "status": "RESERVED", ...}."""
    v = res.get("timeFrom") if isinstance(res, dict) else None
    return int(v) if isinstance(v, (int, float)) and v > 1e12 else None


def invoice_info(inv: dict) -> dict:
    stock = inv.get("stock") or {}
    status = inv.get("invoiceStatus")
    return {
        "id": inv.get("id"),
        "number": inv.get("invoiceNumber") or inv.get("id"),
        "status": status.get("value") if isinstance(status, dict) else inv.get("status"),
        "slot_ms": parse_reservation(inv.get("timeSlotReservation")),
        "stock_id": stock.get("id"),
        "pool_source": stock.get("poolSource") or "FULLFILMENT",
    }


_locks: dict[int, asyncio.Lock] = {}


async def get_token(conn, uz: UzumClient, account_id: int) -> str:
    """Joriy access token. Muddati tugayotgan bo'lsa yangilaydi."""
    acc = await db.get_account(conn, account_id)
    if not acc:
        raise UzumAuthError("Akkaunt ulanmagan")
    token = db.dec(acc["access_enc"])
    if acc["expires_at"] - time.time() > 60:
        return token
    return await force_refresh(conn, uz, account_id, token)


async def force_refresh(conn, uz: UzumClient, account_id: int, stale: str) -> str:
    # Bir vaqtda ikki marta yangilansa, ikkinchisi eskirgan refresh token bilan ketib, sessiyani uzishi mumkin
    async with _locks.setdefault(account_id, asyncio.Lock()):
        acc = await db.get_account(conn, account_id)
        if not acc:
            raise UzumAuthError("Akkaunt ulanmagan")
        current = db.dec(acc["access_enc"])
        if current != stale:
            return current
        refresh = db.dec(acc["refresh_enc"])
        if not refresh:
            raise UzumAuthError("Refresh token yo'q")
        access, new_refresh, expires_at = await uz.refresh(refresh)
        await db.save_tokens(conn, account_id, access, new_refresh or refresh, expires_at)
        return access


async def with_token(conn, uz, account_id: int, fn):
    """fn(token) ni chaqiradi; 401 bo'lsa bir marta tokenni yangilab qayta urinadi.

    UzumAuthError - akkauntning o'zi uzilgan (token yangilanmadi). Yangi token bilan ham 401 bo'lsa, bu bitta
    so'rovga tegishli: umumiy akkauntda boshqa do'konlarni to'xtatmaslik uchun UzumApiError(401) qaytadi.
    """
    token = await get_token(conn, uz, account_id)
    try:
        return await fn(token)
    except UzumAuthError:
        token = await force_refresh(conn, uz, account_id, token)
    try:
        return await fn(token)
    except UzumAuthError as e:
        raise UzumApiError(f"HTTP 401: {e}", 401) from e


def is_taken(e: UzumApiError) -> bool:
    """Uzum: "Time slot cannot be reserved" - odatda vaqtni boshqa sotuvchi oldinroq olgan."""
    return "time-slot-003" in str(e)


def short_error(e: UzumApiError) -> str:
    """Mijozga Uzum javobining xom JSON'i emas, faqat xato matni ko'rsatiladi."""
    m = re.search(r'"error":"([^"]{1,200})"', str(e))
    return m[1] if m else f"HTTP {e.status}"


def head(task) -> str:
    return tr(task["lang"], "w_head", shop=html.escape(task["shop_title"]),
              num=task["invoice_number"] or task["invoice_id"])


async def finish(conn, bot: Bot, task, status: str, key: str, **kw):
    await conn.execute("UPDATE tasks SET status=? WHERE id=?", (status, task["id"]))
    await conn.commit()
    await bot.send_message(task["tg_id"], head(task) + tr(task["lang"], key, **kw))


async def pause_unpaid(conn, bot: Bot, task, key: str, **kw):
    """Balans tugadi: kuzatuv to'xtab turadi, to'lov tushganda o'zi yoqiladi."""
    cur = await conn.execute("UPDATE tasks SET status='unpaid' WHERE id=? AND status='active'", (task["id"],))
    await conn.commit()
    if cur.rowcount:
        markup = sub_kb(task["lang"]) if key == "w_sub_ended" else topup_kb(task["lang"])
        await bot.send_message(task["tg_id"], head(task) + tr(task["lang"], key, price=billing.money(billing.PRICE), **kw),
                               reply_markup=markup)


async def process_task(conn, uz: UzumClient, bot: Bot, task, slots: list[int] | None = None,
                       shared: bool = False) -> set[int] | None:
    """Kuzatuvni bir marta tekshiradi. slots berilsa, Uzum'dan so'ramaydi: shu ombordagi boshqa kuzatuv ko'rgan vaqtlar.
    Band qilishga uringan vaqtlarini qaytaradi (olindi yoki boshqasi olib qo'ygan): ular boshqalarga taklif qilinmaydi."""
    lang, shop_id = task["lang"], task["shop_id"]

    async def call(fn):
        return await with_token(conn, uz, task["account_id"], fn)

    async def load_invoice(fresh: bool = False):
        """Nakladnoy holati. Vaqt ko'ringanda tezlik uchun INVOICE_TTL ichidagi keshdan olinadi (bitta so'rov, ~100 ms tejaladi);
        fresh=True yoki keshda topilmasa saytdan so'raladi."""
        key = (task["account_id"], shop_id)
        hit = _inv_cache.get(key)
        if not fresh and hit and time.time() - hit[0] < INVOICE_TTL:
            inv = next((i for i in hit[1] if i.get("id") == task["invoice_id"]), None)
            if inv is not None:
                return inv
        items = await call(lambda t: uz.list_invoices(t, shop_id))
        _inv_cache[key] = (time.time(), items)
        return next((i for i in items if i.get("id") == task["invoice_id"]), None)

    now_ms = int(time.time() * 1000)
    if task["booked_ms"] and task["booked_ms"] <= now_ms:
        return await finish(conn, bot, task, "booked", "w_time_came")
    if task["deadline_ms"] <= now_ms:
        return await finish(conn, bot, task, "booked", "w_expired")

    legacy = bool(task["legacy"]) or not billing.subscription()
    if not await billing.can_watch(conn, task["tg_id"], legacy):
        if not legacy:
            return await pause_unpaid(conn, bot, task, "w_sub_ended")
        return await pause_unpaid(conn, bot, task, "w_unpaid", bal=billing.money(await billing.balance(conn, task["tg_id"])))

    days = set(task["days"].split(",")) if task["days"] else None

    def wanted(ms: int) -> bool:
        return days is None or day_of(ms) in days

    # Boshqa kuzatuvdan kelgan vaqt darhol band qilishga uriniladi, o'z ro'yxati alohida so'ralmaydi (~90 ms tejaladi).
    # Mos kelmasa Uzum "cannot be reserved" deydi: bu ham bitta so'rov, o'z ro'yxatini so'rash bilan teng.
    # Muvaffaqiyatsiz urinish remainingAmountOfUpdates ni kamaytirmaydi (107: 24 urinishdan keyin ham 2)
    given = slots

    async def free_slots(before: int | None) -> list[int]:
        nonlocal given
        if given is not None:
            times, given = given, None
        else:
            times = [s["timeFrom"] for s in await call(lambda t: uz.get_slots(t, shop_id, task["invoice_id"], task["pool_source"]))]
        # Shu nakladnoyga yaqinda "cannot be reserved" bergan vaqt qayta sinalmaydi (FAILED_TTL davomida)
        found = sorted({t for t in times if t <= task["deadline_ms"] and wanted(t) and not failed_recently(task["id"], t)})
        return [s for s in found if s < before] if before and wanted(before) else found

    if slots is None and task["stock_id"]:
        # Bir ombordagi nakladnoylarga ko'pincha o'xshash vaqtlar chiqadi: bitta so'rovda ko'rilgan vaqt shu kunni kutayotganlarning
        # birinchi qo'yganiga taklif qilinadi (u o'z ro'yxatida tekshiradi), shu kuzatuvning o'zi ham navbatda turadi
        times = [s["timeFrom"] for s in await call(lambda t: uz.get_slots(t, shop_id, task["invoice_id"], task["pool_source"]))]
        return await share(conn, uz, bot, task, times)

    good = await free_slots(task["booked_ms"])
    if not good:
        return
    best = min(good)
    found_at = time.monotonic()  # vaqt ko'ringan paytdan band qilish javobigacha qancha ketganini logga yozamiz

    def took() -> str:
        return f"{(time.monotonic() - found_at) * 1000:.0f}ms"

    if task["mode"] == "notify":
        if best != task["last_slot_ms"]:
            await bot.send_message(task["tg_id"], head(task) + tr(lang, "w_found", d=fmt_ms(best)),
                                   reply_markup=found_kb(lang, task["id"]))
            await conn.execute("UPDATE tasks SET last_slot_ms=? WHERE id=?", (best, task["id"]))
        return None

    # Band qilishdan oldin nakladnoyning joriy holatini saytdan olamiz:
    # sotuvchi vaqtni qo'lda o'zgartirgan bo'lishi mumkin
    raw = await load_invoice()
    log.info("slot seen task=%s slot=%s, invoice ready in %s", task["id"], fmt_ms(best), took())
    if raw is None:
        return await finish(conn, bot, task, "error", "w_gone")
    info = invoice_info(raw)
    if info["status"] != "CREATED":
        return await finish(conn, bot, task, "stopped", "w_status", s=html.escape(str(info["status"])))
    current = info["slot_ms"]
    if raw.get("timeSlotReservation") and current is None:
        log.warning("unknown reservation shape: %s", raw["timeSlotReservation"])
        return await finish(conn, bot, task, "error", "w_unreadable")
    if current and not wanted(current) and current != task["booked_ms"]:
        # Sotuvchi vaqtni saytda o'zi boshqa kunga qo'ygan: qaytarib yubormaymiz
        return await finish(conn, bot, task, "stopped", "w_manual", d=fmt_ms(current))
    if current and best >= current and wanted(current):
        await conn.execute("UPDATE tasks SET booked_ms=? WHERE id=?", (current, task["id"]))
        return

    left = raw.get("remainingAmountOfUpdates")
    if current and isinstance(left, int) and left <= KEEP_UPDATES:
        return await finish(conn, bot, task, "booked", "w_limit", d=fmt_ms(best), left=left)

    async def still_wanted() -> bool:
        fresh = await db.fetchone(conn, db.TASK_SQL + "WHERE t.id=?", (task["id"],))
        return bool(fresh and fresh["status"] == "active" and fresh["mode"] == "book" and fresh["verified"])

    # Foydalanuvchi shu orada to'xtatgan bo'lsa, band qilmaymiz
    if not await still_wanted():
        return

    tg_id = task["tg_id"]
    if not await billing.hold(conn, tg_id, task["id"], task["invoice_id"], legacy):
        if not legacy:
            return await pause_unpaid(conn, bot, task, "w_sub_ended")
        return await pause_unpaid(conn, bot, task, "w_no_balance", d=fmt_ms(best))
    failed, tried = None, set()
    try:
        for attempt in range(BOOK_TRIES):
            if attempt:
                # Vaqtni boshqasi oldi: ro'yxatni yangilab, avval sinalmagan vaqtni olamiz.
                # Ro'yxatda boshqa vaqt bo'lmasa, kutmasdan chiqamiz: vaqt navbatdagi kuzatuvga tezroq o'tadi
                if not [s for s in good if s not in tried]:
                    break
                await asyncio.sleep(BOOK_DELAY)
                good = [s for s in await free_slots(current) if s not in tried]
                if not good or not await still_wanted():
                    break
                best = min(good)
            tried.add(best)
            try:
                await call(lambda t: uz.set_slot(
                    t, shop_id, task["invoice_id"], task["stock_id"] or info["stock_id"], task["pool_source"], best))
            except UzumApiError as e:
                log.warning("set_slot failed task=%s slot=%s after %s: %s", task["id"], fmt_ms(best), took(), e)
                if is_taken(e):
                    _failed[(task["id"], best)] = time.time() + FAILED_TTL
                failed = failed or (best, e)
                if not is_taken(e):
                    failed = (best, e)
                    break
            else:
                log.info("set_slot ok task=%s slot=%s after %s", task["id"], fmt_ms(best), took())
                failed = None
                break
    except BaseException:
        await billing.settle(conn, task["id"], False)
        raise
    if failed:
        await billing.settle(conn, task["id"], False)
        slot, e = failed
        # Vaqtni boshqasi olgani mijozga yozilmaydi (faqat logda), qidiruv davom etadi. Boshqa xato haqida bir marta yozamiz
        # Boshqa nakladnoy ko'rgan vaqt bunga mos kelmagan bo'lishi mumkin: bunday xato mijozga yozilmaydi
        if not is_taken(e) and not shared and task["fail_slot_ms"] != slot and await still_wanted():
            await conn.execute("UPDATE tasks SET fail_slot_ms=? WHERE id=?", (slot, task["id"]))
            await conn.commit()
            await bot.send_message(tg_id, head(task) + tr(lang, "w_book_failed", d=fmt_ms(slot),
                                                          err=html.escape(short_error(e))))
        # "Cannot be reserved" ko'pincha vaqt band bo'lganini emas, shu nakladnoyga to'g'ri kelmasligini bildiradi
        # (2026-12-09/10 loglari: 107 va 137 ololmagan vaqt keyin 2 daqiqadan 1 soatgacha boshqalarga ko'rinib turgan).
        # Shuning uchun vaqt navbatdagilarga taklif qilinaveradi
        return set()
    # Bir marta band qilinadi: oldinroq kun chiqsa ham, almashtirilmaydi
    await conn.execute("UPDATE tasks SET status='booked', booked_ms=?, last_slot_ms=?, fail_slot_ms=NULL WHERE id=?",
                       (best, best, task["id"]))
    booking = (await conn.execute(
        "INSERT INTO bookings (task_id, tg_id, shop_id, shop_title, invoice_number, slot_ms, old_ms, verified, ts) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)",
        (task["id"], tg_id, shop_id, task["shop_title"], str(task["invoice_number"] or task["invoice_id"]), best, current,
         time.time()))).lastrowid
    await conn.commit()

    verified = False
    for attempt in range(VERIFY_TRIES):
        if attempt:
            await asyncio.sleep(VERIFY_DELAY)
        try:
            after = await load_invoice(fresh=True)
            verified = after is not None and invoice_info(after)["slot_ms"] == best
        except Exception:
            log.exception("verify task=%s", task["id"])
        if verified:
            break
    charged = await billing.settle(conn, task["id"], verified) and verified
    await conn.execute("UPDATE bookings SET verified=?, amount=? WHERE id=?",
                       (int(verified), billing.PRICE if charged else 0, booking))
    await conn.commit()
    if not verified:
        await bot.send_message(tg_id, head(task) + tr(lang, "w_unverified", d=fmt_ms(best)))
        return tried
    text = tr(lang, "w_rebooked", old=fmt_ms(current), d=fmt_ms(best)) if current else tr(lang, "w_booked", d=fmt_ms(best))
    if charged:
        text += tr(lang, "w_charged", price=billing.money(billing.PRICE), bal=billing.money(await billing.balance(conn, tg_id)))
    await bot.send_message(tg_id, head(task) + text + tr(lang, "w_done"))
    await post_news(conn, bot, task, best, current)
    return tried


def mask_username(u: str) -> str:
    """Username to'liq ko'rinmasin: boshining yarmi qoladi, qolgani ***."""
    return u[:(len(u) + 1) // 2] + "***"


async def post_news(conn, bot: Bot, task, slot: int, old: int | None):
    """Tasdiqlangan band qilishni kanalga e'lon qiladi: mijoz ismi va yarim yashirilgan username, ID chiqmaydi.
    Kanal ishlamasa ham band qilish buzilmasin: xato faqat logga yoziladi."""
    if not NEWS_CHANNEL:
        return
    d = f"{fmt_ms(old)} → {fmt_ms(slot)}" if old else fmt_ms(slot)
    try:
        u = await db.fetchone(conn, "SELECT name, username FROM users WHERE tg_id=?", (task["tg_id"],))
        who = " — ".join(x for x in ((u["name"] or "").strip() if u else "",
                                     f"@{mask_username(u['username'])}" if u and u["username"] else "") if x)
        user = f"👤 {html.escape(who)}\n" if who else ""
        await bot.send_message(NEWS_CHANNEL, tr("uz", "news_post", user=user, shop=html.escape(task["shop_title"] or "-"),
                                                num=html.escape(str(task["invoice_number"] or task["invoice_id"])), d=d))
    except Exception as e:
        log.warning("news post task=%s: %s", task["id"], e)


async def account_lost(conn, bot: Bot, task):
    """Bir akkauntning hamma kuzatuvlarini to'xtatib turadi va bitta xabar yuboradi."""
    await conn.execute("UPDATE tasks SET status='auth' WHERE status='active' AND shop_ref IN "
                       "(SELECT id FROM shops WHERE account_id=?)", (task["account_id"],))
    await conn.commit()
    acc = await db.get_account(conn, task["account_id"])
    await bot.send_message(task["tg_id"],
                           tr(task["lang"], "w_auth", label=html.escape(acc["label"] if acc else "Uzum")),
                           reply_markup=connect_kb(task["lang"]))


async def shop_lost(conn, bot: Bot, shop):
    """Xizmat akkaunti do'konni ko'rmay qoldi: sotuvchi xodimni o'chirgan."""
    await db.unverify_shop(conn, shop["id"])
    lang = await db.get_lang(conn, shop["tg_id"])
    try:
        await bot.send_message(shop["tg_id"], tr(lang, "w_shop_lost", shop=html.escape(shop["title"])),
                               reply_markup=connect_kb(lang))
    except Exception:
        log.exception("shop_lost notify")


async def sweep_service(conn, uz: UzumClient, bot: Bot):
    """Xodim huquqi olib tashlangan do'konlarni uzadi."""
    acc = await db.get_service(conn)
    if not acc:
        return
    shops = await db.fetchall(conn, "SELECT * FROM shops WHERE account_id=? AND verified=1", (acc["id"],))
    if not shops:
        return
    visible = {i for i, _ in await with_token(conn, uz, acc["id"], uz.list_shops)}
    if not visible and len(shops) > 1:
        # Hammasi birdan yo'qolishi Uzum tomonidagi nosozlikka o'xshaydi
        log.warning("service shop list is empty, sweep skipped")
        return
    for s in shops:
        if s["shop_id"] not in visible:
            await shop_lost(conn, bot, s)


async def service_lost(conn, bot: Bot):
    """Umumiy akkaunt uzildi: mijozlar hech narsa qila olmaydi, shuning uchun adminga yoziladi."""
    for admin in ADMIN_IDS:
        try:
            await bot.send_message(admin, tr(await db.get_lang(conn, admin), "w_service_lost"))
        except Exception:
            log.exception("service_lost notify")


_backoff: dict[int, float] = {}  # account_id -> shu vaqtgacha so'rov yuborilmaydi


def wants(task, ms: int) -> bool:
    """Kuzatuv shu vaqtni oladimi: kuni mos, muddatdan oldin, band qilingan bo'lsa undan erta."""
    days = task["days"].split(",") if task["days"] else None
    ok = ms <= task["deadline_ms"] and (days is None or day_of(ms) in days)
    booked = task["booked_ms"]
    return ok and not (booked and (days is None or day_of(booked) in days) and ms >= booked)


async def share(conn, uz: UzumClient, bot: Bot, task, times: list[int]):
    """Bitta tekshiruvda ko'rilgan vaqtlarni shu ombor va akkauntdagi kuzatuvlarga taqsimlaydi.
    Navbat: vaqtni ko'rgan kuzatuvning o'zi birinchi, keyin kuzatuvni birinchi qo'ygan (kichik id). Navbatdagilar o'z ro'yxatini so'ramay, darhol band qilishga
    urinadi. "Cannot be reserved" olgan kuzatuv FAILED_TTL davomida shu vaqt uchun o'tkazib yuboriladi.
    Bitta tekshiruvda ko'pi bilan SHARE_MAX ta boshqa kuzatuv so'raladi, so'rovlar birdaniga ko'paymasin.
    Vaqt olinsa yoki boshqasi olib qo'ygani ma'lum bo'lsa, navbatdagilarga berilmaydi."""
    left = set(times)
    if not left:
        return await process_task(conn, uz, bot, task, [])
    rows = await db.fetchall(conn, db.TASK_SQL + "WHERE t.status='active' AND s.verified=1 AND t.stock_id=? AND t.pool_source=? "
                                                  "AND s.account_id=? AND (t.mode='book' OR t.id=?) ORDER BY t.id",
                             (task["stock_id"], task["pool_source"], task["account_id"], task["id"]))

    def eligible(r) -> bool:
        return any(wants(r, t) and not failed_recently(r["id"], t) for t in left)

    # Vaqtni ko'rgan kuzatuv birinchi urinadi (u vaqtni aniq ko'rgan, ~100 ms da band qiladi), qolganlar qo'yilish tartibida
    queue = sorted((r for r in rows if eligible(r)), key=lambda r: r["id"] != task["id"])
    asked = 0
    if queue and queue[0]["id"] != task["id"]:
        log.info("slots on stock=%s seen by task=%s, queue %s", task["stock_id"], task["id"], [r["id"] for r in queue])
    if task["id"] not in {r["id"] for r in queue}:
        await process_task(conn, uz, bot, task, [])  # o'ziga mos vaqt yo'q: faqat muddat va holatini tekshiradi
    for r in queue:
        if not eligible(r):
            continue
        if r["id"] == task["id"]:
            used = await process_task(conn, uz, bot, task, sorted(left))
        else:
            if asked >= SHARE_MAX:
                continue  # navbatdagilar keyingi tekshiruvda (bir necha soniyadan keyin) so'raladi
            asked += 1
            try:
                used = await process_task(conn, uz, bot, r, sorted(left), shared=True)
            except UzumApiError as e:
                # Boshqa kuzatuvning xatosi shu tekshiruvni to'xtatmasin
                log.warning("task=%s (shared from %s): %s", r["id"], task["id"], e)
                if is_challenge(e):
                    raise
                continue
        left -= used or set()
        if not left:
            break


SHARE_MAX = 5       # bitta tekshiruvda band qilishga urinadigan boshqa kuzatuvlar soni
INVOICE_TTL = 600   # nakladnoylar ro'yxati keshi, soniya: vaqt ko'ringanda shundan olinadi, worker oldindan yangilab turadi
_inv_cache: dict[tuple[int, int], tuple[float, list]] = {}  # (account_id, shop_id) -> (olingan payt, nakladnoylar)
_warm_next: dict[tuple[int, int], float] = {}  # xato bo'lsa, keshni qayta yangilashdan oldin kutiladi
FAILED_TTL = 600    # "cannot be reserved" bergan vaqt shu nakladnoy uchun qancha qayta sinalmaydi, soniya
_failed: dict[tuple[int, int], float] = {}  # (task_id, slot_ms) -> shu paytgacha bu kuzatuv shu vaqtni band qilishga urinmaydi


def failed_recently(task_id: int, ms: int) -> bool:
    until = _failed.get((task_id, ms))
    if until is None:
        return False
    if until < time.time():
        del _failed[(task_id, ms)]
        return False
    return True


def is_challenge(e: UzumApiError) -> bool:
    """Cloudflare "Just a moment..." sahifasi: Uzum bizni vaqtincha to'sgan, so'rov ko'paytirish uni cho'zadi."""
    text = str(e)
    return e.status == 403 and ("<!DOCTYPE" in text or "Just a moment" in text)


CHALLENGE_PAUSE = 600


def reset_backoff(account_id: int):
    _backoff.pop(account_id, None)


# Hamma mijoz bitta xizmat akkaunti orqali so'raydi: Uzum uni cheklasa, hammada to'xtaydi.
# Shuning uchun akkauntdan CHECK_GAP soniyada ko'pi bilan bitta tekshiruv, 429 dan keyin bir soat sekin rejim
SLOW_INTERVAL, SLOW_FOR = 45, 3600
_slow: dict[int, float] = {}

# 429 dan keyin bot o'zi qayta tezlashmaydi: admin /fast yozguncha shu tezlikdan oshmaydi.
# Holat bazada saqlanadi, qayta ishga tushganda ham yo'qolmaydi
# 1.4 s = akkauntdan soniyasiga ~0.7 so'rov: shu tezlikda bir kun 429 siz ishlagan, 1.4 so'rov/s da 10 daqiqada 429 chiqqan
SAFE_INTERVAL, SAFE_GAP = 3, 1.4


async def is_safe(conn) -> bool:
    return bool(await db.fetchone(conn, "SELECT 1 FROM settings WHERE key='rate_safe'"))


async def set_safe(conn, on: bool):
    if on:
        await conn.execute("INSERT INTO settings VALUES ('rate_safe', ?) ON CONFLICT(key) DO NOTHING", (str(int(time.time())),))
    else:
        await conn.execute("DELETE FROM settings WHERE key='rate_safe'")
    await conn.commit()


async def rate_limited(conn, bot: Bot, account_id: int):
    """Birinchi 429: xavfsiz rejimga o'tadi va adminlarga bir marta yozadi."""
    if await is_safe(conn):
        return
    await set_safe(conn, True)
    log.warning("safe mode on after 429 account=%s", account_id)
    for admin in ADMIN_IDS:
        try:
            await bot.send_message(admin, tr(await db.get_lang(conn, admin), "w_rate_safe", gap=f"{SAFE_GAP:g}"))
        except Exception:
            log.exception("rate_safe notify")


def weight(task, today: date | None = None) -> float:
    """Kuni yaqin kuzatuv tez-tez tekshiriladi: yaqin kunlardagi vaqtni boshqalar tezroq olib qo'yadi."""
    today = today or datetime.now(TASHKENT).date()
    if task["days"]:
        days = [date.fromisoformat(d) for d in task["days"].split(",")]
    else:
        days = [datetime.fromtimestamp(task["deadline_ms"] / 1000, TASHKENT).date()]
    left = min([(d - today).days for d in days if d >= today], default=None)
    w = 1.0 if left is None or left > 6 else 2.0 if left > 2 else 3.0
    return w / 2 if task["mode"] == "notify" else w


async def check_delay(conn, account_id: int, task_id: int | None = None) -> float:
    """Akkaunt budjeti (CHECK_GAP soniyada bitta so'rov) kuzatuvlar orasida og'irligiga qarab bo'linadi:
    jami tezlik oshmaydi, kuni yaqinlari tezroq tekshiriladi. Hech biri CHECK_INTERVAL dan tez emas."""
    rows = await db.fetchall(conn, "SELECT t.id, t.days, t.deadline_ms, t.mode FROM tasks t JOIN shops s ON s.id=t.shop_ref "
                                   "WHERE t.status='active' AND s.verified=1 AND s.account_id=?", (account_id,))
    w = {r["id"]: weight(r) for r in rows}
    total = sum(w.values()) or 1.0
    gap, floor = CHECK_GAP, CHECK_INTERVAL
    if await is_safe(conn):
        gap, floor = max(gap, SAFE_GAP), max(floor, SAFE_INTERVAL)
    every = max(floor, gap * total / w.get(task_id, 1.0))
    if _slow.get(account_id, 0) > time.time():
        every = max(every, SLOW_INTERVAL)
    return every * random.uniform(0.8, 1.2)


async def check_one(conn, uz: UzumClient, bot: Bot, task):
    delay = await check_delay(conn, task["account_id"], task["id"])
    wait = _backoff.get(task["account_id"], 0) - time.time()
    if wait > 0:
        delay = wait + random.uniform(0, 30)
    else:
        try:
            try:
                await process_task(conn, uz, bot, task)
            except UzumAuthError:
                acc = await db.get_account(conn, task["account_id"])
                if acc and acc["tg_id"] == db.SERVICE_TG_ID:
                    _backoff[acc["id"]] = time.time() + 600
                    await service_lost(conn, bot)
                else:
                    await account_lost(conn, bot, task)
            except UzumApiError as e:
                if is_challenge(e):
                    # Hamma so'rov to'xtaydi; do'konlarni qayta tekshirish (sweep) ham qilinmaydi
                    _backoff[task["account_id"]] = time.time() + CHALLENGE_PAUSE
                    log.warning("cloudflare challenge account=%s, pause %s s", task["account_id"], CHALLENGE_PAUSE)
                else:
                    log.warning("task=%s: %s", task["id"], e)
                    delay = 120
                    if e.status in (401, 403, 404):
                        await sweep_service(conn, uz, bot)
        except UzumRateLimited:
            # Cheklov akkauntga tegishli, bitta kuzatuvga emas
            _backoff[task["account_id"]] = time.time() + 300
            _slow[task["account_id"]] = time.time() + SLOW_FOR
            delay = 300
            log.warning("429 account=%s", task["account_id"])
            await rate_limited(conn, bot, task["account_id"])
        except Exception:
            # Tarmoq xatosi, foydalanuvchi botni bloklagani va h.k. - boshqa kuzatuvlarga ta'sir qilmasin
            log.exception("task=%s", task["id"])
            delay = 120
    await conn.execute("UPDATE tasks SET next_check=? WHERE id=?", (time.time() + delay, task["id"]))
    await conn.commit()


async def remind_subs(conn, bot: Bot):
    """Obuna tugashidan 3 kun va 1 kun oldin eslatadi."""
    for tg_id, end in await billing.due_reminders(conn):
        lang = await db.get_lang(conn, tg_id)
        try:
            await bot.send_message(tg_id, tr(lang, "sub_remind", d=billing.fmt_day(end),
                                             bal=billing.money(await billing.balance(conn, tg_id))),
                                   reply_markup=sub_kb(lang, True))
        except Exception:
            log.exception("sub remind tg=%s", tg_id)


PACING = True
_last_check: dict[int, float] = {}  # account_id -> oxirgi tekshiruv boshlangan payt


async def pace(conn, account_id: int):
    """Akkauntdan CHECK_GAP soniyada ko'pi bilan bitta tekshiruv. Ko'p kuzatuvning navbati bir vaqtga to'g'ri kelsa ham
    (qayta ishga tushish, tanaffusdan keyin), so'rovlar birdaniga ketmaydi: 429 shundan chiqqan edi."""
    if not PACING or _backoff.get(account_id, 0) > time.time():
        return
    gap = max(CHECK_GAP, SAFE_GAP) if await is_safe(conn) else CHECK_GAP
    wait = _last_check.get(account_id, 0) + gap - time.time()
    if wait > 0:
        await asyncio.sleep(wait)
    _last_check[account_id] = time.time()


async def warm_invoices(conn, uz: UzumClient):
    """Band qilish kuzatuvlari bor do'konlarning nakladnoylar keshini oldindan yangilaydi: vaqt ko'ringanda nakladnoy
    so'ralmaydi. Bir chaqiruvda bitta do'kon, akkaunt budjeti (pace) ichida. 12 do'konda ~0.02 so'rov/s."""
    rows = await db.fetchall(conn, "SELECT DISTINCT s.account_id, s.shop_id FROM tasks t JOIN shops s ON s.id=t.shop_ref "
                                   "WHERE t.status='active' AND t.mode='book' AND s.verified=1")
    now = time.time()

    def age(r) -> float:
        return now - _inv_cache.get((r["account_id"], r["shop_id"]), (0.0, []))[0]

    stale = [r for r in rows if age(r) > INVOICE_TTL * 0.8 and _backoff.get(r["account_id"], 0) <= now
             and _warm_next.get((r["account_id"], r["shop_id"]), 0) <= now]
    if not stale:
        return
    r = max(stale, key=age)
    acc, shop = r["account_id"], r["shop_id"]
    await pace(conn, acc)
    try:
        items = await with_token(conn, uz, acc, lambda t: uz.list_invoices(t, shop))
        _inv_cache[(acc, shop)] = (time.time(), items)
    except UzumRateLimited:
        _backoff[acc] = time.time() + 300
        _slow[acc] = time.time() + SLOW_FOR
        log.warning("429 account=%s (invoice cache)", acc)
    except (UzumApiError, UzumAuthError) as e:
        if isinstance(e, UzumApiError) and is_challenge(e):
            _backoff[acc] = time.time() + CHALLENGE_PAUSE
            log.warning("cloudflare challenge account=%s (invoice cache), pause %s s", acc, CHALLENGE_PAUSE)
        else:
            log.warning("invoice cache shop=%s: %s", shop, str(e)[:200])
        _warm_next[(acc, shop)] = time.time() + 120


async def worker(conn, uz: UzumClient, bot: Bot):
    next_sweep = next_remind = 0.0
    while True:
        try:
            if billing.subscription() and time.time() >= next_remind:
                next_remind = time.time() + 600
                await remind_subs(conn, bot)
            if time.time() >= next_sweep and not any(t > time.time() for t in _backoff.values()):
                next_sweep = time.time() + 300
                try:
                    await asyncio.wait_for(sweep_service(conn, uz, bot), 120)
                except (UzumAuthError, UzumApiError, UzumRateLimited, TimeoutError) as e:
                    log.warning("sweep: %s", str(e)[:200])
            due = await db.fetchall(conn, db.TASK_SQL + "WHERE t.status='active' AND s.verified=1 AND t.next_check<=? "
                                                        "ORDER BY t.next_check", (time.time(),))
            for row in due:
                await pace(conn, row["account_id"])
                # Holat shu aylanish davomida o'zgargan bo'lishi mumkin (to'xtatish, akkaunt uzilishi)
                task = await db.fetchone(conn, db.TASK_SQL + "WHERE t.id=? AND t.status='active' AND s.verified=1", (row["id"],))
                if task:
                    try:
                        await asyncio.wait_for(check_one(conn, uz, bot, task), 180)
                    except TimeoutError:
                        # Bitta osilib qolgan kuzatuv hammasini to'xtatmasin
                        log.error("task=%s timed out", task["id"])
                        await conn.execute("UPDATE tasks SET next_check=? WHERE id=?", (time.time() + 120, task["id"]))
                        await conn.commit()
            await asyncio.wait_for(warm_invoices(conn, uz), 60)
        except Exception:
            log.exception("worker loop")
        await asyncio.sleep(1)
