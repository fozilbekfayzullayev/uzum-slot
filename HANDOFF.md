# Uzum slot bot: boshqa kompyuterda vaqtincha ishga tushirish

Bu fayl shu kompyuterdagi Claude Code uchun. Vazifa: botni shu kompyuterda (Windows) ishga tushirish va server tayyor bo'lguncha ishlatib turish. Kodni o'zgartirish vazifaga kirmaydi.

## Vaziyat

- Telegram bot (Python, aiogram) Uzum seller panelida ta'minot vaqtini kuzatadi va band qiladi. Mijozlar pul to'laydi, shuning uchun bazani yo'qotish yoki ikki nusxa ishlatish zarar keltiradi.
- Bot oldin egasining kompyuterida ishlagan, 2026-11-24 kechqurun u yerda o'chirilgan holatda edi. Eskiz VPS buyurtma qilingan va to'langan, hali berilmagan. Server tayyor bo'lgach, bot u yerga ko'chadi.
- AWS Sydney sinab ko'rilgan: Uzum u yerdan Cloudflare tekshiruvini (403) qaytargan.
- Batafsil: `README.md`. Serverga ko'chirish skriptlari `deploy/` da. Ularni bu kompyuterda ishlatmang.

## Qoidalar

1. **Bir vaqtda faqat bitta nusxa ishlaydi.** Ikki nusxa bitta vaqtni ikki marta band qilishi va Telegram'da to'qnashishi mumkin. Boshlashdan oldin foydalanuvchidan so'rang: "Bot egasining kompyuterida o'chiqmi?" Aniq "ha" bo'lmasa, yoqmang.
2. `.env` va `data.db` mazmunini chatga, logga yoki tashqi xizmatga chiqarmang. Ularda bot tokeni, karta raqamlari va mijozlarning Uzum tokenlari bor. Tekshirish kerak bo'lsa, faqat "bor/yo'q" va sonlarni ko'rsating.
3. `ENCRYPTION_KEY` ni o'zgartirmang. U o'zgarsa, ulangan do'konlar ochilmay qoladi.
4. `.env` ni qaytadan yaratmang, `data.db` ni o'chirmang va ustidan yozmang.
5. `pay.session` bu kompyuterga berilmaydi: u Telegram akkauntga to'liq kirish beradi. `payment_login.py` ni ham ishga tushirmang. Sessiyasiz bot ishlaydi, lekin to'lovlarni avtomatik tasdiqlamaydi: admin Telegram'da qo'lda tasdiqlaydi.
6. Uzum 401 o'rniga 403 qaytarsa, chetlab o'tmang (proxy va h.k.). To'xtab, foydalanuvchiga ayting.

## Kerakli fayllar

Loyiha papkasi OneDrive, Google Drive yoki boshqa sinxronlanadigan papkada turmasin (masalan, `C:\uzum-slot-bot`). Papkada bo'lishi kerak:

- kod (arxivdan)
- `.env` va `data.db` (egasi alohida beradi)

`data.db-journal` fayli bo'lsa, yoqmang va foydalanuvchiga ayting: nusxa bot ishlab turganda olingan bo'lishi mumkin.

## Qadamlar (PowerShell, loyiha papkasida)

1. Python 3.12 borligini tekshiring. Bo'lmasa, foydalanuvchidan ruxsat so'rab o'rnating. Boshqa versiya kutubxonalar bilan sinalmagan.

   ```powershell
   python --version
   ```

2. Muhit va kutubxonalar:

   ```powershell
   python -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   ```

3. Testlar. Oxirida `OK: 3992 tekshiruv` chiqishi kerak. Haqiqiy akkauntga so'rov yubormaydi.

   ```powershell
   .venv\Scripts\python tests\test_flow.py
   ```

