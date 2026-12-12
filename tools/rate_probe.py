"""Uzum tekshiruv tezligini botga tegmasdan sinash.

Faqat o'qiydi: time-slot/get so'raydi, hech qachon vaqt band qilmaydi va bazaga yozmaydi.
Botning xizmat akkauntini EMAS, o'zingizning sotuvchi akkauntingizni kiriting:
Uzum cheklovi akkauntga qo'yilgan bo'lsa, sinov mijozlarga ta'sir qilmaydi.
Kompyuterdan ishga tushiring (server IP si ham band bo'lmaydi). Birinchi 429 da o'zi to'xtaydi.

    python tools/rate_probe.py --every 5 --invoices 7 --minutes 30
"""
import argparse
import asyncio
import getpass
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from uzum import UzumApiError, UzumClient, UzumRateLimited  # noqa: E402


def pick(items, title):
    for i, (_, name) in enumerate(items, 1):
        print(f"  {i}. {name}")
    while True:
        s = input(f"{title} raqami: ").strip()
        if s.isdigit() and 1 <= int(s) <= len(items):
            return items[int(s) - 1][0]


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--every", type=float, default=5, help="har bir nakladnoy necha soniyada bir tekshiriladi")
    ap.add_argument("--invoices", type=int, default=7, help="nechta kuzatuvni taqlid qilish (bot hozir 7 ta)")
    ap.add_argument("--minutes", type=float, default=30)
    a = ap.parse_args()
    gap = a.every / a.invoices
    print(f"Reja: {a.invoices} ta kuzatuv, har biri {a.every:g} s da = {1 / gap:.2f} so'rov/s, {a.minutes:g} daqiqa")

    uz = UzumClient()
    try:
        token, _, _ = await uz.login(input("Uzum login (telefon yoki email): "), getpass.getpass("Parol (ko'rinmaydi): "))
        shops = await uz.list_shops(token)
        if not shops:
            return print("Akkauntda do'kon yo'q")
        shop = pick(shops, "Do'kon") if len(shops) > 1 else shops[0][0]
        invs = []
        for inv in await uz.list_invoices(token, shop):
            st = inv.get("invoiceStatus")
            st = st.get("value") if isinstance(st, dict) else inv.get("status")
            if st == "CREATED":
                invs.append((inv["id"], (inv.get("stock") or {}).get("poolSource") or "FULLFILMENT"))
        if not invs:
            return print("CREATED holatidagi nakladnoy yo'q: sinash uchun bittasi kerak")
        print(f"{len(invs)} ta nakladnoy topildi, navbat bilan so'raladi")

        lat, errors, n, start = [], 0, 0, time.monotonic()
        next_at, next_report = start, start + 60
        while time.monotonic() - start < a.minutes * 60:
            await asyncio.sleep(max(0.0, next_at - time.monotonic()))
            next_at += gap
            inv_id, pool = invs[n % len(invs)]
            t = time.monotonic()
            try:
                slots = await uz.get_slots(token, shop, inv_id, pool)
                lat.append((time.monotonic() - t) * 1000)
                errors = 0
            except UzumRateLimited:
                print(f"\n429 keldi: {n} so'rovdan keyin, {(time.monotonic() - start) / 60:.1f} daqiqada. Sinov to'xtadi.")
                print(f"Demak {1 / gap:.2f} so'rov/s ko'p. Kamroq bilan qayta sinang (--every ni oshiring).")
                break
            except UzumApiError as e:
                errors += 1
                print(f"xato: {str(e)[:150]}")
                if errors >= 5:
                    print("Ketma-ket 5 xato, to'xtadim")
                    break
            n += 1
            if time.monotonic() >= next_report:
                next_report += 60
                el = time.monotonic() - start
                print(f"{el / 60:4.0f} daq: {n} so'rov, {n / el:.2f}/s, javob o'rtacha {statistics.mean(lat):.0f} ms, "
                      f"oxirgisida {len(slots)} ta vaqt")
        else:
            print("\n429 bo'lmadi.")
        el = time.monotonic() - start
        if lat:
            lat.sort()
            print(f"Jami {n} so'rov, {el / 60:.1f} daqiqa, {n / el:.2f} so'rov/s. Javob: o'rtacha {statistics.mean(lat):.0f} ms, "
                  f"95% {lat[int(len(lat) * 0.95) - 1]:.0f} ms, eng sekin {lat[-1]:.0f} ms")
    finally:
        await uz.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nTo'xtatildi")
