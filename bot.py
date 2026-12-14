import asyncio
import html
import json
import logging
import re
import time
from datetime import date, datetime, time as dtime, timedelta
from logging.handlers import RotatingFileHandler

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError, TelegramRetryAfter
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import BotCommand, CallbackQuery, ErrorEvent, InlineKeyboardButton, InlineKeyboardMarkup, Message

import admin
import billing
import broadcast
import db
import payments
import service
import web
from config import ADMIN_IDS, ADMIN_URL, ALLOWED_USERS, BOT_TOKEN, KEEP_UPDATES, TASHKENT
from i18n import DEFAULT_LANG, LANGS, tr, variants
from keyboards import CAL_WEEKS, calendar_kb, cancel_kb, connect_kb, kb, lang_kb, menu, order_kb, sub_kb, task_kb, topup_kb
from service import fmt_ms, invoice_info, reset_backoff, with_token, worker
from uzum import UzumApiError, UzumAuthError, UzumClient, UzumRateLimited

router = Router()
# Maxfiy ma'lumotlar so'raladi, shuning uchun bot guruhlarda ishlamaydi
router.message.filter(F.chat.type == "private")
conn = None
uz: UzumClient = None


class Connect(StatesGroup):
    shop = State()
    proof = State()


class Topup(StatesGroup):
    amount = State()


class Service(StatesGroup):
    phone = State()
    login = State()
    password = State()


class Panel(StatesGroup):
    find = State()
    bonus = State()
    expense = State()
    broadcast = State()


# ---------- umumiy ----------

@router.message.outer_middleware()
@router.callback_query.outer_middleware()
async def context(handler, event, data):
    """Ruxsatni tekshiradi va handlerlarga foydalanuvchi tilini (lang) beradi."""
    lang = await db.get_lang(conn, event.from_user.id)
    if not lang:
        lang = "ru" if event.from_user.language_code == "ru" else DEFAULT_LANG
    if ALLOWED_USERS and event.from_user.id not in ALLOWED_USERS:
        if isinstance(event, CallbackQuery):
            return await event.answer(tr(lang, "closed"), show_alert=True)
        return await event.answer(tr(lang, "closed"))
    data["lang"] = lang
    await db.save_profile(conn, event.from_user.id, event.from_user.full_name, event.from_user.username)
    return await handler(event, data)


@router.error()
async def on_error(event: ErrorEvent):
    e = event.exception
    if isinstance(e, TelegramBadRequest) and "message is not modified" in str(e):
        return
    logging.error("handler error", exc_info=e)
    src = event.update.message or event.update.callback_query
    msg = src.message if isinstance(src, CallbackQuery) else src
    if not msg:
        return
    lang = await db.get_lang(conn, src.from_user.id)
    if isinstance(e, UzumAuthError):
        await msg.answer(tr(lang, "err_auth"), reply_markup=connect_kb(lang))
    elif isinstance(e, UzumRateLimited):
        await msg.answer(tr(lang, "err_rate"))
    elif isinstance(e, UzumApiError) and (service.is_challenge(e) or "<html" in str(e).lower()):
        # Cloudflare yoki Uzum'ning HTML xato sahifasi: foydalanuvchiga xom HTML ko'rsatmaymiz
        await msg.answer(tr(lang, "err_unavailable"))
    elif isinstance(e, UzumApiError):
        await msg.answer(tr(lang, "err_uzum", err=html.escape(str(e)[:500])))
    else:
        await msg.answer(tr(lang, "err_other"))


def esc(s) -> str:
    return html.escape(str(s))


def menu_button(key: str):
    return F.text.in_(variants(key))


# ---------- start, til, yordam ----------
# Menyu handlerlari holat (FSM) handlerlaridan oldin turadi: aks holda menyu tugmasi
# login yoki parol sifatida qabul qilinib qolardi.

async def show_home(m: Message, tg_id: int, lang: str):
    await m.answer(tr(lang, "welcome"), reply_markup=menu(lang))
    shops = await db.list_shops(conn, tg_id)
    if shops:
        await m.answer(tr(lang, "start_ready", n=len(shops)))
    else:
        await m.answer(tr(lang, "start_connect"), reply_markup=connect_kb(lang))


@router.message(Command("start"))
async def start(m: Message, state: FSMContext, lang: str):
    await state.clear()
    if not await db.get_lang(conn, m.from_user.id):
        return await m.answer("\n".join(tr(code, "choose_lang") for code in LANGS), reply_markup=lang_kb())
    await show_home(m, m.from_user.id, lang)


@router.callback_query(F.data.startswith("lang:"))
async def pick_lang(c: CallbackQuery):
    await c.answer()
    lang = c.data.split(":")[1]
    if lang not in LANGS:
        return
    first = not await db.get_lang(conn, c.from_user.id)
    await db.set_lang(conn, c.from_user.id, lang)
    await c.message.edit_text(tr(lang, "lang_saved"))
    if first:
        await show_home(c.message, c.from_user.id, lang)
    else:
        # Pastki menyu ham yangi tilda chiqsin
        await c.message.answer(tr(lang, "use_menu"), reply_markup=menu(lang))


@router.message(Command("help"))
@router.message(menu_button("menu_help"))
async def help_(m: Message, state: FSMContext, lang: str):
    await state.clear()
    await m.answer(tr(lang, "help", keep=KEEP_UPDATES), reply_markup=menu(lang))


@router.message(Command("cancel"))
async def cancel_cmd(m: Message, state: FSMContext, lang: str):
    await state.clear()
    await m.answer(tr(lang, "cancelled"), reply_markup=menu(lang))


@router.callback_query(F.data == "cancel")
async def cancel(c: CallbackQuery, state: FSMContext, lang: str):
    await state.clear()
    await c.answer()
    await c.message.edit_text(tr(lang, "cancelled"))


# ---------- sozlamalar va akkauntlar ----------

@router.message(menu_button("menu_settings"))
async def settings(m: Message, state: FSMContext, lang: str):
    await state.clear()
    accounts = await db.list_accounts(conn, m.from_user.id)
    rows = [[(tr(lang, "set_lang"), "set:lang")]]
    if accounts:  # eski usulda (parol bilan) ulangan akkauntlar
        rows.append([(tr(lang, "set_acc"), "set:acc")])
    await m.answer(tr(lang, "settings", lang=LANGS[lang], n=len(await db.list_shops(conn, m.from_user.id))),
                   reply_markup=kb(*rows))


@router.callback_query(F.data == "set:lang")
async def settings_lang(c: CallbackQuery, lang: str):
    await c.answer()
    await c.message.edit_text(tr(lang, "choose_lang"), reply_markup=lang_kb())


@router.callback_query(F.data == "set:acc")
async def accounts_list(c: CallbackQuery, lang: str):
    await c.answer()
    rows = [[(f"👤 {a['label']}", f"acc:{a['id']}")] for a in await db.list_accounts(conn, c.from_user.id)]
    await c.message.edit_text(tr(lang, "acc_title"), reply_markup=kb(*rows))


async def owned_account(c: CallbackQuery):
    return await db.get_account(conn, int(c.data.split(":")[1]), c.from_user.id)


@router.callback_query(F.data.startswith("acc:"))
async def account_card(c: CallbackQuery, lang: str):
    await c.answer()
    acc = await owned_account(c)
    if not acc:
        return
    shops = [s for s in await db.list_shops(conn, c.from_user.id) if s["account_id"] == acc["id"]]
    await c.message.edit_text(
        tr(lang, "acc_card", label=esc(acc["label"]), list=shop_lines(shops)),
        reply_markup=kb([(tr(lang, "acc_logout"), f"acclogout:{acc['id']}")],
                        [(tr(lang, "back"), "set:acc")]))