4. Uzum shu internetdan ochilishi. `401` kutiladi.

   ```powershell
   curl.exe -s -m 20 -o NUL -w "%{http_code}`n" https://api-seller.uzum.uz/api/seller/shop/
   ```

5. Baza butunligi va sonlari. Buyruq faqat o'qiydi. 2026-11-24 21:15 da: users 4, shops 3, accounts 2, tasks 10, orders 4. Sonlar kam bo'lsa, yoqmang va foydalanuvchiga ayting.

   ```powershell
   .venv\Scripts\python -c "import sqlite3; c=sqlite3.connect('file:data.db?mode=ro',uri=True); print(c.execute('pragma integrity_check').fetchone()); [print(t, c.execute('select count(*) from '+t).fetchone()[0]) for t in ('users','shops','accounts','tasks','orders')]"
   ```

6. Zaxira nusxa:

   ```powershell
   Copy-Item data.db ("data.backup-" + (Get-Date -Format yyyyMMdd-HHmmss) + ".db")
   ```

7. Bu kompyuterda bot ishlamayotganini tekshiring. Natija bo'sh bo'lishi kerak.

   ```powershell
   Get-CimInstance Win32_Process -Filter "Name like 'py%'" | Where-Object { $_.CommandLine -match 'bot\.py' } | Select-Object ProcessId, CommandLine
   ```

8. Egasining kompyuterida bot o'chiqligini foydalanuvchidan yana bir marta tasdiqlating, keyin yoqing. Jarayon Claude yopilganda ham ishlab turadi.

   ```powershell
   $dir = (Get-Location).Path
   $logDir = "$env:LOCALAPPDATA\uzum-slot-bot"; New-Item -ItemType Directory -Force $logDir | Out-Null
   $log = "$logDir\bot-" + (Get-Date -Format yyyyMMdd-HHmmss) + ".log"
   $cmd = "cmd.exe /c `"`"$dir\.venv\Scripts\python.exe`" bot.py >> `"$log`" 2>&1`""
   Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $cmd; CurrentDirectory = $dir }
   $log
   ```

9. 20 soniyadan keyin logni tekshiring. `Run polling for bot` qatori bo'lishi kerak. 7-qadam buyrug'i bir nechta jarayon ko'rsatishi mumkin (cmd va venv ikki python): bu bitta bot.

   ```powershell
   Get-Content $log -Tail 20
   ```

   - `Conflict` yoki `terminated by other getUpdates`: boshqa joyda nusxa ishlayapti. Darhol to'xtating va foydalanuvchiga ayting.
   - `429` / `flood limit`: qayta-qayta yoqmang, bot o'zi kutadi.

10. Foydalanuvchidan Telegram'da botga `/start` yuborib, javob kelishini tekshirishni so'rang.
11. Kompyuter uxlamasligi kerak: foydalanuvchi **Sozlamalar → Tizim → Quvvat → Uyqu: Hech qachon** ni qo'ysin. Kompyuter qayta yonsa, bot o'zi yonmaydi: 7-9-qadamlarni takrorlang.

## To'xtatish

Jarayonlarni ro'yxatlang va foydalanuvchiga ko'rsating, keyin faqat shu loyihaning `bot.py` jarayonlarini to'xtating:

```powershell
$p = Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^(cmd|python)' -and $_.CommandLine -match 'bot\.py' }
$p | Select-Object ProcessId, Name, CommandLine
$p | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
```

## Serverga ko'chirishdan oldin

Yangi mijozlar va to'lovlar faqat shu kompyuterdagi `data.db` da bo'ladi. Egasidagi nusxa eskiradi.

1. Egasi "server tayyor" deganda botni to'xtating va jarayon qolmaganini tekshiring.
2. `data.db-journal` yo'qligini tekshiring va 5-qadamdagi sonlarni yozib oling.
3. `data.db` ni egasiga xavfsiz yo'l bilan qaytaring va sonlarni ham ayting. Shundan keyin botni bu yerda yoqmang.
4. Egasi server ishlaganini tasdiqlagach, foydalanuvchidan so'rab, bu kompyuterdagi `.env`, `data.db` va zaxira nusxalarni o'chiring.
