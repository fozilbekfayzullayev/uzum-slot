"""Bot matnlari. Har bir kalit barcha tillarda bo'lishi shart (tests/test_flow.py tekshiradi)."""
LANGS = {"uz": "🇺🇿 O'zbekcha", "ru": "🇷🇺 Русский"}
DEFAULT_LANG = "uz"

TEXTS = {
    # --- menyu ---
    "menu_invoices": {"uz": "📦 Nakladnoylar", "ru": "📦 Накладные"},
    "menu_tasks": {"uz": "📋 Kuzatuvlarim", "ru": "📋 Мои отслеживания"},
    "menu_shops": {"uz": "🏪 Do'konlarim", "ru": "🏪 Мои магазины"},
    "menu_settings": {"uz": "⚙️ Sozlamalar", "ru": "⚙️ Настройки"},
    "menu_balance": {"uz": "💳 Balans", "ru": "💳 Баланс"},
    "menu_help": {"uz": "❓ Yordam", "ru": "❓ Помощь"},
    "cmd_start": {"uz": "Bosh menyu", "ru": "Главное меню"},

    # --- umumiy ---
    "choose_lang": {"uz": "Tilni tanlang:", "ru": "Выберите язык:"},
    "lang_saved": {"uz": "✅ Til: o'zbekcha", "ru": "✅ Язык: русский"},
    "cancel": {"uz": "❌ Bekor qilish", "ru": "❌ Отмена"},
    "cancelled": {"uz": "Bekor qilindi.", "ru": "Отменено."},
    "back": {"uz": "⬅️ Orqaga", "ru": "⬅️ Назад"},
    "no": {"uz": "Yo'q", "ru": "Нет"},
    "use_menu": {"uz": "Quyidagi menyudan tanlang 👇", "ru": "Выберите в меню ниже 👇"},
    "closed": {"uz": "Bot hozircha yopiq test rejimida.", "ru": "Бот пока в закрытом тестировании."},
    "stale": {"uz": "Bu tugma eskirgan. Nakladnoyni qayta tanlang.",
              "ru": "Эта кнопка устарела. Выберите накладную заново."},
    "err_auth": {"uz": "🔒 Uzum akkauntingiz bilan aloqa uzildi. Iltimos, qayta ulang.",
                 "ru": "🔒 Связь с аккаунтом Uzum потеряна. Подключите его заново."},
    "err_uzum": {"uz": "⚠️ Uzum xato qaytardi:\n<code>{err}</code>", "ru": "⚠️ Uzum вернул ошибку:\n<code>{err}</code>"},
    "err_unavailable": {"uz": "⏳ Uzum hozir javob bermayapti. Birozdan keyin qayta urinib ko'ring.",
                        "ru": "⏳ Uzum сейчас не отвечает. Попробуйте чуть позже."},
    "err_rate": {"uz": "⏳ Uzum so'rovlarni vaqtincha chekladi. 5 daqiqadan keyin urinib ko'ring.",
                 "ru": "⏳ Uzum временно ограничил запросы. Попробуйте через 5 минут."},
    "err_other": {"uz": "⚠️ Kutilmagan xato. Birozdan keyin qayta urinib ko'ring.",
                  "ru": "⚠️ Непредвиденная ошибка. Попробуйте чуть позже."},

    # --- start / yordam ---
    "welcome": {
        "uz": "👋 <b>Assalomu alaykum!</b>\n\n"
              "Bu bot Uzum'da nakladnoy uchun <b>eng yaqin ta'minlash vaqtini</b> topib beradi.\n\n"
              "Uzum ko'pincha uzoq sanani ko'rsatadi. Kimdir bekor qilsa, yaqin kunlar bo'shaydi va tez band bo'lib "
              "ketadi. Bot bo'sh vaqtlarni taxminan har daqiqada tekshiradi va:\n"
              "🔔 sizga xabar beradi, yoki\n"
              "⚡ o'zi band qiladi.\n\n"
              "🔒 Parol kerak emas. Bir nechta do'konni ulash mumkin.",
        "ru": "👋 <b>Здравствуйте!</b>\n\n"
              "Бот находит <b>ближайшее время поставки</b> для ваших накладных в Uzum.\n\n"
              "Uzum часто показывает далёкую дату. Когда кто-то отменяет поставку, ближние дни освобождаются и быстро "
              "разбираются. Бот проверяет свободное время примерно раз в минуту и:\n"
              "🔔 сообщает вам, или\n"
              "⚡ бронирует сам.\n\n"
              "🔒 Пароль не нужен. Можно подключить несколько магазинов."},
    "start_connect": {"uz": "Boshlash uchun do'koningizni ulang 👇",
                      "ru": "Для начала подключите магазин 👇"},
    "start_ready": {"uz": "Ulangan do'konlar: {n}. Boshlash uchun <b>📦 Nakladnoylar</b> ni bosing.",
                    "ru": "Подключено магазинов: {n}. Чтобы начать, нажмите <b>📦 Накладные</b>."},
    "help": {
        "uz": "❓ <b>Qanday ishlaydi</b>\n\n"
              "1. <b>Do'konni ulang.</b> Bot raqamini Uzum'da xodim qilib qo'shasiz, parol kerak emas.\n"
              "2. <b>📦 Nakladnoylar</b> dan do'kon va nakladnoyni tanlang.\n"
              "3. Yetkazib berish kunlarini va rejimni tanlang.\n"
              "4. Mos vaqt chiqsa, bot xabar beradi yoki o'zi band qiladi.\n\n"
              "<b>⚡ O'zi band qilsin</b> rejimida bot tanlangan kunlardagi eng yaqin bo'sh vaqtni bir marta oladi va kuzatuvni "
              "yakunlaydi. Keyin oldinroq kun chiqsa ham, almashtirmaydi.\n\n"
              "<b>O'zgartirish limiti.</b> Uzum har nakladnoy uchun vaqtni o'zgartirish sonini cheklaydi. "
              "Vaqtni almashtirishda bot {keep} ta imkoniyatni sizga qoldiradi.\n\n"
              "<b>Yangi do'kon.</b> 🏪 Do'konlarim → ➕ Do'kon qo'shish.\n\n"
              "<b>Xavfsizlik.</b> Bot parolingizni so'ramaydi. Menejer roli mablag' chiqara olmaydi, lekin do'konning boshqa "
              "bo'limlarini boshqara oladi; bot undan faqat nakladnoylar va ta'minlash vaqti uchun foydalanadi. "
              "Uzish: Uzum'da Xodimlar bo'limidan bot raqamini o'chiring.",
        "ru": "❓ <b>Как это работает</b>\n\n"
              "1. <b>Подключите магазин.</b> Добавьте номер бота сотрудником в Uzum, пароль не нужен.\n"
              "2. В <b>📦 Накладные</b> выберите магазин и накладную.\n"
              "3. Выберите дни поставки и режим.\n"
              "4. Когда появится подходящее время, бот сообщит или забронирует сам.\n\n"
              "В режиме <b>⚡ Бронировать самому</b> бот один раз берёт ближайшее свободное время в выбранные дни и завершает "
              "отслеживание. Если потом появится более ранний день, он не меняет.\n\n"
              "<b>Лимит изменений.</b> Uzum ограничивает число изменений времени для каждой накладной. "
              "При переносе бот оставляет вам изменений: {keep}.\n\n"
              "<b>Новый магазин.</b> 🏪 Мои магазины → ➕ Добавить магазин.\n\n"
              "<b>Безопасность.</b> Бот не спрашивает пароль. Роль «Менеджер» не может выводить деньги, но управляет "
              "остальными разделами магазина; бот использует её только для накладных и времени поставки. "
              "Отключение: удалите номер бота в разделе «Сотрудники» в Uzum."},

    # --- login ---
    "connect": {"uz": "🔗 Do'konni ulash", "ru": "🔗 Подключить магазин"},
    "emp_off": {"uz": "Do'kon ulash hozircha sozlanmagan. Keyinroq urinib ko'ring.",
                "ru": "Подключение магазинов пока не настроено. Попробуйте позже."},
    "emp_1": {
        "uz": "🔗 <b>Do'konni ulash - 1/2</b>\n\n"
              "Bot parolingizni so'ramaydi. Uning raqamini do'koningizga xodim qilib qo'shasiz:\n\n"
              "1. seller.uzum.uz → <b>Xodimlar</b> → <b>Xodimni qo'shish</b>\n"
              "2. Telefon raqami: <code>{phone}</code>\n"
              "3. Rol: <b>Менеджер</b>\n"
              "4. Do'konlarga kirish: faqat kerakli do'kon\n"
              "5. <b>Tayyor</b>\n\n"
              "ℹ️ Menejer pul chiqara olmaydi, lekin do'konning boshqa bo'limlarini boshqara oladi. Bot undan faqat "
              "nakladnoylar va ta'minlash vaqti uchun foydalanadi. Xodimni istalgan vaqtda o'chirishingiz mumkin.",
        "ru": "🔗 <b>Подключение магазина - 1/2</b>\n\n"
              "Бот не спрашивает пароль. Добавьте его номер сотрудником магазина:\n\n"
              "1. seller.uzum.uz → <b>Сотрудники</b> → <b>Добавить сотрудника</b>\n"
              "2. Номер телефона: <code>{phone}</code>\n"
              "3. Роль: <b>Менеджер</b>\n"
              "4. Доступ к магазинам: только нужный магазин\n"
              "5. <b>Готово</b>\n\n"
              "ℹ️ Менеджер не может выводить деньги, но управляет остальными разделами магазина. Бот использует доступ "
              "только для накладных и времени поставки. Сотрудника можно удалить в любой момент."},
    "emp_done": {"uz": "✅ Qo'shdim", "ru": "✅ Добавил(а)"},
    "emp_2": {
        "uz": "🔗 <b>Do'konni ulash - 2/2</b>\n\nseller.uzum.uz da do'koningizni oching va manzil satriga qarang:\n"
              "<code>seller.uzum.uz/seller/58006/...</code>\n\n/seller/ dan keyingi raqamni yuboring.",
        "ru": "🔗 <b>Подключение магазина - 2/2</b>\n\nОткройте магазин на seller.uzum.uz и посмотрите на адресную "
              "строку:\n<code>seller.uzum.uz/seller/58006/...</code>\n\nОтправьте число после /seller/."},
    "emp_not_visible": {
        "uz": "❌ Bot bu do'konni ko'rmayapti. Xodim qo'shilganini, rol va do'kon to'g'ri tanlanganini, raqamni "
              "tekshiring. Bir daqiqadan keyin do'kon ID'sini qayta yuboring.",
        "ru": "❌ Бот не видит этот магазин. Проверьте, что сотрудник добавлен, роль и магазин выбраны верно, и номер "
              "без ошибки. Через минуту отправьте ID магазина ещё раз."},
    "emp_no_invoices": {
        "uz": "Do'konda nakladnoy yo'q, shuning uchun egalikni tekshirib bo'lmaydi. Uzum'da nakladnoy yarating va "
              "do'kon ID'sini qayta yuboring.",
        "ru": "В магазине нет накладных, поэтому проверить владельца нельзя. Создайте накладную в Uzum и отправьте ID "
              "магазина ещё раз."},
    "emp_3": {
        "uz": "🔐 <b>Bu do'kon boshqa Telegram akkauntida ulangan</b>\n\nSizniki ekanini tasdiqlang: <b>Ta'minlashlar</b> "
              "sahifasida <b>eng yuqoridagi</b> nakladnoyning raqami va tovarlar qiymatini yuboring, orasida bo'sh joy "
              "bilan.\nMasalan: <code>110001234567 150000</code>\n\nBoshqa akkaunt sizniki bo'lsa, do'konni o'sha yerda "
              "botdan olib tashlang, keyin ID'ni bu yerga qayta yuboring.",
        "ru": "🔐 <b>Этот магазин подключён в другом аккаунте Telegram</b>\n\nПодтвердите, что он ваш: на странице "
              "<b>Поставки</b> возьмите <b>самую верхнюю</b> накладную и отправьте её номер и стоимость товаров через "
              "пробел.\nНапример: <code>110001234567 150000</code>\n\nЕсли другой аккаунт ваш, уберите там магазин из бота "
              "и отправьте ID здесь ещё раз."},
    "emp_bad": {"uz": "❌ Mos kelmadi. Eng yuqoridagi nakladnoy raqami va qiymatini tekshirib, qayta yuboring.",
                "ru": "❌ Не совпало. Проверьте номер и стоимость самой верхней накладной и отправьте снова."},
    "emp_limit": {"uz": "⛔ Urinishlar juda ko'p. 24 soatdan keyin urinib ko'ring.",
                  "ru": "⛔ Слишком много попыток. Попробуйте через 24 часа."},
    "emp_label": {"uz": "xodim orqali", "ru": "через сотрудника"},
    "emp_remove_hint": {"uz": "\n\nKirish huquqini to'liq olib tashlash uchun Uzum → Xodimlar dan bot raqamini o'chiring.",
                        "ru": "\n\nЧтобы полностью закрыть доступ, удалите номер бота в Uzum → Сотрудники."},
    "emp_other_user": {
        "uz": "⚠️ <b>{shop}</b> do'konini yana bir Telegram foydalanuvchisi uladi. Bu siz bilgan odam bo'lmasa, "
              "Uzum → Xodimlar dan bot raqamini o'chiring.",
        "ru": "⚠️ Магазин <b>{shop}</b> подключил ещё один пользователь Telegram. Если вы его не знаете, удалите номер "
              "бота в Uzum → Сотрудники."},
    "w_shop_lost": {
        "uz": "🔒 <b>{shop}</b>: bot do'konni ko'rmayapti, xodim huquqi olib tashlanganga o'xshaydi. Kuzatuvlar to'xtab "
              "turibdi. Do'konni qayta ulasangiz, ular o'zi yoqiladi.",
        "ru": "🔒 <b>{shop}</b>: бот не видит магазин, похоже, доступ сотрудника удалён. Отслеживания приостановлены и "
              "возобновятся после повторного подключения."},
    "w_rate_safe": {"uz": "⚠️ Admin: Uzum 429 (juda ko'p so'rov) qaytardi. Bot 5 daqiqa to'xtadi, keyin 1 soat sekin ishlaydi, "
                         "so'ng xavfsiz tezlikda qoladi: akkauntdan {gap} soniyada bitta so'rov. O'zi qayta tezlashmaydi.\n\n"
                         "Tezkor rejimni qaytarish: /fast",
                   "ru": "⚠️ Админ: Uzum вернул 429 (слишком много запросов). Бот остановился на 5 минут, затем час работает медленно, "
                         "после чего остаётся на безопасной скорости: с аккаунта запрос раз в {gap} секунд. Сам не ускорится.\n\n"
                         "Вернуть быстрый режим: /fast"},
    "ap_fast_on": {"uz": "✅ Tezkor rejim qaytarildi: har kuzatuv {every} soniyadan, akkauntdan {gap} soniyada bitta so'rov.",
                   "ru": "✅ Быстрый режим возвращён: каждая проверка от {every} секунд, с аккаунта запрос раз в {gap} секунд."},
    "ap_fast_already": {"uz": "Bot tezkor rejimda: har kuzatuv {every} soniyadan, akkauntdan {gap} soniyada bitta so'rov.",
                        "ru": "Бот в быстром режиме: каждая проверка от {every} секунд, с аккаунта запрос раз в {gap} секунд."},
    "w_service_lost": {"uz": "🚨 Admin: xizmat akkaunti uzildi, uning do'konlari tekshirilmayapti. /service bilan qayta ulang.",
                       "ru": "🚨 Админ: сервисный аккаунт отключён, его магазины не проверяются. Подключите через /service."},

    # --- admin ---
    "svc_phone": {"uz": "🛠 <b>Xizmat akkaunti - 1/3</b>\n\nMijozlar xodim qilib qo'shadigan telefon raqam:",
                  "ru": "🛠 <b>Сервисный аккаунт - 1/3</b>\n\nНомер, который клиенты добавят сотрудником:"},
    "svc_phone_bad": {"uz": "Raqamni <code>+998901234567</code> ko'rinishida yuboring.",
                      "ru": "Отправьте номер в виде <code>+998901234567</code>."},
    "svc_login": {"uz": "🛠 <b>2/3</b>\n\nShu akkauntning Uzum logini (telefon yoki email):",
                  "ru": "🛠 <b>2/3</b>\n\nЛогин этого аккаунта в Uzum (телефон или email):"},
    "svc_pass": {"uz": "🛠 <b>3/3</b>\n\nParol. Bot uni saqlamaydi va xabaringizni chatdan o'chiradi.",
                 "ru": "🛠 <b>3/3</b>\n\nПароль. Бот его не хранит и удаляет сообщение из чата."},
    "svc_ok": {"uz": "✅ Xizmat akkaunti ulandi. Ko'rinadigan do'konlar: {n}", "ru": "✅ Сервисный аккаунт подключён. Видно магазинов: {n}"},
    "pw_not_deleted": {"uz": "⚠️ Parolli xabarni o'chira olmadim. Iltimos, uni o'zingiz o'chiring.",
                       "ru": "⚠️ Не удалось удалить сообщение с паролем. Удалите его, пожалуйста, сами."},
    "login_wait": {"uz": "⏳ Uzum'ga kirilmoqda...", "ru": "⏳ Вход в Uzum..."},
    "login_bad": {"uz": "❌ Kirib bo'lmadi. Login yoki parol noto'g'ri, yoki Uzum qo'shimcha tasdiqlash so'ragan.\n\n"
                        "Telefon raqam yoki emailni qaytadan yuboring:",
                  "ru": "❌ Войти не удалось. Неверный логин или пароль, либо Uzum запросил дополнительное "
                        "подтверждение.\n\nОтправьте номер телефона или email ещё раз:"},
    "tasks_resumed": {"uz": "▶️ Kutib turgan {n} ta kuzatuv qayta yoqildi.",
                      "ru": "▶️ Возобновлено отслеживаний, остановленных из-за потери связи: {n}."},

    # --- do'konlar ---
    "shops_title": {"uz": "🏪 <b>Do'konlarim</b>\n\nBoshqarish uchun do'konni tanlang.",
                    "ru": "🏪 <b>Мои магазины</b>\n\nВыберите магазин для управления."},
    "shops_empty": {"uz": "🏪 Hali do'kon qo'shilmagan.", "ru": "🏪 Магазины пока не добавлены."},
    "shop_add": {"uz": "➕ Do'kon qo'shish", "ru": "➕ Добавить магазин"},
    "shop_card": {"uz": "🏪 <b>{title}</b>\nID: <code>{id}</code>\nAkkaunt: {label}\nFaol kuzatuvlar: {n}",
                  "ru": "🏪 <b>{title}</b>\nID: <code>{id}</code>\nАккаунт: {label}\nАктивных отслеживаний: {n}"},
    "shop_invoices": {"uz": "📦 Nakladnoylarini ko'rish", "ru": "📦 Показать накладные"},
    "shop_remove": {"uz": "🗑 Botdan olib tashlash", "ru": "🗑 Убрать из бота"},
    "shop_remove_q": {
        "uz": "🗑 <b>{title}</b> botdan olib tashlansinmi?\n\nUning faol kuzatuvlari ({n} ta) to'xtatiladi. "
              "Uzum'dagi do'kon va band qilingan vaqtlar o'zgarmaydi.",
        "ru": "🗑 Убрать <b>{title}</b> из бота?\n\nЕго активные отслеживания ({n}) остановятся. "
              "Магазин и брони в Uzum не изменятся."},
    "shop_remove_yes": {"uz": "Ha, olib tashlash", "ru": "Да, убрать"},
    "shop_removed": {"uz": "✅ Do'kon botdan olib tashlandi.", "ru": "✅ Магазин убран из бота."},
    "shop_id_digits": {"uz": "Faqat raqam yuboring, masalan <code>58006</code>.",
                       "ru": "Отправьте только число, например <code>58006</code>."},
    "shop_added": {"uz": "✅ Do'kon qo'shildi: <b>{title}</b>", "ru": "✅ Магазин добавлен: <b>{title}</b>"},

    # --- sozlamalar ---
    "settings": {"uz": "⚙️ <b>Sozlamalar</b>\n\nTil: {lang}\nUlangan do'konlar: {n}",
                 "ru": "⚙️ <b>Настройки</b>\n\nЯзык: {lang}\nПодключено магазинов: {n}"},
    "set_lang": {"uz": "🌐 Tilni o'zgartirish", "ru": "🌐 Сменить язык"},
    "set_acc": {"uz": "👤 Akkauntlar", "ru": "👤 Аккаунты"},
    "acc_title": {"uz": "👤 <b>Uzum akkauntlari</b>", "ru": "👤 <b>Аккаунты Uzum</b>"},
    "acc_card": {"uz": "👤 <b>{label}</b>\n\nDo'konlar:\n{list}", "ru": "👤 <b>{label}</b>\n\nМагазины:\n{list}"},
    "acc_logout": {"uz": "🚪 Akkauntni uzish", "ru": "🚪 Отключить аккаунт"},
    "acc_logout_q": {
        "uz": "🚪 <b>{label}</b> uzilsinmi?\n\nKirish kaliti o'chiriladi, shu akkauntdagi do'konlar botdan olib "
              "tashlanadi va kuzatuvlar to'xtaydi. Uzum'dagi band qilingan vaqtlar o'zgarmaydi.",
        "ru": "🚪 Отключить <b>{label}</b>?\n\nКлюч доступа будет удалён, магазины этого аккаунта убраны из бота, "
              "отслеживания остановлены. Брони в Uzum не изменятся."},
    "acc_logout_yes": {"uz": "Ha, uzish", "ru": "Да, отключить"},
    "acc_logged_out": {"uz": "✅ Akkaunt uzildi.", "ru": "✅ Аккаунт отключён."},

    # --- nakladnoylar ---
    "pick_shop": {"uz": "🏪 <b>Qaysi do'kon nakladnoylarini ko'rsatay?</b>",
                  "ru": "🏪 <b>Накладные какого магазина показать?</b>"},
    "no_invoices": {
        "uz": "📦 <b>{shop}</b>: \"Yaratilgan\" holatidagi nakladnoy topilmadi.\n\n"
              "Bot hali omborga topshirilmagan nakladnoylar bilan ishlaydi. Avval seller.uzum.uz da nakladnoy yarating.",
        "ru": "📦 <b>{shop}</b>: накладных в статусе «Создана» не найдено.\n\n"
              "Бот работает с накладными, ещё не сданными на склад. Сначала создайте накладную на seller.uzum.uz."},
    "pick_invoice": {
        "uz": "📦 <b>{shop}</b>\n\n<b>Qaysi nakladnoyni kuzatamiz?</b>\n"
              "Har tugmada nakladnoy raqami va hozirgi ta'minlash vaqti ko'rsatilgan.",
        "ru": "📦 <b>{shop}</b>\n\n<b>Какую накладную отслеживать?</b>\n"
              "На кнопке указаны номер накладной и текущее время поставки."},
    "no_slot": {"uz": "vaqt tanlanmagan", "ru": "время не выбрано"},
    "invoice_gone": {"uz": "Nakladnoy topilmadi. Ro'yxatni qayta oching.",
                     "ru": "Накладная не найдена. Откройте список заново."},
    "ask_days": {
        "uz": "🏪 {shop}\n📦 <b>Nakladnoy №{num}</b>\nHozirgi vaqt: <b>{cur}</b>\n\n"
              "<b>Yetkazib berish kunlarini tanlang</b> (bir nechta bo'lishi mumkin).\n"
              "Bot faqat shu kunlardagi bo'sh vaqtni oladi. Hozirgi vaqt bu kunlarga kirmasa, u kechroq kunga ham "
              "ko'chishi mumkin.",
        "ru": "🏪 {shop}\n📦 <b>Накладная №{num}</b>\nТекущее время: <b>{cur}</b>\n\n"
              "<b>Выберите дни поставки</b> (можно несколько).\n"
              "Бот берёт время только в эти дни. Если текущее время в них не входит, поставка может перейти и на более "
              "поздний день."},
    "weekdays": {"uz": "Du Se Ch Pa Ju Sh Ya", "ru": "Пн Вт Ср Чт Пт Сб Вс"},
    "cal_go": {"uz": "🚀 Qidiruvni boshlash", "ru": "🚀 Начать поиск"},
    "cal_none": {"uz": "Kamida bitta kunni tanlang.", "ru": "Выберите хотя бы один день."},
    "range_before": {"uz": "{d} dan oldingi istalgan vaqt", "ru": "любое время раньше {d}"},
    "range_until": {"uz": "{d} gacha", "ru": "до {d}"},
    "ask_mode": {
        "uz": "📦 Nakladnoy №{num}\nKunlar: <b>{range}</b>\n\n<b>Mos vaqt chiqsa, nima qilay?</b>\n\n"
              "🔔 <b>Faqat xabar bersin</b> - vaqt chiqsa, yozaman. Pul yechilmaydi.\n\n"
              "⚡ <b>O'zi band qilsin</b> - tanlangan kunlardagi eng yaqin bo'sh vaqtni bir marta olaman va kuzatuvni "
              "yakunlayman. Keyin oldinroq kun chiqsa ham, almashtirmayman.",
        "ru": "📦 Накладная №{num}\nДни: <b>{range}</b>\n\n<b>Что делать, когда появится время?</b>\n\n"
              "🔔 <b>Только сообщать</b> - напишу, когда появится время. Деньги не списываются.\n\n"
              "⚡ <b>Бронировать самому</b> - один раз возьму ближайшее свободное время в выбранные дни и завершу "
              "отслеживание. Если потом появится более ранний день, менять не буду."},
    "mode_notify": {"uz": "🔔 Faqat xabar bersin", "ru": "🔔 Только сообщать"},
    "mode_book": {"uz": "⚡ O'zi band qilsin", "ru": "⚡ Бронировать самому"},
    "task_started": {"uz": "✅ <b>Kuzatuv boshlandi</b>", "ru": "✅ <b>Отслеживание запущено</b>"},

    # --- kuzatuvlar ---
    "tasks_none": {"uz": "📋 Faol kuzatuv yo'q.\n\nYangisini boshlash uchun <b>📦 Nakladnoylar</b> ni bosing.",
                   "ru": "📋 Активных отслеживаний нет.\n\nЧтобы начать, нажмите <b>📦 Накладные</b>."},
    "tasks_count": {"uz": "📋 <b>Kuzatuvlar: {n}</b>", "ru": "📋 <b>Отслеживаний: {n}</b>"},
    "task_card": {"uz": "🏪 {shop}\n📦 <b>Nakladnoy №{num}</b>\nHolat: {status}\nRejim: {mode}\nOraliq: {range}",
                  "ru": "🏪 {shop}\n📦 <b>Накладная №{num}</b>\nСтатус: {status}\nРежим: {mode}\nДиапазон: {range}"},
    "task_current": {"uz": "Joriy vaqt: <b>{d}</b>", "ru": "Текущее время: <b>{d}</b>"},
    "st_active": {"uz": "🟢 faol", "ru": "🟢 активно"},
    "st_auth": {"uz": "🔒 akkaunt uzilgan", "ru": "🔒 аккаунт отключён"},
    "st_unpaid": {"uz": "💳 balans yetarli emas", "ru": "💳 недостаточно средств"},
    "st_booked": {"uz": "✅ yakunlangan", "ru": "✅ завершено"},
    "st_stopped": {"uz": "⏹ to'xtatilgan", "ru": "⏹ остановлено"},
    "st_error": {"uz": "⚠️ xato", "ru": "⚠️ ошибка"},
    "btn_stop": {"uz": "⏹ To'xtatish", "ru": "⏹ Остановить"},
    "btn_resume": {"uz": "▶️ Qayta yoqish", "ru": "▶️ Возобновить"},
    "btn_book_now": {"uz": "⚡ Band qilish", "ru": "⚡ Забронировать"},
    "note_stop": {"uz": "⏹ Kuzatuv to'xtatildi.", "ru": "⏹ Отслеживание остановлено."},
    "note_book": {"uz": "⚡ Mos vaqt bo'lsa, o'zim band qilaman. Bir daqiqa ichida tekshiraman.",
                  "ru": "⚡ Забронирую сам, если время ещё свободно. Проверю в течение минуты."},
    "note_resume": {"uz": "▶️ Kuzatuv qayta yoqildi.", "ru": "▶️ Отслеживание возобновлено."},
    "note_notify": {"uz": "🔔 Endi faqat xabar beraman.", "ru": "🔔 Теперь только сообщаю."},

    # --- to'lov ---
    "balance": {
        "uz": "💳 <b>Balans: {bal} so'm</b>\n\nBitta nakladnoyga vaqt band qilish: <b>{price} so'm</b>\n\n"
              "<b>Pul qachon yechiladi?</b>\n"
              "✅ Bot tanlangan kunlardan biriga vaqt olib, Uzum'da tekshirgach\n"
              "❌ Vaqt topilmasa yoki o'zingiz to'xtatsangiz, yechilmaydi\n\n"
              "Kuzatuv uchun balansda kamida {price} so'm bo'lishi kerak.",
        "ru": "💳 <b>Баланс: {bal} сум</b>\n\nБронь времени для одной накладной: <b>{price} сум</b>\n\n"
              "<b>Когда списываются деньги?</b>\n"
              "✅ Когда бот взял время в один из выбранных дней и проверил это в Uzum\n"
              "❌ Если время не нашлось или вы сами остановили, не списываются\n\n"
              "Для отслеживания на балансе должно быть не меньше {price} сум."},
    "balance_sub": {
        "uz": "💳 <b>Balans: {bal} so'm</b>\n📅 Obuna: {sub}\n\n"
              "Oylik obuna: <b>{price} so'm / {days} kun</b>. Shu davrda bot istalgancha nakladnoyga vaqt olib beradi.",
        "ru": "💳 <b>Баланс: {bal} сум</b>\n📅 Подписка: {sub}\n\n"
              "Месячная подписка: <b>{price} сум / {days} дней</b>. В этот период бот берёт время для любого числа накладных."},
    "sub_active": {"uz": "<b>{d} gacha faol</b>", "ru": "<b>активна до {d}</b>"},
    "sub_none": {"uz": "<b>yo'q</b>", "ru": "<b>нет</b>"},
    "btn_sub_on": {"uz": "📅 Obunani yoqish — {sum} so'm", "ru": "📅 Включить подписку — {sum} сум"},
    "btn_sub_extend": {"uz": "📅 Obunani uzaytirish — {sum} so'm", "ru": "📅 Продлить подписку — {sum} сум"},
    "sub_ok": {"uz": "✅ Obuna yoqildi: <b>{d} gacha</b>. Balans: {bal} so'm",
               "ru": "✅ Подписка включена: <b>до {d}</b>. Баланс: {bal} сум"},
    "sub_low": {"uz": "💳 Balansda {bal} so'm. Obuna uchun yana <b>{need} so'm</b> kerak.",
                "ru": "💳 На балансе {bal} сум. Для подписки нужно ещё <b>{need} сум</b>."},
    "btn_pay_need": {"uz": "{sum} so'm to'lash", "ru": "Оплатить {sum} сум"},
    "topup_pick_sub": {"uz": "<b>Qancha to'ldiramiz?</b>\n\nOylik obuna {price} so'm. Ortgan pul balansda qoladi.",
                       "ru": "<b>На сколько пополнить?</b>\n\nМесячная подписка {price} сум. Остаток останется на балансе."},
    "need_sub": {"uz": "📅 <b>Kuzatish uchun obuna kerak:</b> {price} so'm / {days} kun. Balans: {bal} so'm",
                 "ru": "📅 <b>Для отслеживания нужна подписка:</b> {price} сум / {days} дней. Баланс: {bal} сум"},
    "sub_remind": {"uz": "⏰ Obunangiz <b>{d}</b> da tugaydi. Kuzatuvlar to'xtamasligi uchun uzaytiring: "
                         "💳 Balans, keyin 📅 Obunani uzaytirish. Balans: {bal} so'm",
                   "ru": "⏰ Ваша подписка заканчивается <b>{d}</b>. Чтобы отслеживание не остановилось, продлите её: "
                         "💳 Баланс, затем 📅 Продлить подписку. Баланс: {bal} сум"},
    "w_sub_ended": {"uz": "📅 <b>Obuna tugadi.</b> Kuzatuvlaringiz to'xtab turibdi. Obunani yoqsangiz, o'zi davom etadi.",
                    "ru": "📅 <b>Подписка закончилась.</b> Отслеживание приостановлено. Включите подписку, и оно продолжится само."},
    "balance_free": {"uz": "\n\nSiz uchun bepul (admin).", "ru": "\n\nДля вас бесплатно (админ)."},
    "topup": {"uz": "➕ Balansni to'ldirish", "ru": "➕ Пополнить баланс"},
    "topup_pick": {
        "uz": "<b>Qancha to'ldiramiz?</b>\n\nBitta band qilish {price} so'm. Pul vaqt olingandan keyin yechiladi, qolgani "
              "balansda turadi.",
        "ru": "<b>На сколько пополнить?</b>\n\nОдна бронь {price} сум. Деньги списываются после того, как время взято, остаток "
              "остаётся на балансе."},
    "topup_sum": {"uz": "{sum} so'm", "ru": "{sum} сум"},
    "topup_other": {"uz": "Boshqa summa ✍️", "ru": "Другая сумма ✍️"},
    "topup_ask": {"uz": "Summani so'mda yozing: {min} dan {max} gacha. Masalan: <code>25000</code>",
                  "ru": "Напишите сумму в сумах: от {min} до {max}. Например: <code>25000</code>"},
    "order": {
        "uz": "💳 <b>Karta orqali to'lov</b> (buyurtma #{id})\n\nSumma: <b>{sum} so'm</b> — aynan shu summani o'tkazing\n"
              "Karta: <code>{card}</code>\n\n⏳ {min} daqiqa ichida o'tkazing.\n{how}\n"
              "⚠️ Summani o'zgartirmang va shu kartaga o'tkazing, aks holda avtomatik tasdiqlanmaydi.",
        "ru": "💳 <b>Оплата на карту</b> (заказ #{id})\n\nСумма: <b>{sum} сум</b> — переведите ровно эту сумму\n"
              "Карта: <code>{card}</code>\n\n⏳ Переведите в течение {min} минут.\n{how}\n"
              "⚠️ Не меняйте сумму и переводите на эту карту, иначе платёж не подтвердится автоматически."},
    "order_busy": {
        "uz": "⏳ <b>{sum} so'm</b> to'lovini hozir boshqa mijoz qilyapti. {min} daqiqadan keyin qayta urinib ko'ring yoki "
              "boshqa summani tanlang. Iltimos, hozir pul o'tkazmang.",
        "ru": "⏳ Платёж на <b>{sum} сум</b> сейчас делает другой клиент. Попробуйте через {min} мин. или выберите другую "
              "сумму. Пожалуйста, пока не переводите деньги."},
    "order_retry": {"uz": "🔄 Qayta urinish", "ru": "🔄 Повторить"},
    "order_auto": {"uz": "⚡️ To'lov kartaga tushishi bilan <b>avtomatik tasdiqlanadi</b> — chek yuborish shart emas, odatda bir "
                         "daqiqa ichida.",
                   "ru": "⚡️ Платёж <b>подтвердится автоматически</b> после поступления — чек не нужен, обычно в течение "
                         "минуты."},
    "order_manual": {"uz": "👤 O'tkazgach, 2 daqiqadan keyin «To'lovni tekshirish» ni bosing: admin tasdiqlaydi.",
                     "ru": "👤 После перевода через 2 минуты нажмите «Проверить оплату»: подтвердит админ."},
    "copy_card": {"uz": "📋 Karta raqamini nusxalash", "ru": "📋 Скопировать номер карты"},
    "copy_sum": {"uz": "📋 Summani nusxalash", "ru": "📋 Скопировать сумму"},
    "adm_pay_lost": {"uz": "⚠️ To'lov akkaunti uzildi: to'lovlar avtomatik tasdiqlanmayapti. Botni to'xtating, "
                           "payment_login.py ni ishga tushiring va botni qayta yoqing.",
                     "ru": "⚠️ Платёжный аккаунт отключён: платежи не подтверждаются автоматически. Остановите бота, "
                           "запустите payment_login.py и включите бота снова."},
    "order_check": {"uz": "🔄 To'lovni tekshirish", "ru": "🔄 Проверить оплату"},
    "order_limit": {"uz": "Bugun buyurtmalar juda ko'p. Keyinroq urinib ko'ring.",
                    "ru": "Сегодня слишком много заказов. Попробуйте позже."},
    "order_wait": {"uz": "Hali tushmadi. O'tkazgan bo'lsangiz, bir daqiqadan keyin qayta tekshiring.",
                   "ru": "Пока не поступило. Если перевели, проверьте через минуту."},
    "order_review": {"uz": "Hali avtomatik topilmadi. Adminga tekshirish uchun yubordim.",
                     "ru": "Автоматически пока не найдено. Отправил админу на проверку."},
    "order_paid": {"uz": "✅ To'lov qabul qilindi: <b>{sum} so'm</b>\nBalans: {bal} so'm",
                   "ru": "✅ Оплата получена: <b>{sum} сум</b>\nБаланс: {bal} сум"},
    "order_rejected": {"uz": "❌ Buyurtma #{id} bo'yicha to'lov topilmadi. Xato bo'lsa, chekni saqlab, adminga yozing.",
                       "ru": "❌ Платёж по заказу #{id} не найден. Если это ошибка, сохраните чек и напишите админу."},
    "adm_review": {"uz": "🧾 Buyurtma #{id}: <b>{sum} so'm</b>\nMijoz: {name}\nKarta: *{card}\nOchilgan: {at}\nEgasi topilmagan shu summadagi tushumlar: {seen}\n\nBank ilovasida aynan shu "
                         "summa tushganini <b>o'zingiz tekshirib</b>, keyin tasdiqlang. Mijoz yuborgan chekka tayanmang.",
                   "ru": "🧾 Заказ #{id}: <b>{sum} сум</b>\nКлиент: {name}\nКарта: *{card}\nСоздан: {at}\nПоступления на эту сумму без владельца: {seen}\n\n<b>Сами проверьте</b> в приложении "
                         "банка, что поступила ровно эта сумма, и затем подтвердите. Не полагайтесь на чек клиента."},
    "adm_ok": {"uz": "✅ Tushgan", "ru": "✅ Поступило"},
    "adm_no": {"uz": "❌ Tushmagan", "ru": "❌ Не поступило"},
    "adm_sure": {"uz": "*{card} kartaga <b>{sum} so'm</b> tushganini bank ilovasida o'zingiz ko'rdingizmi? "
                       "Mijoz yuborgan chek hisobga olinmaydi.",
                 "ru": "Вы сами видели в банковском приложении, что на карту *{card} поступило <b>{sum} сум</b>? "
                       "Чек от клиента не считается."},
    "adm_yes": {"uz": "✅ Ha, bankda ko'rdim", "ru": "✅ Да, видел в банке"},
    "adm_back": {"uz": "↩️ Yo'q, ortga", "ru": "↩️ Нет, назад"},
    "adm_cancelled": {"uz": "Buyurtma bekor qilingan", "ru": "Заказ отменён"},
    "adm_done_ok": {"uz": "✅ Tasdiqlandi", "ru": "✅ Подтверждено"},
    "adm_done_no": {"uz": "❌ Rad etildi", "ru": "❌ Отклонено"},
    "adm_already": {"uz": "Allaqachon to'langan", "ru": "Уже оплачено"},
    "mode_need_pay": {"uz": "\n\n💳 Balans: {bal} so'm. Vaqt olingach {price} so'm yechiladi.",
                      "ru": "\n\n💳 Баланс: {bal} сум. Когда время будет взято, спишется {price} сум."},
    "need_topup": {"uz": "💳 <b>Balans yetarli emas</b>\n\nBalans: {bal} so'm. Kuzatuv uchun kamida {price} so'm kerak. Pul faqat "
                         "bot vaqtni band qilgandan keyin yechiladi.",
                   "ru": "💳 <b>Недостаточно средств</b>\n\nБаланс: {bal} сум. Для отслеживания нужно не меньше {price} сум. Деньги "
                         "списываются только после брони."},

    # --- worker xabarlari ---
    "w_no_balance": {"uz": "💳 <b>Bo'sh vaqt bor: {d}</b>, lekin balans yetarli emas. Band qilish {price} so'm. "
                           "Kuzatuv to'xtab turadi, balansni to'ldirsangiz, o'zi yoqiladi.",
                     "ru": "💳 <b>Есть свободное время: {d}</b>, но на балансе не хватает средств. Бронь стоит {price} сум. "
                           "Отслеживание приостановлено и включится само после пополнения."},
    "w_unpaid": {"uz": "💳 <b>Kuzatuv to'xtab turibdi:</b> balans {bal} so'm, kamida {price} so'm kerak. To'ldirsangiz, o'zi yoqiladi.",
                 "ru": "💳 <b>Отслеживание приостановлено:</b> баланс {bal} сум, нужно не меньше {price} сум. Включится само после "
                       "пополнения."},
    "w_manual": {"uz": "ℹ️ Uzum'dagi vaqt ({d}) bot kutganidan boshqa va tanlangan kunlarga kirmaydi. Uni o'zgartirmadim, "
                       "kuzatuv to'xtatildi.",
                 "ru": "ℹ️ Время в Uzum ({d}) отличается от ожидаемого и не входит в выбранные дни. Я ничего не менял, "
                       "отслеживание остановлено."},
    "w_charged": {"uz": "\n💳 Yechildi: {price} so'm. Balans: {bal} so'm", "ru": "\n💳 Списано: {price} сум. Баланс: {bal} сум"},
    "w_head": {"uz": "🏪 {shop}\n📦 Nakladnoy №{num}\n\n", "ru": "🏪 {shop}\n📦 Накладная №{num}\n\n"},
    "w_found": {"uz": "🔔 <b>Bo'sh vaqt topildi!</b>\n🗓 <b>{d}</b>\n\nBunday vaqtlar tez band bo'lib ketadi. "
                      "Tugmani bossangiz, bir daqiqa ichida band qilishga urinaman.",
                "ru": "🔔 <b>Найдено свободное время!</b>\n🗓 <b>{d}</b>\n\nТакое время быстро разбирают. "
                      "Нажмите кнопку, и я попробую забронировать в течение минуты."},
    "w_booked": {"uz": "⚡ <b>Band qilindi!</b>\n🗓 <b>{d}</b>\n✅ Uzum'da tekshirildi.",
                 "ru": "⚡ <b>Забронировано!</b>\n🗓 <b>{d}</b>\n✅ Проверено в Uzum."},
    "w_rebooked": {"uz": "⚡ <b>Band qilindi!</b>\n🗓 {old} → <b>{d}</b>\n✅ Uzum'da tekshirildi.",
                   "ru": "⚡ <b>Забронировано!</b>\n🗓 {old} → <b>{d}</b>\n✅ Проверено в Uzum."},
    "w_unverified": {"uz": "⚠️ Band qilish yuborildi ({d}), lekin Uzum'da tekshira olmadim, panelda o'zingiz qarang. Pul "
                           "yechilmadi, kuzatuv yakunlandi.",
                     "ru": "⚠️ Бронь отправлена ({d}), но проверить её в Uzum не удалось, посмотрите в панели. Деньги не "
                           "списаны, отслеживание завершено."},
    "news_post": {"uz": "🎉 <b>Yangi slot olindi!</b>\n{user}🏪 {shop} — nakladnoy №{num}\n🗓 {d}\n\n"
                        "❤️ Ishonchingiz uchun rahmat!\n⚡ @yukkhati_bot",
                  "ru": "🎉 <b>Новый слот получен!</b>\n{user}🏪 {shop} — накладная №{num}\n🗓 {d}\n\n"
                        "❤️ Спасибо за доверие!\n⚡ @yukkhati_bot"},
    "w_done": {"uz": "\n\nKuzatuv yakunlandi.", "ru": "\n\nОтслеживание завершено."},
    "w_book_failed": {"uz": "⚠️ {d} ni band qilib bo'lmadi, Uzum rad etdi:\n<code>{err}</code>\n\nKuzatuv davom etadi.",
                      "ru": "⚠️ Не удалось забронировать {d}, Uzum отказал:\n<code>{err}</code>\n\nОтслеживание продолжается."},
    "w_time_came": {"uz": "✅ Band qilingan vaqt keldi. Kuzatuv yakunlandi.",
                    "ru": "✅ Забронированное время наступило. Отслеживание завершено."},
    "w_expired": {"uz": "⌛ Tanlangan oraliq tugadi. Kuzatuv yakunlandi.",
                  "ru": "⌛ Выбранный диапазон истёк. Отслеживание завершено."},
    "w_gone": {"uz": "⚠️ Nakladnoy Uzum'dagi so'nggi 50 ta nakladnoy ichida topilmadi. Kuzatuv to'xtatildi.",
               "ru": "⚠️ Накладной нет среди последних 50 в Uzum. Отслеживание остановлено."},
    "w_status": {"uz": "ℹ️ Nakladnoy holati o'zgardi ({s}). Kuzatuv to'xtatildi.",
                 "ru": "ℹ️ Статус накладной изменился ({s}). Отслеживание остановлено."},
    "w_unreadable": {"uz": "⚠️ Nakladnoyda vaqt tanlangan, lekin uni o'qib bo'lmadi. Xavfsizlik uchun vaqtga tegmadim "
                           "va kuzatuvni to'xtatdim.",
                     "ru": "⚠️ Время у накладной выбрано, но прочитать его не удалось. Ради безопасности я ничего не "
                           "менял и остановил отслеживание."},
    "w_limit": {"uz": "ℹ️ Mos vaqt chiqdi (<b>{d}</b>), lekin Uzum'da o'zgartirish imkoniyati {left} ta qoldi. "
                      "Uni sizga qoldirdim - xohlasangiz, saytda o'zingiz o'zgartiring. Kuzatuv yakunlandi.",
                "ru": "ℹ️ Появилось подходящее время (<b>{d}</b>), но изменений в Uzum осталось: {left}. "
                      "Оставил их вам - при желании измените на сайте сами. Отслеживание завершено."},
    "w_auth": {"uz": "🔒 <b>Uzum akkaunti bilan aloqa uzildi: {label}</b>\n\nEhtimol, parol o'zgargan yoki Uzum sessiyani "
                     "yopgan. Shu akkauntdagi kuzatuvlar to'xtab turibdi. Qayta ulasangiz, ular o'zi yoqiladi.",
               "ru": "🔒 <b>Потеряна связь с аккаунтом Uzum: {label}</b>\n\nВозможно, сменился пароль или Uzum закрыл "
                     "сессию. Отслеживания этого аккаунта приостановлены и возобновятся после подключения."},

    # --- admin paneli ---
    "bonus_got": {"uz": "🎁 Sizga <b>{sum} so'm</b> bonus berildi.\nBalans: {bal} so'm",
                  "ru": "🎁 Вам начислен бонус <b>{sum} сум</b>.\nБаланс: {bal} сум"},
    "ap_home": {"uz": "🛠 <b>Admin paneli</b>\n\nFoydalanuvchilar: {users}\nBugungi tushum: {income} so'm\nFoyda (30 kun): {profit} so'm",
                "ru": "🛠 <b>Админ-панель</b>\n\nПользователи: {users}\nПоступления сегодня: {income} сум\nПрибыль (30 дней): {profit} сум"},
    "ap_users": {"uz": "👥 Foydalanuvchilar", "ru": "👥 Пользователи"},
    "ap_find": {"uz": "🔎 Qidirish", "ru": "🔎 Поиск"},
    "ap_bc": {"uz": "📣 Hammaga xabar", "ru": "📣 Рассылка"},
    "bc_ask": {"uz": "📣 Hammaga yuboriladigan xabarni shu yerga yuboring: matn, rasm, video yoki fayl.\n\n"
                     "U <b>{n} ta</b> foydalanuvchiga xuddi shunday ko'rinishda ketadi (adminlarga yuborilmaydi). "
                     "Yuborishdan oldin yana bir bor so'raladi.",
               "ru": "📣 Отправьте сюда сообщение для рассылки: текст, фото, видео или файл.\n\n"
                     "Оно уйдёт <b>{n}</b> пользователям в таком же виде (админам не отправляется). "
                     "Перед отправкой бот спросит ещё раз."},
    "bc_confirm": {"uz": "☝️ Shu xabar <b>{n} ta</b> foydalanuvchiga yuborilsinmi? Yuborilgandan keyin qaytarib bo'lmaydi.",
                   "ru": "☝️ Отправить это сообщение <b>{n}</b> пользователям? Отменить после отправки нельзя."},
    "bc_yes": {"uz": "✅ Ha, hammaga yuborilsin", "ru": "✅ Да, отправить всем"},
    "bc_no": {"uz": "❌ Bekor qilish", "ru": "❌ Отмена"},
    "bc_started": {"uz": "📣 Yuborilmoqda. Tugagach hisobot keladi.", "ru": "📣 Рассылка идёт. По окончании придёт отчёт."},
    "bc_busy": {"uz": "📣 Oldingi xabar hali tarqatilmoqda: {sent} / {total}. Tugashini kuting.",
                "ru": "📣 Предыдущая рассылка ещё идёт: {sent} / {total}. Дождитесь окончания."},
    "bc_wait": {"uz": "Oldingi xabar hali tarqatilmoqda, tugashini kuting.", "ru": "Предыдущая рассылка ещё идёт, дождитесь окончания."},
    "bc_duplicate": {"uz": "Bu xabar allaqachon yuborilgan.", "ru": "Это сообщение уже разослано."},
    "bc_report": {"uz": "📣 <b>Xabar tarqatildi</b>\n\n✅ Yetkazildi: {ok}\n🚫 Botni bloklagan: {blocked}\n⚠️ Xato: {failed}",
                  "ru": "📣 <b>Рассылка завершена</b>\n\n✅ Доставлено: {ok}\n🚫 Заблокировали бота: {blocked}\n⚠️ Ошибка: {failed}"},
    "bc_lost": {"uz": "⛔️ Asl xabar o'chirilgani uchun tarqatish to'xtatildi.",
                "ru": "⛔️ Рассылка остановлена: исходное сообщение удалено."},
    "ap_finance": {"uz": "💰 Tushum va foyda", "ru": "💰 Доход и прибыль"},
    "ap_books": {"uz": "📅 Olib berilganlar", "ru": "📅 Взятые времена"},
    "ap_books_head": {"uz": "📅 <b>Olib berilgan nakladnoylar: {n}</b>\nYangisi birinchi.",
                      "ru": "📅 <b>Накладные, для которых взято время: {n}</b>\nСначала новые."},
    "ap_book": {"uz": "🕓 {at}\n👤 {name}\n🏪 {shop} · №{num}\n🗓 <b>{slot}</b>{paid}{bad}",
                "ru": "🕓 {at}\n👤 {name}\n🏪 {shop} · №{num}\n🗓 <b>{slot}</b>{paid}{bad}"},
    "ap_book_old": {"uz": "olingan payti noma'lum", "ru": "время получения неизвестно"},
    "ap_book_paid": {"uz": " · {sum} so'm", "ru": " · {sum} сум"},
    "ap_book_bad": {"uz": "\n⚠️ Uzum'da tekshirilmadi", "ru": "\n⚠️ Не проверено в Uzum"},
    "ap_events": {"uz": "🧾 Amallar", "ru": "🧾 Операции"},
    "ap_log": {"uz": "📄 Log", "ru": "📄 Лог"},
    "ap_errors": {"uz": "⚠️ Xatolar", "ru": "⚠️ Ошибки"},
    "ap_site": {"uz": "🌐 Saytni ochish", "ru": "🌐 Открыть сайт"},
    "ap_site_link": {"uz": "Kirish havolasi 5 daqiqa va faqat bir marta ishlaydi. Uni hech kimga bermang.",
                     "ru": "Ссылка для входа действует 5 минут и только один раз. Никому её не передавайте."},
    "ap_refresh": {"uz": "🔄 Yangilash", "ru": "🔄 Обновить"},
    "ap_log_empty": {"uz": "Hozircha bo'sh.", "ru": "Пока пусто."},
    "ap_users_head": {"uz": "👥 Foydalanuvchilar: {n}\nIsm · balans (so'm). Ko'p to'lagani birinchi.",
                      "ru": "👥 Пользователи: {n}\nИмя · баланс (сум). Сначала те, кто больше платил."},
    "ap_user": {"uz": "👤 <b>{name}</b>\nUsername: {username}\nDo'konlar: {shops}\nFaol kuzatuvlar: {active}\n"
                      "Pullik band qilishlar: {booked}\n\nTo'lagan: {paid} so'm\nBonus: {bonus} so'm\nYechilgan: {spent} so'm\n"
                      "<b>Balans: {bal} so'm</b>",
                "ru": "👤 <b>{name}</b>\nUsername: {username}\nМагазины: {shops}\nАктивные отслеживания: {active}\n"
                      "Платные бронирования: {booked}\n\nОплатил: {paid} сум\nБонус: {bonus} сум\nСписано: {spent} сум\n"
                      "<b>Баланс: {bal} сум</b>"},
    "ap_not_found": {"uz": "Topilmadi. ID yoki @username yuboring.", "ru": "Не найдено. Отправьте ID или @username."},
    "ap_ask_find": {"uz": "Foydalanuvchi ID raqamini yoki @username ni yuboring.", "ru": "Отправьте ID или @username пользователя."},
    "ap_bonus": {"uz": "🎁 Bonus berish", "ru": "🎁 Начислить бонус"},
    "ap_ask_bonus": {"uz": "Bonus summasini yuboring (1 000 dan {max} so'mgacha). Qaytarib olish uchun minus bilan: -5000",
                     "ru": "Отправьте сумму бонуса (от 1 000 до {max} сум). Чтобы забрать, укажите минус: -5000"},
    "ap_confirm": {"uz": "{name}\nBonus: <b>{sum} so'm</b>\nBalans: {bal} → {new} so'm\n\nTasdiqlaysizmi?",
                   "ru": "{name}\nБонус: <b>{sum} сум</b>\nБаланс: {bal} → {new} сум\n\nПодтверждаете?"},
    "ap_yes": {"uz": "✅ Tasdiqlash", "ru": "✅ Подтвердить"},
    "ap_give_ok": {"uz": "✅ Bajarildi.", "ru": "✅ Готово."},
    "ap_give_unsent": {"uz": "✅ Bonus yozildi, lekin xabar yetmadi (foydalanuvchi botni bloklagan yoki ochmagan bo'lishi mumkin).",
                       "ru": "✅ Бонус начислен, но сообщение не доставлено (возможно, пользователь заблокировал или не открыл бота)."},
    "ap_give_duplicate": {"uz": "Bu bonus allaqachon yozilgan.", "ru": "Этот бонус уже начислен."},
    "ap_give_low": {"uz": "Balans yetmaydi: noldan pastga tushib ketadi.", "ru": "Не хватает баланса: он станет меньше нуля."},
    "ap_today": {"uz": "Bugun", "ru": "Сегодня"},
    "ap_week": {"uz": "7 kun", "ru": "7 дней"},
    "ap_month": {"uz": "30 kun", "ru": "30 дней"},
    "ap_all": {"uz": "Jami", "ru": "Всего"},
    "ap_fin_row": {"uz": "<b>{period}</b>\nTushum: {income}\nXarajat: {spent}\nFoyda: <b>{profit}</b>",
                   "ru": "<b>{period}</b>\nДоход: {income}\nРасход: {spent}\nПрибыль: <b>{profit}</b>"},
    "ap_fin": {"uz": "💰 <b>Tushum va foyda</b>, so'm\n\n{rows}\n\nPullik band qilishlar: {n} ta, {booked}\nBerilgan bonus: {bonus}\n"
                     "Mijozlar balansida qolgani: {left}\n\nFoyda = tushum - xarajat. Adminlar hisobga olinmaydi.",
               "ru": "💰 <b>Доход и прибыль</b>, сум\n\n{rows}\n\nПлатные бронирования: {n}, {booked}\nВыдано бонусов: {bonus}\n"
                     "Остаток на балансах клиентов: {left}\n\nПрибыль = доход - расход. Админы не учитываются."},
    "ap_exp_add": {"uz": "➕ Xarajat", "ru": "➕ Расход"},
    "ap_exp_list": {"uz": "📋 Xarajatlar", "ru": "📋 Расходы"},
    "ap_ask_exp": {"uz": "Summa va izoh yuboring, masalan: <code>60000 server</code>",
                   "ru": "Отправьте сумму и описание, например: <code>60000 сервер</code>"},
    "ap_exps": {"uz": "Oxirgi xarajatlar. Bosilgani o'chiriladi.", "ru": "Последние расходы. Нажатие удаляет запись."},
    "ap_exps_none": {"uz": "Xarajatlar yozilmagan.", "ru": "Расходов нет."},
    "ap_events_head": {"uz": "🧾 <b>Oxirgi amallar</b>, so'm", "ru": "🧾 <b>Последние операции</b>, сум"},
    "ap_ev_paid": {"uz": "💳 to'lov", "ru": "💳 оплата"},
    "ap_ev_charge": {"uz": "📅 band qilish", "ru": "📅 бронирование"},
    "ap_ev_bonus": {"uz": "🎁 bonus", "ru": "🎁 бонус"},
}


def tr(lang: str | None, key: str, /, **kw) -> str:
    item = TEXTS[key]
    text = item.get(lang or DEFAULT_LANG) or item[DEFAULT_LANG]
    return text.format(**kw) if kw else text


def variants(key: str) -> set[str]:
    """Tugma matnining barcha tillardagi ko'rinishi (menyu tugmalarini tanish uchun)."""
    return set(TEXTS[key].values())