@router.callback_query(F.data.startswith("acclogout:"))
async def logout_confirm(c: CallbackQuery, lang: str):
    await c.answer()
    acc = await owned_account(c)
    if acc:
        await c.message.edit_text(
            tr(lang, "acc_logout_q", label=esc(acc["label"])),
            reply_markup=kb([(tr(lang, "acc_logout_yes"), f"acclogoutyes:{acc['id']}"), (tr(lang, "no"), f"acc:{acc['id']}")]))


@router.callback_query(F.data.startswith("acclogoutyes:"))
async def logout(c: CallbackQuery, lang: str):
    await c.answer()
    await db.remove_account(conn, c.from_user.id, int(c.data.split(":")[1]))
    await c.message.edit_text(tr(lang, "acc_logged_out"))


# ---------- do'konlar ----------

def shop_lines(shops) -> str:
    return "\n".join(f"• {esc(s['title'])} (<code>{s['shop_id']}</code>)" for s in shops) or "-"


async def shops_view(tg_id: int, lang: str):
    shops = await db.list_shops(conn, tg_id)
    if not shops:
        return tr(lang, "shops_empty"), kb([(tr(lang, "shop_add"), "login")])
    rows = []
    for s in shops:
        n = await db.count_active(conn, s["id"])
        rows.append([(f"🏪 {s['title']}" + (f" · 🟢 {n}" if n else ""), f"sh:{s['id']}")])
    return tr(lang, "shops_title"), kb(*rows, [(tr(lang, "shop_add"), "login")])


@router.message(menu_button("menu_shops"))
async def shops(m: Message, state: FSMContext, lang: str):
    await state.clear()
    text, markup = await shops_view(m.from_user.id, lang)
    await m.answer(text, reply_markup=markup)


@router.callback_query(F.data == "shops")
async def shops_back(c: CallbackQuery, lang: str):
    await c.answer()
    text, markup = await shops_view(c.from_user.id, lang)
    await c.message.edit_text(text, reply_markup=markup)


def is_service(acc) -> bool:
    return bool(acc) and acc["tg_id"] == db.SERVICE_TG_ID


async def owned_shop(c: CallbackQuery):
    return await db.get_shop(conn, c.from_user.id, int(c.data.split(":")[1]))


@router.callback_query(F.data.startswith("sh:"))
async def shop_card(c: CallbackQuery, lang: str):
    await c.answer()
    s = await owned_shop(c)
    if not s:
        return await shops_back(c, lang)
    acc = await db.get_account(conn, s["account_id"])
    label = tr(lang, "emp_label") if is_service(acc) else acc["label"] if acc else "-"
    await c.message.edit_text(
        tr(lang, "shop_card", title=esc(s["title"]), id=s["shop_id"], label=esc(label),
           n=await db.count_active(conn, s["id"])),
        reply_markup=kb([(tr(lang, "shop_invoices"), f"ps:{s['id']}")],
                        [(tr(lang, "shop_remove"), f"shdel:{s['id']}")],
                        [(tr(lang, "back"), "shops")]))


@router.callback_query(F.data.startswith("shdel:"))
async def shop_remove_confirm(c: CallbackQuery, lang: str):
    await c.answer()
    s = await owned_shop(c)
    if s:
        await c.message.edit_text(
            tr(lang, "shop_remove_q", title=esc(s["title"]), n=await db.count_active(conn, s["id"])),
            reply_markup=kb([(tr(lang, "shop_remove_yes"), f"shdelyes:{s['id']}"), (tr(lang, "no"), f"sh:{s['id']}")]))


@router.callback_query(F.data.startswith("shdelyes:"))
async def shop_remove(c: CallbackQuery, lang: str):
    await c.answer()
    s = await owned_shop(c)
    if not s:
        return
    text = tr(lang, "shop_removed")
    if is_service(await db.get_account(conn, s["account_id"])):
        text += tr(lang, "emp_remove_hint")
    await db.remove_shop(conn, c.from_user.id, s["id"])
    await c.message.edit_text(text, reply_markup=kb([(tr(lang, "back"), "shops")]))


# ---------- balans va to'lov ----------

@router.message(menu_button("menu_balance"))
async def balance_view(m: Message, state: FSMContext, lang: str):
    await state.clear()
    if not billing.enabled():
        return await m.answer(tr(lang, "use_menu"), reply_markup=menu(lang))
    bal = billing.money(await billing.balance(conn, m.from_user.id))
    if billing.subscription():
        until = await billing.sub_until(conn, m.from_user.id)
        state_text = tr(lang, "sub_active", d=billing.fmt_day(until)) if until else tr(lang, "sub_none")
        text = tr(lang, "balance_sub", bal=bal, sub=state_text, price=billing.money(billing.SUB), days=billing.SUB_DAYS)
        markup = sub_kb(lang, bool(until))
    else:
        text, markup = tr(lang, "balance", bal=bal, price=billing.money(billing.PRICE)), topup_kb(lang)
    if billing.is_free(m.from_user.id):
        text += tr(lang, "balance_free")
    await m.answer(text, reply_markup=markup)


@router.callback_query(F.data == "sub")
async def sub_buy(c: CallbackQuery, state: FSMContext, lang: str):
    await c.answer()
    await state.clear()
    if not billing.subscription():
        return
    end, need = await billing.buy_sub(conn, c.from_user.id)
    if not end:
        need = max(need, billing.MIN_TOPUP)
        return await c.message.answer(
            tr(lang, "sub_low", bal=billing.money(await billing.balance(conn, c.from_user.id)), need=billing.money(need)),
            reply_markup=kb([(tr(lang, "btn_pay_need", sum=billing.money(need)), f"pay:{need}")], [(tr(lang, "topup"), "pay")]))
    bal = await resume_unpaid(c.from_user.id)
    await c.message.answer(tr(lang, "sub_ok", d=billing.fmt_day(end), bal=billing.money(bal)))


@router.callback_query(F.data == "pay")
async def pay_pick(c: CallbackQuery, state: FSMContext, lang: str):
    await c.answer()
    await state.clear()
    if billing.enabled():
        sums = [(tr(lang, "topup_sum", sum=billing.money(a)), f"pay:{a}") for a in billing.packages()]
        text = tr(lang, "topup_pick_sub", price=billing.money(billing.SUB)) if billing.subscription() else \
            tr(lang, "topup_pick", price=billing.money(billing.PRICE))
        await c.message.answer(text, reply_markup=kb(
            *[sums[i:i + 2] for i in range(0, len(sums), 2)],
            [(tr(lang, "topup_other"), "pay:other")], [(tr(lang, "cancel"), "cancel")]))


async def order_view(lang: str, tg_id: int, amount: int):
    try:
        order = await billing.create_order(conn, tg_id, amount)
    except billing.AmountBusy as e:
        return (tr(lang, "order_busy", sum=billing.money(amount), min=e.minutes),
                kb([(tr(lang, "order_retry"), f"pay:{amount}")],
                   [(tr(lang, "topup_sum", sum=billing.money(e.free)), f"pay:{e.free}")], [(tr(lang, "cancel"), "cancel")]))
    if not order:
        return tr(lang, "order_limit"), None
    return (tr(lang, "order", id=order["id"], sum=billing.money(order["pay_amount"]), card=billing.CARDS[order["card"]],
               min=billing.minutes_left(order), how=tr(lang, "order_auto" if payments.alive() else "order_manual")),
            order_kb(lang, order["id"], billing.CARDS[order["card"]], order["pay_amount"]))


