"""To'lov akkauntiga bir marta kirish: .venv\\Scripts\\python payment_login.py

Telefon, kod va parolni faqat shu oynaga yozing. Oxirida bank xabarlari tanilishini ko'rsatadi (raqamlar # bilan yopiladi).
Bot ishlab turganda ishga tushirmang: sessiya fayli band bo'ladi.
"""
import asyncio
import re
import sys

import billing
import payments
from config import PAY_BOT, PAY_SESSION, TG_API_HASH, TG_API_ID
from uzum import normalize_login


def ask_phone() -> str:
    """991234567 ham, +998991234567 ham qabul qilinadi."""
    return "+" + normalize_login(input("Telefon raqami: "))


async def main():
    sys.stdout.reconfigure(errors="replace")  # konsol emojini chiqara olmasa ham to'xtamasin
    if not (TG_API_ID and TG_API_HASH and billing.CARDS):
        return print(".env da TG_API_ID, TG_API_HASH va PAY_CARD ni to'ldiring")
    client = payments.new_client()
    await client.start(phone=ask_phone)
    try:
        print("Kirildi. Sessiya:", PAY_SESSION.with_suffix(".session"))
        peer = await payments.resolve(client)
        print(f"@{PAY_BOT} dagi oxirgi 30 xabar:\n")
        found = dict.fromkeys(billing.CARDS, 0)
        async for m in client.iter_messages(peer, limit=30):
            text = m.raw_text or ""
            income = None if m.out else payments.parse_income(text, billing.CARDS)
            if income:
                found[income[1]] += 1
            print("[TUSHUM TANILDI]" if income else "[tushum emas]", m.date.astimezone().strftime("%d.%m %H:%M"))
            print(re.sub(r"\d", "#", text), end="\n\n")
        for card, n in found.items():
            print(f"*{card}: tanilgan tushumlar {n}")
    finally:
        await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
