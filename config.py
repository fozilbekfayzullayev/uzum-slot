import os
from datetime import timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.environ["BOT_TOKEN"]
ENCRYPTION_KEY = os.environ["ENCRYPTION_KEY"]
ALLOWED_USERS = {int(x) for x in os.getenv("ALLOWED_USERS", "").split(",") if x.strip()}
# Xizmat (xodim) akkauntini sozlay oladiganlar. Bo'sh bo'lsa va ALLOWED_USERS bitta bo'lsa - o'sha odam
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()}
if not ADMIN_IDS and len(ALLOWED_USERS) == 1:
    ADMIN_IDS = set(ALLOWED_USERS)
UZUM_OAUTH_BASIC = os.getenv("UZUM_OAUTH_BASIC", "")
CHECK_INTERVAL = int(os.getenv("CHECK_INTERVAL", "3"))
# Bitta akkauntdan tekshiruvlar orasidagi eng kam oraliq (soniya). 1 = soniyasiga ko'pi bilan bitta so'rov
CHECK_GAP = float(os.getenv("CHECK_GAP", "1.4"))
# Shuncha o'zgartirish imkoniyati sotuvchining o'ziga qoldiriladi
KEEP_UPDATES = int(os.getenv("KEEP_UPDATES", "1"))
# To'lov: ikkalasi ham to'ldirilmaguncha bot bepul ishlaydi
PRICE_BOOKING = int(os.getenv("PRICE_BOOKING") or 0)
# Oylik obuna. 0 bo'lsa, eski tartib: har band qilish uchun PRICE_BOOKING yechiladi.
# Obuna yoqilgan kuni ochiq turgan kuzatuvlar eski narxda (PRICE_BOOKING) tugaydi
SUB_PRICE = int(os.getenv("SUB_PRICE") or 0)
SUB_DAYS = int(os.getenv("SUB_DAYS") or 30)
PAY_CARD = os.getenv("PAY_CARD", "").strip()
# Avtomatik tasdiq: kartaga tushum xabarlarini o'qiydigan Telegram akkaunti (payments.py)
TG_API_ID = int(os.getenv("TG_API_ID") or 0)
TG_API_HASH = os.getenv("TG_API_HASH", "").strip()
PAY_BOT = os.getenv("PAY_BOT", "").strip().lstrip("@") or "HUMOcardbot"
# Sessiya fayli akkauntga to'liq kirish beradi, shuning uchun OneDrive'dan tashqarida turadi
PAY_SESSION = Path(os.getenv("LOCALAPPDATA") or Path.home() / ".local" / "share") / "uzum-slot-bot" / "pay"
DB_PATH = os.getenv("DB_PATH", "data.db")
# Admin sayti manzili, masalan https://panel.example.uz. Bo'sh bo'lsa, sayt yoqilmaydi
ADMIN_URL = os.getenv("ADMIN_URL", "").strip().rstrip("/")
# Olib berilgan slotlar e'lon qilinadigan kanal: @username yoki -100... id. Bot kanalda admin bo'lishi kerak.
# Bo'sh bo'lsa, e'lon qilinmaydi
NEWS_CHANNEL = os.getenv("NEWS_CHANNEL", "").strip()
WEB_PORT = int(os.getenv("WEB_PORT") or 8080)

UZUM_API = "https://api-seller.uzum.uz/api"
TASHKENT = timezone(timedelta(hours=5))