@router.callback_query(F.data.startswith("pay:"))
async def pay_order(c: CallbackQuery, state: FSMContext, lang: str):
    await c.answer()
    if not billing.enabled():
        return
    choice = c.data.split(":")[1]
    if choice == "other":
        await state.set_state(Topup.amount)
        return await c.message.edit_text(tr(lang, "topup_ask", min=billing.money(billing.MIN_TOPUP), max=billing.money(billing.MAX_TOPUP)),
                                         reply_markup=cancel_kb(lang))
    await state.clear()
    amount = billing.parse_topup(choice)
    if not amount:  # yangilanishdan oldingi tugma
        return await pay_pick(c, state, lang)
    text, markup = await order_view(lang, c.from_user.id, amount)
    if text != c.message.html_text:
        await c.message.edit_text(text, reply_markup=markup)


async def resume_unpaid(tg_id: int) -> int:
    """Balans yoki obuna yetmagani uchun kutgan kuzatuvlarni yoqadi va balansni qaytaradi."""
    bal = await billing.balance(conn, tg_id)
    sql = "UPDATE tasks SET status='active', next_check=0 WHERE tg_id=? AND status='unpaid'"
    if billing.subscription() and not await billing.sub_until(conn, tg_id):
        # Obunasiz faqat eski narxdagi kuzatuvlar balans hisobidan davom etadi
        sql = sql + " AND legacy=1" if billing.PRICE > 0 and bal >= billing.PRICE else ""
    elif not billing.subscription() and bal < billing.PRICE:
        sql = ""
    if sql:
        await conn.execute(sql, (tg_id,))
        await conn.commit()
    return bal


async def notify_paid(bot: Bot, order):
    lang = await db.get_lang(conn, order["tg_id"])
    # Xabar yetmasa ham kuzatuvlar yoqilishi uchun oldin turadi
    bal = await resume_unpaid(order["tg_id"])
    # Obuna uchun yetadigan pul tushsa, yoqish tugmasi shu yerda turadi
    until = billing.subscription() and await billing.sub_until(conn, order["tg_id"])
    markup = sub_kb(lang, bool(until)) if billing.subscription() and bal >= billing.SUB and not billing.is_free(order["tg_id"]) else None
    await bot.send_message(order["tg_id"], tr(lang, "order_paid", sum=billing.money(order["pay_amount"]), bal=billing.money(bal)),
                           reply_markup=markup)


@router.callback_query(F.data.startswith("paychk:"))
async def pay_check(c: CallbackQuery, lang: str):
    order = await billing.get_order(conn, int(c.data.split(":")[1]), c.from_user.id)
    if not order:
        return await c.answer()
    if order["status"] != "paid":
        await payments.check_now()
        order = await billing.get_order(conn, order["id"])
    if order["status"] == "paid":
        await c.answer()
        return await c.message.edit_text(tr(lang, "order_paid", sum=billing.money(order["pay_amount"]),
                                            bal=billing.money(await billing.balance(conn, c.from_user.id))))
    if time.time() - order["created"] < 120 or not await billing.claim_review(conn, order["id"]):
        return await c.answer(tr(lang, "order_wait"), show_alert=True)
    await c.answer(tr(lang, "order_review"), show_alert=True)
    for admin_id in ADMIN_IDS:
        alang = await db.get_lang(conn, admin_id)
        seen = ", ".join(fmt_ms(int(r["ts"] * 1000)) for r in await billing.unmatched(conn, order)) or "-"
        try:
            await c.bot.send_message(
                admin_id, tr(alang, "adm_review", id=order["id"], sum=billing.money(order["pay_amount"]),
                          name=esc(await admin.display_name(conn, order["tg_id"])),
                          at=fmt_ms(int(order["created"] * 1000)), seen=seen, card=order["card"] or "-"),
                reply_markup=kb([(tr(alang, "adm_ok"), f"adm:ok:{order['id']}"), (tr(alang, "adm_no"), f"adm:no:{order['id']}")]))
        except Exception:
            logging.exception("admin notify")


ADM_SURE_MARK = "\n\n❓ "


@router.callback_query(F.data.startswith("adm:"), F.from_user.id.in_(ADMIN_IDS))
async def pay_admin(c: CallbackQuery, lang: str):
    _, action, oid = c.data.split(":")
    order = await billing.get_order(conn, int(oid))
    if not order:
        return await c.answer()
    await c.answer()
    base = c.message.html_text.split(ADM_SURE_MARK)[0]
    if order["status"] == "cancelled":
        return await c.message.edit_text(base + "\n\n" + tr(lang, "adm_cancelled"))
    if action == "ok":
        # Mijoz chekiga qarab emas, bankda ko'rib tasdiqlansin: avval qayta so'raymiz
        if order["status"] == "paid":
            return await c.message.edit_text(base + "\n\n" + tr(lang, "adm_already"))
        return await c.message.edit_text(
            base + ADM_SURE_MARK + tr(lang, "adm_sure", card=order["card"] or "-", sum=billing.money(order["pay_amount"])),
            reply_markup=kb([(tr(lang, "adm_yes"), f"adm:yes:{order['id']}")], [(tr(lang, "adm_back"), f"adm:back:{order['id']}")]))
    if action == "back":
        if order["status"] == "paid":
            return await c.message.edit_text(base + "\n\n" + tr(lang, "adm_already"))
        return await c.message.edit_text(base, reply_markup=kb(
            [(tr(lang, "adm_ok"), f"adm:ok:{order['id']}"), (tr(lang, "adm_no"), f"adm:no:{order['id']}")]))
    if action == "yes":
        first = await billing.mark_paid(conn, order["id"], f"admin:{c.from_user.id}")
        await c.message.edit_text(base + "\n\n" + tr(lang, "adm_done_ok" if first else "adm_already"))
        if first:
            await billing.claim_incoming(conn, order)
            await notify_paid(c.bot, order)
    elif order["status"] == "paid":
        await c.message.edit_text(base + "\n\n" + tr(lang, "adm_already"))
    else:
        await c.message.edit_text(base + "\n\n" + tr(lang, "adm_done_no"))
        clang = await db.get_lang(conn, order["tg_id"])
        await c.bot.send_message(order["tg_id"], tr(clang, "order_rejected", id=order["id"]))


# ---------- kuzatuvlar ro'yxati ----------

def days_text(days) -> str:
    """26.11, 28.11, 30.11-03.12"""
    runs = []
    for d in sorted(map(date.fromisoformat, days)):
        if runs and d - runs[-1][1] == timedelta(days=1):
            runs[-1][1] = d
        else:
            runs.append([d, d])
    return ", ".join(f"{a:%d.%m}" if a == b else f"{a:%d.%m}-{b:%d.%m}" for a, b in runs)


def range_text(lang, deadline: int, days=None) -> str:
    """Kun oxiri - "... gacha"; aniq vaqt - "hozirgidan oldingi" tanlovi."""
    if days:
        return days_text(days)
    if datetime.fromtimestamp(deadline / 1000, TASHKENT).strftime("%H:%M") == "23:59":
        return tr(lang, "range_until", d=fmt_ms(deadline)[:10])
    return tr(lang, "range_before", d=fmt_ms(deadline + 1))


