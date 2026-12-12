# Uzum slot bot (MVP)

Uzum seller panelida nakladnoy ta'minlash vaqtini kuzatadi. Belgilangan sanadan oldin bo'sh vaqt chiqsa, Telegram'ga xabar beradi yoki o'zi band qiladi.

## Ishga tushirish

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

`.env` ni to'ldiring: `BOT_TOKEN`, `ENCRYPTION_KEY`, `ALLOWED_USERS` (o'z Telegram ID'ingiz). Keyin:

```
python bot.py
```

## Botda

Hamma narsa tugmalar orqali: `/start` → til → "Do'konni ulash" → "📦 Nakladnoylar" → do'kon → nakladnoy → kunlar (kalendar) → rejim.

Pastki menyu: 📦 Nakladnoylar · 📋 Kuzatuvlarim · 🏪 Do'konlarim · ⚙️ Sozlamalar · ❓ Yordam.

## Xodim usuli

Mijoz parol bermaydi. U bot raqamini Uzum'da do'koniga xodim (Menejer) qilib qo'shadi.

1. Admin `/service` bilan xizmat akkauntini sozlaydi (raqam, login, parol). U `accounts` da `tg_id = 0`.
2. Mijoz do'kon ID'sini yuboradi, bot do'kon xizmat akkauntiga ko'rinishini tekshiradi.
3. Do'konni hali hech kim ulamagan bo'lsa yoki shu odam oldin ulagan bo'lsa, tasdiqsiz ulanadi. Boshqa Telegram foydalanuvchisi ulagan bo'lsa, egalik so'raladi: oxirgi 3 ta nakladnoydan birining raqami va summasi. Kuniga odamga 10 ta, do'konga 20 ta xato.
4. Har 5 daqiqada xodim huquqi olib tashlangan do'konlar uziladi.

`ADMIN_IDS` ni `.env` da aniq yozing: u bo'sh bo'lsa, admin faqat `ALLOWED_USERS` da bitta ID bo'lganda aniqlanadi.

Avval parol bilan ulangan akkauntlar ishlayveradi. Do'kon xodim usulida qayta ulansa, kuzatuvlari xizmat akkauntiga o'tadi va eski token o'chadi.

Tillar: `i18n.py` (uz, ru). Yangi til: `LANGS` ga va har bir matnga qo'shiladi.

## Admin paneli (admin.py)

`/admin` (faqat `ADMIN_IDS`): foydalanuvchilar va qidiruv, bonus berish yoki qaytarib olish, tushum va foyda, xarajatlar, oxirgi pul amallari, log va xatolar.

- Foyda = tushum - kiritilgan xarajat. Tushum - to'langan buyurtmalar, adminlarniki hisoblanmaydi. Bonus balansga qo'shiladi, lekin tushum emas.
- Bonus `bonuses` jadvalida, bitta tasdiq xabari bir marta yoziladi. Balans yetsa, `unpaid` kuzatuvlar yoqiladi.
- Olib berilganlar (`bookings`): qachon, kimga, do'kon, nakladnoy, ta'minlash vaqti, yechilgan summa va tekshirilgani. Adminlarning tekin band qilishlari ham yoziladi. Jadvaldan oldingilar bir marta ko'chiriladi, olingan payti noma'lum bo'lishi mumkin.
- Foydalanuvchi ismi va username `users` da, u botga yozganda yangilanadi. Bot yonganda ismi yo'qlar Telegram'dan olinadi; topilmasa, "Nomsiz …1234" (ID oxiri).
- Sayt (`web.py`): `.env` da `ADMIN_URL` bo'lsa, bot ichida `127.0.0.1:8080` da yonadi, internetga Caddy chiqaradi (`deploy/setup-web.sh`). Parol yo'q: `/admin` → "Saytni ochish" bir martalik havola beradi (5 daqiqa), sessiya 12 soat yoki bot qayta yonguncha.
- Log fayli: baza yonidagi `bot.log` (1 MB, 3 ta eski nusxa). Panelda bot tokeni yashiriladi.

