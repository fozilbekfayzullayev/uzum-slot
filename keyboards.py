from datetime import date, timedelta

from aiogram.types import InlineKeyboardButton as IB
from aiogram.types import InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup

import billing
from i18n import LANGS, tr


def kb(*rows: list[tuple[str, str]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[IB(text=t, callback_data=d) for t, d in row] for row in rows])


def menu(lang) -> ReplyKeyboardMarkup:
    def b(key):
        return KeyboardButton(text=tr(lang, key))
    return ReplyKeyboardMarkup(
        keyboard=[[b("menu_invoices"), b("menu_tasks")],
                  [b("menu_shops"), b("menu_settings")],
                  [b("menu_balance"), b("menu_help")] if billing.enabled() else [b("menu_help")]],
        resize_keyboard=True)


def lang_kb() -> InlineKeyboardMarkup:
    return kb([(title, f"lang:{code}") for code, title in LANGS.items()])


def cancel_kb(lang) -> InlineKeyboardMarkup:
    return kb([(tr(lang, "cancel"), "cancel")])


def connect_kb(lang) -> InlineKeyboardMarkup:
    return kb([(tr(lang, "connect"), "login")])


def task_kb(lang, task_id: int, mode: str, status: str) -> InlineKeyboardMarkup | None:
    if status == "auth":
        return connect_kb(lang)
    if status == "unpaid":
        pay = [[(tr(lang, "btn_sub_on", sum=billing.money(billing.SUB)), "sub")]] if billing.subscription() else []
        return kb(*pay, [(tr(lang, "topup"), "pay")], [(tr(lang, "btn_resume"), f"t:resume:{task_id}")],
                  [(tr(lang, "btn_stop"), f"t:stop:{task_id}")])
    if status == "booked":
        return None
    if status != "active":
        return kb([(tr(lang, "btn_resume"), f"t:resume:{task_id}")])
    other = "notify" if mode == "book" else "book"
    return kb([(tr(lang, f"mode_{other}"), f"t:{other}:{task_id}")],
              [(tr(lang, "btn_stop"), f"t:stop:{task_id}")])


CAL_WEEKS = 8


def calendar_kb(lang, picked, today: date) -> InlineKeyboardMarkup:
    start = today - timedelta(days=today.weekday())

    def cell(d: date) -> tuple[str, str]:
        if d < today:
            return "·", "cal:x"
        # Belgilangan kunda oy yozilmaydi: tor tugmada matn qirqilib qoladi
        return (f"✅{d:%d}" if d.isoformat() in picked else f"{d:%d.%m}"), f"cal:{d.isoformat()}"

    return kb([(w, "cal:x") for w in tr(lang, "weekdays").split()],
              *[[cell(start + timedelta(days=7 * w + i)) for i in range(7)] for w in range(CAL_WEEKS)],
              [(tr(lang, "cal_go"), "cal:go")], [(tr(lang, "back"), "cal:back")])


def found_kb(lang, task_id: int) -> InlineKeyboardMarkup:
    return kb([(tr(lang, "btn_book_now"), f"t:book:{task_id}")], [(tr(lang, "btn_stop"), f"t:stop:{task_id}")])


def topup_kb(lang) -> InlineKeyboardMarkup:
    return kb([(tr(lang, "topup"), "pay")])


def sub_kb(lang, active: bool = False) -> InlineKeyboardMarkup:
    return kb([(tr(lang, "btn_sub_extend" if active else "btn_sub_on", sum=billing.money(billing.SUB)), "sub")],
              [(tr(lang, "topup"), "pay")])


def order_kb(lang, order_id: int, card: str, amount: int) -> InlineKeyboardMarkup:
    # aiogram 3.13 da CopyTextButton yo'q, lekin ortiqcha maydon Telegram'ga o'zgarishsiz yuboriladi
    return InlineKeyboardMarkup(inline_keyboard=[
        [IB(text=tr(lang, "copy_card"), copy_text={"text": "".join(card.split())})],
        [IB(text=tr(lang, "copy_sum"), copy_text={"text": str(amount)})],
        [IB(text=tr(lang, "order_check"), callback_data=f"paychk:{order_id}")]])