def task_card(lang, t) -> str:
    text = tr(lang, "task_card", shop=esc(t["shop_title"]), num=t["invoice_number"] or t["invoice_id"],
              status=tr(lang, f"st_{t['status']}"), mode=tr(lang, f"mode_{t['mode']}"),
              range=range_text(lang, t["deadline_ms"], t["days"] and t["days"].split(",")))
    if t["booked_ms"]:
        text += "\n" + tr(lang, "task_current", d=fmt_ms(t["booked_ms"]))
    return text


async def get_task(tg_id: int, task_id: int):
    return await db.fetchone(conn, db.TASK_SQL + "WHERE t.id=? AND t.tg_id=?", (task_id, tg_id))


@router.message(menu_button("menu_tasks"))
async def tasks(m: Message, state: FSMContext, lang: str):
    await state.clear()
    rows = await db.fetchall(
        conn, db.TASK_SQL + "WHERE t.tg_id=? AND t.status IN ('active','auth','unpaid','error') ORDER BY s.title, t.id DESC LIMIT 20",
        (m.from_user.id,))
    if not rows:
        return await m.answer(tr(lang, "tasks_none"))
    await m.answer(tr(lang, "tasks_count", n=len(rows)))
    for t in rows:
        await m.answer(task_card(lang, t), reply_markup=task_kb(lang, t["id"], t["mode"], t["status"]))


# ---------- nakladnoylar va kuzatuv yaratish ----------

async def no_money(m: Message, tg_id: int, lang: str, legacy: bool = False) -> bool:
    """Obuna yoki balans yetmasa, to'lashni taklif qiladi."""
    if await billing.can_watch(conn, tg_id, legacy):
        return False
    if billing.subscription() and not legacy:
        await m.answer(tr(lang, "need_sub", price=billing.money(billing.SUB), days=billing.SUB_DAYS,
                          bal=billing.money(await billing.balance(conn, tg_id))), reply_markup=sub_kb(lang))
        return True
    await m.answer(tr(lang, "need_topup", bal=billing.money(await billing.balance(conn, tg_id)),
                      price=billing.money(billing.PRICE)), reply_markup=topup_kb(lang))
    return True


async def send_invoices(m: Message, shop, lang: str, edit: bool = False):
    items = await with_token(conn, uz, shop["account_id"], lambda t: uz.list_invoices(t, shop["shop_id"]))
    created = [i for i in map(invoice_info, items) if i["status"] == "CREATED"]
    if not created:
        return await m.answer(tr(lang, "no_invoices", shop=esc(shop["title"])))
    rows = [[(f"№{i['number']} · {fmt_ms(i['slot_ms']) if i['slot_ms'] else tr(lang, 'no_slot')}",
              f"inv:{shop['id']}:{i['id']}")] for i in created[:30]]
    await (m.edit_text if edit else m.answer)(tr(lang, "pick_invoice", shop=esc(shop["title"])), reply_markup=kb(*rows))


@router.message(menu_button("menu_invoices"))
async def invoices(m: Message, state: FSMContext, lang: str):
    await state.clear()
    shops_ = await db.list_shops(conn, m.from_user.id)
    if not shops_:
        return await m.answer(tr(lang, "start_connect"), reply_markup=connect_kb(lang))
    if len(shops_) == 1:
        return await send_invoices(m, shops_[0], lang)
    await m.answer(tr(lang, "pick_shop"), reply_markup=kb(*[[(f"🏪 {s['title']}", f"ps:{s['id']}")] for s in shops_]))


@router.callback_query(F.data.startswith("ps:"))
async def pick_shop(c: CallbackQuery, lang: str):
    await c.answer()
    s = await owned_shop(c)
    if s:
        await send_invoices(c.message, s, lang)


@router.callback_query(F.data.startswith("inv:"))
async def pick_invoice(c: CallbackQuery, state: FSMContext, lang: str):
    await c.answer()
    s = await owned_shop(c)
    if not s:
        return
    inv_id = int(c.data.split(":")[2])
    if await no_money(c.message, c.from_user.id, lang):
        return
    items = await with_token(conn, uz, s["account_id"], lambda t: uz.list_invoices(t, s["shop_id"]))
    inv = next((invoice_info(i) for i in items if i.get("id") == inv_id), None)
    if not inv:
        return await c.message.answer(tr(lang, "invoice_gone"))
    await state.clear()
    # mid: eski xabardagi tugma boshqa nakladnoyga ta'sir qilmasligi uchun
    await state.update_data(inv=inv, shop_ref=s["id"], mid=c.message.message_id)
    await c.message.edit_text(
        tr(lang, "ask_days", shop=esc(s["title"]), num=inv["number"],
           cur=fmt_ms(inv["slot_ms"]) if inv["slot_ms"] else tr(lang, "no_slot")),
        reply_markup=calendar_kb(lang, (), today()))


def today() -> date:
    return datetime.now(TASHKENT).date()


@router.callback_query(F.data.startswith("dl:"))
async def old_deadline(c: CallbackQuery, lang: str):
    """Yangilanishdan oldingi xabarlarda qolgan tugmalar."""
    await c.answer()
    await c.message.answer(tr(lang, "stale"))


@router.callback_query(F.data.startswith("cal:"))
async def pick_days(c: CallbackQuery, state: FSMContext, lang: str):
    choice = c.data.split(":", 1)[1]
    data = await state.get_data()
    inv = data.get("inv")
    if choice == "x":
        return await c.answer()
    if not inv or data.get("mid") != c.message.message_id:
        await c.answer()
        return await c.message.answer(tr(lang, "stale"))
    now = today()
    days = [d for d in data.get("days") or [] if d >= now.isoformat()]

    if choice == "back":
        await c.answer()
        await state.clear()
        shop = await db.get_shop(conn, c.from_user.id, data.get("shop_ref") or 0)
        if shop:
            await send_invoices(c.message, shop, lang, edit=True)
        return
    if choice == "go":
        if not days:
            return await c.answer(tr(lang, "cal_none"), show_alert=True)
        end = datetime.combine(date.fromisoformat(max(days)), dtime(23, 59), TASHKENT)
        deadline = int(end.timestamp() * 1000)
        await state.update_data(days=days, deadline=deadline)
        await c.answer()
        text, markup = await mode_view(lang, c.from_user.id, inv, deadline, days)
        return await c.message.edit_text(text, reply_markup=markup)

    try:
        d = date.fromisoformat(choice)
    except ValueError:
        return await c.answer()
    if not now <= d < now - timedelta(days=now.weekday()) + timedelta(weeks=CAL_WEEKS):
        return await c.answer(tr(lang, "stale"))
    days = sorted(set(days) ^ {choice})
    # Holat tarmoq so'rovidan oldin saqlanadi: tez bosilgan tugmalar bir-birini o'chirib yubormasin
    await state.update_data(days=days)
    await c.answer()
    await c.message.edit_reply_markup(reply_markup=calendar_kb(lang, days, now))


async def mode_view(lang, tg_id: int, inv: dict, deadline: int, days):
    text = tr(lang, "ask_mode", num=inv["number"], range=range_text(lang, deadline, days), keep=KEEP_UPDATES)
    if not billing.is_free(tg_id) and not billing.subscription():
        text += tr(lang, "mode_need_pay", bal=billing.money(await billing.balance(conn, tg_id)), price=billing.money(billing.PRICE))
    return (text,
            kb([(tr(lang, "mode_notify"), "mode:notify")],
               [(tr(lang, "mode_book"), "mode:book")],
               [(tr(lang, "cancel"), "cancel")]))