Texnik buyruqlar (menyuda ko'rinmaydi): `/check <invoice_id>`, `/debug_invoices`, `/debug_shops`, `/cancel`.

## Test

`.venv\Scripts\python tests\test_flow.py` - soxta Telegram va Uzum bilan, haqiqiy akkauntga so'rov yubormaydi.

## Uzum API (2026-11-22 holatiga)

- `POST /api/oauth/token` - `grant_type=password` / `grant_type=refresh_token`, Basic client header bilan
- `POST /api/seller/shop/{shop}/v2/invoice/time-slot/get` - `{invoiceIds, poolSource, timeFrom}`
- `POST /api/seller/shop/{shop}/v2/invoice/time-slot/set` - `{timeFrom, invoiceIds, stockId, poolSource}`
- `GET /api/seller/shop/{shop}/invoice` - nakladnoylar ro'yxati
- `GET /api/seller/shop/` - akkauntga ko'rinadigan do'konlar

## Sinovdan o'tgan (2026-11-22)

- Email + parol bilan login (`UZUM_OAUTH_BASIC` standart qiymati ishladi).
- `time-slot/get`: `timeFrom` hozirgi vaqt + 1 soat bo'lishi shart, aks holda `validation-failed-001`.
- `/invoice` ro'yxati: massiv; `invoiceNumber` saytdagidan bitta raqam uzunroq; `stock.id`, `invoiceStatus.value`.
- `time-slot/set` bilan band qilish: Uzum panelida sana o'zgardi.

## Hali tasdiqlanmagan

- Menejer roli bilan `time-slot/set` (kalendar ochilishi ko'rilgan, band qilish sinalmagan).
- Xodim olib tashlangan do'kon `GET /seller/shop/` ro'yxatidan yo'qolishi.
- SMS tasdiqlash so'raladigan akkauntlar.
- Refresh token qancha yashashi (24 soat kuzatish kerak).
- `remainingAmountOfUpdates` - vaqtni o'zgartirish limiti bo'lishi mumkin.


## To'lov (billing.py)

- `.env` da `PRICE_BOOKING` va `PAY_CARD` to'ldirilmaguncha bot bepul ishlaydi. Adminlar uchun doim bepul.
- Kuzatuv (ikkala rejim) uchun balans kamida bitta band qilishga yetishi kerak. Yetmasa, kuzatuv `unpaid` bo'lib to'xtaydi va to'lovdan keyin o'zi yoqiladi.
- Bot bir marta band qiladi va kuzatuvni yakunlaydi, oldinroq kun chiqsa ham almashtirmaydi. Har band qilish uchun, faqat u Uzum'da tekshirilgandan keyin yechiladi. Shu nakladnoyni qayta kuzatib, yana band qilinsa, yana yechiladi. Xatoda pul qaytadi.
- Summa mijoz tanlagan yoki yozganning o'zi (20 000, 30 000, 40 000, 50 000 yoki boshqa). `PAY_CARD` da bir nechta karta bo'lsa (vergul bilan), ular navbat bilan beriladi. Bitta karta va summani 20 daqiqa davomida faqat bitta mijoz kutadi. Hamma karta band bo'lsa, kutish yoki boshqa summa taklif qilinadi. To'lov karta oxirgi 4 raqami va summa bo'yicha taniladi. 20 daqiqadan kech tushgan pulni admin tasdiqlaydi.
- `payments.py` `PAY_BOT` (standart: `@HUMOcardbot`) xabarlarini o'qiydi, `billing.match_incoming` pulni buyurtmaga bog'laydi. Kutilayotgan buyurtma bo'lsa 10 soniyada, bo'lmasa 60 soniyada bir tekshiradi. Bot o'chiq paytdagi tushumlar ham topiladi.
- Faqat bitta `+` summali, karta oxirgi 4 raqami mos va qaytarish/bekor so'zlari yo'q xabar hisoblanadi. Qolganini admin tasdiqlaydi.
- Sozlash: `.env` da `PRICE_BOOKING`, `PAY_CARD`, `TG_API_ID`, `TG_API_HASH`; keyin `.venv\Scripts\python payment_login.py`; keyin botni qayta yoqish. Chiqishda `[TUSHUM TANILDI]` bo'lishi shart.
- Sessiya fayli (`%LOCALAPPDATA%\uzum-slot-bot\pay.session`) Telegram akkauntga to'liq kirish beradi: alohida akkaunt ishlating, faylni hech kimga bermang.
- 2026-11-24: bitta haqiqiy `@HUMOcardbot` tushum xabari to'g'ri tanildi. Buyurtma bilan to'liq to'lov hali sinalmagan.