@router.callback_query(F.data.startswith("mode:"))
async def pick_mode(c: CallbackQuery, state: FSMContext, lang: str):
    await c.answer()
    data = await state.get_data()
    inv, deadline, days, mode = data.get("inv"), data.get("deadline"), data.get("days"), c.data.split(":")[1]
    shop = await db.get_shop(conn, c.from_user.id, data.get("shop_ref") or 0)
    if not inv or not deadline or not days or not shop or mode not in ("notify", "book") or data.get("mid") != c.message.message_id:
        return await c.message.answer(tr(lang, "stale"))
    if await no_money(c.message, c.from_user.id, lang):
        return
    await state.clear()

    # Bitta nakladnoy uchun bitta kuzatuv
    await conn.execute("UPDATE tasks SET status='stopped' WHERE tg_id=? AND invoice_id=? AND status IN ('active','auth','unpaid','error')",
                       (c.from_user.id, inv["id"]))
    cur = await conn.execute(
        "INSERT INTO tasks (tg_id, shop_ref, invoice_id, invoice_number, stock_id, pool_source, deadline_ms, days, mode, booked_ms) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (c.from_user.id, shop["id"], inv["id"], str(inv["number"]), inv["stock_id"], inv["pool_source"], deadline, ",".join(days), mode,
         inv["slot_ms"]))
    await conn.commit()
    t = await get_task(c.from_user.id, cur.lastrowid)
    await c.message.edit_text(tr(lang, "task_started") + "\n\n" + task_card(lang, t),
                              reply_markup=task_kb(lang, t["id"], t["mode"], t["status"]))


TASK_ACTIONS = {
    "stop": "status='stopped'",
    "book": "mode='book', status='active', next_check=0",
    "resume": "status='active', next_check=0",
    "notify": "mode='notify', status='active'",
}


@router.callback_query(F.data.startswith("t:"))
async def task_action(c: CallbackQuery, lang: str):
    await c.answer()
    _, action, task_id = c.data.split(":")
    t = await get_task(c.from_user.id, int(task_id))
    # Yakunlangan kuzatuv eski xabardagi tugma bilan qayta yoqilib, ikkinchi marta pul yechilmasin
    if not t or action not in TASK_ACTIONS or t["status"] == "booked":
        return await c.message.answer(tr(lang, "stale"))
    if action != "stop" and not t["verified"]:
        return await c.message.answer(tr(lang, "start_connect"), reply_markup=connect_kb(lang))
    if action != "stop" and await no_money(c.message, c.from_user.id, lang, bool(t["legacy"])):
        return
    if action != "stop":
        # Shu nakladnoyning boshqa kuzatuvi parallel ishlab qolmasin
        await conn.execute("UPDATE tasks SET status='stopped' WHERE tg_id=? AND invoice_id=? AND id<>? AND status IN ('active','auth','unpaid')",
                           (c.from_user.id, t["invoice_id"], t["id"]))
    await conn.execute(f"UPDATE tasks SET {TASK_ACTIONS[action]} WHERE id=?", (t["id"],))
    await conn.commit()
    t = await get_task(c.from_user.id, t["id"])
    await c.message.edit_text(task_card(lang, t) + "\n\n" + tr(lang, f"note_{action}"),
                              reply_markup=task_kb(lang, t["id"], t["mode"], t["status"]))


# ---------- admin paneli ----------

is_admin = F.from_user.id.in_(ADMIN_IDS)


def panel_kb(lang, *rows):
    return kb(*rows, [(tr(lang, "back"), "ap:home")])


async def panel_home(lang: str):
    f = await admin.finance(conn)
    _, users = await admin.user_page(conn, 0)
    return (tr(lang, "ap_home", users=users, income=billing.money(f["today"][0]), profit=billing.money(f["month"][2])),
            kb([(tr(lang, "ap_users"), "ap:users:0"), (tr(lang, "ap_find"), "ap:find")],
               [(tr(lang, "ap_books"), "ap:books:0")],
               [(tr(lang, "ap_finance"), "ap:fin"), (tr(lang, "ap_events"), "ap:events")],
               [(tr(lang, "ap_log"), "ap:log:all"), (tr(lang, "ap_errors"), "ap:log:err")],
               [(tr(lang, "ap_bc"), "ap:bc")],
               *([[(tr(lang, "ap_site"), "ap:site")]] if ADMIN_URL else [])))


async def panel_users(lang: str, page: int):
    rows, total = await admin.user_page(conn, page)
    nav = []
    if page:
        nav.append(("⬅️", f"ap:users:{page - 1}"))
    if (page + 1) * admin.PAGE < total:
        nav.append(("➡️", f"ap:users:{page + 1}"))
    buttons = [[(f"{admin.user_name(u)[:30]} · {billing.money(await billing.balance(conn, u['tg_id']))}", f"ap:user:{u['tg_id']}")]
               for u in rows]
    return tr(lang, "ap_users_head", n=total), panel_kb(lang, *buttons, *([nav] if nav else []))


async def panel_user(lang: str, tg_id: int):
    s = await admin.user_stats(conn, tg_id)
    if not s:
        return tr(lang, "ap_not_found"), panel_kb(lang)
    u = s["user"]
    return (tr(lang, "ap_user", name=esc(u["name"] or admin.user_name(u)), username=esc(f"@{u['username']}" if u["username"] else "-"),
               shops=esc(", ".join(s["shops"])[:500]) or "-", active=s["active"], booked=s["booked"],
               paid=billing.money(s["paid"]), bonus=billing.money(s["bonus"]), spent=billing.money(s["spent"]), bal=billing.money(s["bal"])),
            panel_kb(lang, [(tr(lang, "ap_bonus"), f"ap:bonus:{tg_id}")]))


async def panel_finance(lang: str):
    f = await admin.finance(conn)
    rows = [tr(lang, "ap_fin_row", period=tr(lang, f"ap_{p}"), income=billing.money(f[p][0]), spent=billing.money(f[p][1]),
               profit=billing.money(f[p][2])) for p in ("today", "week", "month", "all")]
    text = tr(lang, "ap_fin", rows="\n\n".join(rows), n=f["booked_n"], booked=billing.money(f["booked"]),
              bonus=billing.money(f["bonus"]), left=billing.money(f["left"]))
    return text, panel_kb(lang, [(tr(lang, "ap_exp_add"), "ap:exp"), (tr(lang, "ap_exp_list"), "ap:exps")])


async def panel_expenses(lang: str):
    rows = await admin.last_expenses(conn)
    return (tr(lang, "ap_exps" if rows else "ap_exps_none"),
            panel_kb(lang, *[[(f"❌ {fmt_ms(int(e['ts'] * 1000))[:5]} · {billing.money(e['amount'])} · {e['note'][:25]}", f"ap:expdel:{e['id']}")]
                             for e in rows]))


async def panel_books(lang: str, page: int):
    rows, total = await admin.bookings(conn, page)
    nav = ([("⬅️", f"ap:books:{page - 1}")] if page else []) + ([("➡️", f"ap:books:{page + 1}")] if (page + 1) * admin.PAGE < total else [])
    items = [tr(lang, "ap_book", at=fmt_ms(int(b["ts"] * 1000)) if b["ts"] else tr(lang, "ap_book_old"),
                name=esc(admin.user_name(b)[:60]), shop=esc((b["shop_title"] or "-")[:60]), num=esc(b["invoice_number"]),
                slot=fmt_ms(b["slot_ms"]), paid=tr(lang, "ap_book_paid", sum=billing.money(b["amount"])) if b["amount"] else "",
                bad=tr(lang, "ap_book_bad") if b["verified"] == 0 else "") for b in rows]
    return tr(lang, "ap_books_head", n=total) + "\n\n" + ("\n\n".join(items) or "-"), panel_kb(lang, *([nav] if nav else []))


async def panel_events(lang: str):
    rows = [f"{datetime.fromtimestamp(e['ts'], TASHKENT):%d.%m %H:%M} {tr(lang, 'ap_ev_' + e['kind'])} "
            f"{billing.money(e['amount'])} · {esc(admin.user_name(e))}" for e in await admin.events(conn)]
    return tr(lang, "ap_events_head") + "\n\n" + ("\n".join(rows) or "-"), panel_kb(lang)


async def panel_log(lang: str, errors: bool):
    text = admin.read_log(errors)
    title = tr(lang, "ap_errors" if errors else "ap_log")
    return (f"<b>{title}</b>\n\n" + (f"<pre>{esc(text)}</pre>" if text else tr(lang, "ap_log_empty")),
            panel_kb(lang, [(tr(lang, "ap_refresh"), f"ap:log:{'err' if errors else 'all'}")]))


@router.message(Command("admin"), is_admin)
async def panel_start(m: Message, state: FSMContext, lang: str):
    await state.clear()
    text, markup = await panel_home(lang)
    await m.answer(text, reply_markup=markup)


@router.callback_query(F.data.startswith("ap:"), is_admin)
async def panel(c: CallbackQuery, state: FSMContext, lang: str):
    await state.clear()
    _, action, *args = c.data.split(":")
    if action == "give":
        return await panel_give(c, lang, int(args[0]), int(args[1]))
    if action == "bcgo":
        return await panel_bc_go(c, lang, int(args[0]))
    await c.answer()
    if action == "site":
        if ADMIN_URL:
            await c.message.answer(tr(lang, "ap_site_link"), reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=tr(lang, "ap_site"), url=web.login_link(c.from_user.id))]]))
        return
    if action == "bonus":
        await state.set_state(Panel.bonus)
        await state.update_data(bonus_tg=int(args[0]))
        text, markup = tr(lang, "ap_ask_bonus", max=billing.money(admin.MAX_BONUS)), panel_kb(lang)
    elif action == "find":
        await state.set_state(Panel.find)
        text, markup = tr(lang, "ap_ask_find"), panel_kb(lang)
    elif action == "bc":
        b = await broadcast.current(conn)
        if b:
            sent, total = await broadcast.progress(conn, b["id"])
            text, markup = tr(lang, "bc_busy", sent=sent, total=total), panel_kb(lang, [(tr(lang, "ap_refresh"), "ap:bc")])
        else:
            await state.set_state(Panel.broadcast)
            text, markup = tr(lang, "bc_ask", n=len(await broadcast.recipients(conn))), panel_kb(lang)
    elif action == "exp":
        await state.set_state(Panel.expense)
        text, markup = tr(lang, "ap_ask_exp"), panel_kb(lang)
    elif action == "users":
        text, markup = await panel_users(lang, int(args[0]))
    elif action == "user":
        text, markup = await panel_user(lang, int(args[0]))
    elif action == "fin":
        text, markup = await panel_finance(lang)
    elif action in ("exps", "expdel"):
        if action == "expdel":
            await admin.delete_expense(conn, int(args[0]))
        text, markup = await panel_expenses(lang)
    elif action == "books":
        text, markup = await panel_books(lang, int(args[0]))
    elif action == "events":
        text, markup = await panel_events(lang)
    elif action == "log":
        text, markup = await panel_log(lang, args[0] == "err")
    else:
        text, markup = await panel_home(lang)
    await c.message.edit_text(text, reply_markup=markup)


async def grant_bonus(bot: Bot, key: str, tg_id: int, amount: int, admin_id: int) -> str:
    """ok | unsent (yozildi, xabar yetmadi) | duplicate | low."""
    res = await billing.give_bonus(conn, key, tg_id, amount, admin_id)
    if res != "ok":
        return res
    logging.info("bonus tg=%s amount=%s admin=%s", tg_id, amount, admin_id)
    bal = await resume_unpaid(tg_id)
    if amount > 0:
        try:
            await bot.send_message(tg_id, tr(await db.get_lang(conn, tg_id), "bonus_got", sum=billing.money(amount), bal=billing.money(bal)))
        except Exception as e:
            logging.warning("bonus notify tg=%s: %s", tg_id, type(e).__name__)
            return "unsent"
    return "ok"


async def panel_give(c: CallbackQuery, lang: str, tg_id: int, amount: int):
    # Bitta tasdiq xabari - bitta bonus: tugma ikki marta bosilsa ham takrorlanmaydi
    res = await grant_bonus(c.bot, f"{c.message.chat.id}:{c.message.message_id}", tg_id, amount, c.from_user.id)
    if res in ("duplicate", "low"):
        return await c.answer(tr(lang, f"ap_give_{res}"), show_alert=True)
    await c.answer()
    text, markup = await panel_user(lang, tg_id)
    await c.message.edit_text(tr(lang, f"ap_give_{res}") + "\n\n" + text, reply_markup=markup)


async def panel_bc_go(c: CallbackQuery, lang: str, msg_id: int):
    res = await broadcast.create(conn, c.from_user.id, c.message.chat.id, msg_id)
    if res != "ok":
        return await c.answer(tr(lang, "bc_wait" if res == "busy" else "bc_duplicate"), show_alert=True)
    await c.answer()
    logging.info("broadcast started by admin=%s msg=%s", c.from_user.id, msg_id)
    broadcast.start(conn, c.bot)
    await c.message.edit_text(tr(lang, "bc_started"))


# ---------- texnik buyruqlar ----------

@router.message(Command("fast"), is_admin)
async def fast_mode(m: Message, lang: str):
    """429 dan keyingi xavfsiz rejimni o'chiradi."""
    was = await service.is_safe(conn)
    await service.set_safe(conn, False)
    await m.answer(tr(lang, "ap_fast_on" if was else "ap_fast_already",
                      every=service.CHECK_INTERVAL, gap=f"{service.CHECK_GAP:g}"))


@router.message(Command("service"), F.from_user.id.in_(ADMIN_IDS))
async def service_start(m: Message, state: FSMContext, lang: str):
    await state.clear()
    await state.set_state(Service.phone)
    await m.answer(tr(lang, "svc_phone"), reply_markup=cancel_kb(lang))


@router.message(Command("debug_shops"))
async def debug_shops(m: Message):
    accounts = list(await db.list_accounts(conn, m.from_user.id))
    service = await db.get_service(conn)
    if service and m.from_user.id in ADMIN_IDS:
        accounts.append(service)
    for acc in accounts:
        found = await with_token(conn, uz, acc["id"], uz.list_shops)
        await m.answer(f"{esc(acc['label'])}: <code>{esc(found)[:3000]}</code>")


@router.message(Command("debug_invoices"))
async def debug_invoices(m: Message):
    for s in await db.list_shops(conn, m.from_user.id):
        items = await with_token(conn, uz, s["account_id"], lambda t: uz.list_invoices(t, s["shop_id"]))
        text = f"{s['shop_id']}: {len(items)}\n" + (json.dumps(items[0], ensure_ascii=False)[:2500] if items else "")
        await m.answer(f"<code>{esc(text)}</code>")


@router.message(Command("check"))
async def check(m: Message, command: CommandObject):
    shops_ = await db.list_shops(conn, m.from_user.id)
    if not shops_ or not (command.args or "").strip().isdigit():
        return
    s = shops_[0]
    slots = await with_token(conn, uz, s["account_id"],
                             lambda t: uz.get_slots(t, s["shop_id"], int(command.args), "FULLFILMENT"))
    await m.answer("\n".join(f"{fmt_ms(x['timeFrom'])} - {fmt_ms(x['timeTo'])}" for x in slots) or "-")


# ---------- do'konni ulash: bot xodim qilib qo'shiladi (matn kutadigan holatlar, menyudan keyin) ----------

@router.callback_query(F.data == "login")
async def connect_start(c: CallbackQuery, state: FSMContext, lang: str):
    await c.answer()
    await state.clear()
    phone = await db.service_phone(conn)
    if not phone or not await db.get_service(conn):
        return await c.message.answer(tr(lang, "emp_off"))
    await c.message.answer(tr(lang, "emp_1", phone=esc(phone)),
                           reply_markup=kb([(tr(lang, "emp_done"), "emp:done")], [(tr(lang, "cancel"), "cancel")]))


@router.callback_query(F.data == "emp:done")
async def connect_done(c: CallbackQuery, state: FSMContext, lang: str):
    await c.answer()
    await state.set_state(Connect.shop)
    await c.message.answer(tr(lang, "emp_2"), reply_markup=cancel_kb(lang))


async def service_call(fn):
    """Xizmat akkaunti nomidan so'rov. U uzilgan bo'lsa, mijozga emas, adminga tegishli muammo."""
    acc = await db.get_service(conn)
    if not acc:
        raise UzumApiError("service account is not configured")
    try:
        return acc["id"], await with_token(conn, uz, acc["id"], fn)
    except UzumAuthError as e:
        logging.error("service account auth failed")
        raise UzumApiError("service account is unavailable") from e


_claim_lock = asyncio.Lock()


@router.message(Connect.shop, F.text)
async def connect_shop(m: Message, state: FSMContext, lang: str):
    text = m.text.strip()
    if not (text.isascii() and text.isdigit() and len(text) < 12):
        return await m.answer(tr(lang, "shop_id_digits"), reply_markup=cancel_kb(lang))
    shop_id = int(text)
    attempt = await db.reserve_attempt(conn, m.from_user.id, shop_id)
    if attempt is None:
        await state.clear()
        return await m.answer(tr(lang, "emp_limit"))
    try:
        acc_id, found = await service_call(uz.list_shops)
    except Exception:
        await db.release_attempt(conn, attempt)
        raise
    if shop_id not in dict(found):
        return await m.answer(tr(lang, "emp_not_visible"), reply_markup=cancel_kb(lang))
    await db.release_attempt(conn, attempt)
    async with _claim_lock:
        owners = {r["tg_id"] for r in await db.fetchall(conn, "SELECT tg_id FROM shops WHERE shop_id=?", (shop_id,))}
        free = not owners or m.from_user.id in owners
        if free:
            await db.attach_shops(conn, m.from_user.id, acc_id, [(shop_id, dict(found)[shop_id])])
    if free:
        return await connected(m, state, lang, acc_id, shop_id, dict(found)[shop_id])
    # Do'kon ID'si ochiq ma'lumot: boshqa odam ulagan do'konni faqat egasi qo'sha olsin
    await state.update_data(shop_id=shop_id)
    await state.set_state(Connect.proof)
    await m.answer(tr(lang, "emp_3"), reply_markup=cancel_kb(lang))


def proof_ok(text: str, items: list[dict]) -> bool:
    """Javob oxirgi 3 ta nakladnoydan biriga mosmi (raqam saytda oxirgi raqamisiz ko'rinadi)."""
    parts = text.split(maxsplit=1)
    if len(parts) != 2:
        return False
    number, price = re.sub(r"\D", "", parts[0]), re.sub(r"\D", "", parts[1])
    if not number or not price:
        return False
    for inv in items[:3]:
        full, total = str(inv.get("invoiceNumber") or ""), inv.get("fullPrice")
        if len(full) >= 10 and isinstance(total, (int, float)) and number in (full, full[:-1]) and int(price) == int(total):
            return True
    return False


@router.message(Connect.proof, F.text)
async def connect_proof(m: Message, state: FSMContext, lang: str):
    tg_id, shop_id = m.from_user.id, (await state.get_data())["shop_id"]
    attempt = await db.reserve_attempt(conn, tg_id, shop_id)
    if attempt is None:
        await state.clear()
        return await m.answer(tr(lang, "emp_limit"))
    try:
        _, found = await service_call(uz.list_shops)
        visible = shop_id in dict(found)
        acc_id, items = await service_call(lambda t: uz.list_invoices(t, shop_id)) if visible else (0, [])
    except Exception:
        await db.release_attempt(conn, attempt)
        raise
    if not visible:  # xodim shu orada o'chirilgan
        await db.release_attempt(conn, attempt)
        await state.set_state(Connect.shop)
        return await m.answer(tr(lang, "emp_not_visible"), reply_markup=cancel_kb(lang))
    if not items:
        await db.release_attempt(conn, attempt)
        await state.set_state(Connect.shop)
        return await m.answer(tr(lang, "emp_no_invoices"), reply_markup=cancel_kb(lang))
    if not proof_ok(m.text, items):
        return await m.answer(tr(lang, "emp_bad"), reply_markup=cancel_kb(lang))

    await db.release_attempt(conn, attempt)
    title = dict(found)[shop_id]
    await db.attach_shops(conn, tg_id, acc_id, [(shop_id, title)])
    await connected(m, state, lang, acc_id, shop_id, title)


async def connected(m: Message, state: FSMContext, lang: str, acc_id: int, shop_id: int, title: str):
    tg_id = m.from_user.id
    await state.clear()
    others = await db.fetchall(conn, "SELECT tg_id FROM shops WHERE shop_id=? AND tg_id<>? AND verified=1", (shop_id, tg_id))
    await m.answer(tr(lang, "shop_added", title=esc(title)), reply_markup=menu(lang))
    n = await db.resume_auth_tasks(conn, tg_id, acc_id)
    if n:
        await m.answer(tr(lang, "tasks_resumed", n=n))
    for o in others:
        try:
            await m.bot.send_message(o["tg_id"], tr(await db.get_lang(conn, o["tg_id"]), "emp_other_user", shop=esc(title)))
        except Exception:
            logging.exception("other user notify")


# ---------- admin: xizmat akkauntini sozlash ----------

@router.message(Service.phone, F.text)
async def service_phone(m: Message, state: FSMContext, lang: str):
    phone = "+" + re.sub(r"\D", "", m.text)
    if not re.fullmatch(r"\+998\d{9}", phone):
        return await m.answer(tr(lang, "svc_phone_bad"), reply_markup=cancel_kb(lang))
    await state.update_data(svc_phone=phone)
    await state.set_state(Service.login)
    await m.answer(tr(lang, "svc_login"), reply_markup=cancel_kb(lang))


@router.message(Service.login, F.text)
async def service_login(m: Message, state: FSMContext, lang: str):
    await state.update_data(svc_login=m.text.strip())
    await state.set_state(Service.password)
    await m.answer(tr(lang, "svc_pass"), reply_markup=cancel_kb(lang))


def mask(login: str) -> str:
    if "@" in login:
        name, domain = login.split("@", 1)
        return f"{name[:3]}***@{domain}"
    return f"***{login[-4:]}"


@router.message(Service.password, F.text)
async def service_password(m: Message, state: FSMContext, lang: str):
    data, password = await state.get_data(), m.text
    try:
        await m.delete()
    except Exception:
        await m.answer(tr(lang, "pw_not_deleted"))
    if m.from_user.id not in ADMIN_IDS:
        return await state.clear()
    wait = await m.answer(tr(lang, "login_wait"))
    try:
        access, refresh, expires_at = await uz.login(data["svc_login"], password)
    except UzumAuthError:
        await state.set_state(Service.login)
        return await wait.edit_text(tr(lang, "login_bad"), reply_markup=cancel_kb(lang))
    except Exception:
        await state.clear()
        await wait.delete()
        raise
    await state.clear()
    acc_id = await db.save_service(conn, data["svc_phone"], mask(data["svc_login"]), access, refresh, expires_at)
    reset_backoff(acc_id)
    found = await with_token(conn, uz, acc_id, uz.list_shops)
    await wait.edit_text(tr(lang, "svc_ok", n=len(found)))


@router.message(Panel.find, F.text, is_admin)
async def panel_find(m: Message, state: FSMContext, lang: str):
    u = await admin.find_user(conn, m.text)
    if not u:
        return await m.answer(tr(lang, "ap_not_found"), reply_markup=panel_kb(lang))
    await state.clear()
    text, markup = await panel_user(lang, u["tg_id"])
    await m.answer(text, reply_markup=markup)


@router.message(Panel.bonus, F.text, is_admin)
async def panel_bonus(m: Message, state: FSMContext, lang: str):
    amount, tg_id = admin.parse_bonus(m.text), (await state.get_data())["bonus_tg"]
    s = await admin.user_stats(conn, tg_id)
    if not amount or not s:
        return await m.answer(tr(lang, "ap_ask_bonus", max=billing.money(admin.MAX_BONUS)), reply_markup=panel_kb(lang))
    await state.clear()
    await m.answer(tr(lang, "ap_confirm", name=esc(admin.user_name(s["user"])), sum=billing.money(amount),
                      bal=billing.money(s["bal"]), new=billing.money(s["bal"] + amount)),
                   reply_markup=kb([(tr(lang, "ap_yes"), f"ap:give:{tg_id}:{amount}"), (tr(lang, "no"), f"ap:user:{tg_id}")]))


@router.message(Panel.broadcast, is_admin)
async def panel_broadcast(m: Message, state: FSMContext, lang: str):
    """Har qanday xabar (matn, rasm, video, fayl) qabul qilinadi; tasdiqdan keyin mijozlarga nusxasi ketadi."""
    await state.clear()
    await m.reply(tr(lang, "bc_confirm", n=len(await broadcast.recipients(conn))),
                  reply_markup=kb([(tr(lang, "bc_yes"), f"ap:bcgo:{m.message_id}")], [(tr(lang, "bc_no"), "ap:home")]))


@router.message(Panel.expense, F.text, is_admin)
async def panel_expense(m: Message, state: FSMContext, lang: str):
    parsed = admin.parse_expense(m.text)
    if not parsed:
        return await m.answer(tr(lang, "ap_ask_exp"), reply_markup=panel_kb(lang))
    await state.clear()
    await admin.add_expense(conn, *parsed)
    text, markup = await panel_finance(lang)
    await m.answer(text, reply_markup=markup)


@router.message(Topup.amount, F.text)
async def topup_amount(m: Message, state: FSMContext, lang: str):
    amount = billing.parse_topup(m.text)
    if not billing.enabled() or not amount:
        return await m.answer(tr(lang, "topup_ask", min=billing.money(billing.MIN_TOPUP), max=billing.money(billing.MAX_TOPUP)),
                              reply_markup=cancel_kb(lang))
    await state.clear()
    text, markup = await order_view(lang, m.from_user.id, amount)
    await m.answer(text, reply_markup=markup)


@router.message()
async def fallback(m: Message, lang: str):
    await m.answer(tr(lang, "use_menu"), reply_markup=menu(lang))


async def refresh_titles():
    """Eski bazadan ko'chgan do'konlarda nom o'rniga ID turadi - haqiqiy nomini oladi."""
    for s in await db.fetchall(conn, "SELECT * FROM shops WHERE title=CAST(shop_id AS TEXT)"):
        try:
            title = dict(await with_token(conn, uz, s["account_id"], uz.list_shops)).get(s["shop_id"])
        except Exception as e:
            logging.warning("title refresh failed: %s", e)
            continue
        if title:
            await db.upsert_shop(conn, s["tg_id"], s["account_id"], s["shop_id"], title)


async def set_commands(bot: Bot):
    """Menyuda faqat /start. Har bir bot uchun bir marta; xatosi botni to'xtatmaydi."""
    row = await db.fetchone(conn, "SELECT value FROM settings WHERE key='commands_bot'")
    if row and row["value"] == str(bot.id):
        return
    try:
        await bot.set_my_commands([BotCommand(command="start", description=tr(DEFAULT_LANG, "cmd_start"))])
        await bot.set_my_commands([BotCommand(command="start", description=tr("ru", "cmd_start"))], language_code="ru")
    except Exception as e:
        return logging.warning("set_my_commands: %s", type(e).__name__)
    await conn.execute("INSERT INTO settings VALUES ('commands_bot', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                       (str(bot.id),))
    await conn.commit()


async def poll(dp: Dispatcher, bot: Bot):
    """Telegram vaqtincha cheklasa yoki uzilsa ham kuzatuvlar to'xtamaydi: kutib, qayta ulanadi."""
    pause = 60
    while True:
        began = time.time()
        try:
            return await dp.start_polling(bot, close_bot_session=False)
        except TelegramRetryAfter as e:
            # Tez-tez urinish cheklovni cho'zadi: tanaffus har safar ikki barobar, 15 daqiqagacha
            pause = 60 if time.time() - began > 600 else min(pause * 2, 900)
            wait = max(e.retry_after + 5, pause)
            logging.warning("telegram flood limit, waiting %s s", wait)
            await asyncio.sleep(wait)
        except TelegramNetworkError as e:
            logging.warning("telegram network: %s", type(e).__name__)
            await asyncio.sleep(15)


async def main():
    global conn, uz
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger().addHandler(RotatingFileHandler(admin.LOG_PATH, maxBytes=1_000_000, backupCount=3, encoding="utf-8"))
    for h in logging.getLogger().handlers:
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    conn = await db.connect()
    uz = UzumClient()
    bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
    dp = Dispatcher()
    dp.include_router(router)
    task = pay_task = names_task = site = None
    try:
        await billing.release_stale(conn)
        task = asyncio.create_task(worker(conn, uz, bot))
        if payments.configured():
            pay_task = asyncio.create_task(payments.run(conn, bot, lambda order: notify_paid(bot, order)))
        if ADMIN_URL:
            try:
                site = await web.start(lambda: conn, lambda *a: grant_bonus(bot, *a))
            except Exception:
                logging.exception("admin site")  # sayt yonmasa ham bot ishlayveradi
        await refresh_titles()
        names_task = asyncio.create_task(admin.fill_profiles(conn, bot))
        broadcast.start(conn, bot)  # qayta ishga tushishdan oldin tugamagan tarqatish davom etadi
        dp.startup.register(set_commands)
        await poll(dp, bot)
    finally:
        # Baza ochiq qolsa, xatodan keyin jarayon yopilmay, ishlayotgandek ko'rinib turadi
        running = [t for t in (task, pay_task, names_task, broadcast._task) if t]
        for t in running:
            t.cancel()
        await asyncio.gather(*running, return_exceptions=True)
        if site:
            await site.cleanup()
        await uz.close()
        await conn.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
