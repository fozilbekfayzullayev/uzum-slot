"""Admin sayti. Bot jarayoni ichida, faqat 127.0.0.1 da ishlaydi: internetga Caddy HTTPS orqali chiqaradi.

Parol yo'q: admin botda /admin orqali bir martalik havola oladi. Sessiyalar xotirada, bot qayta yonsa, qayta kiriladi.
"""
import hashlib
import hmac
import html
import logging
import re
import secrets
import time
from datetime import datetime
from urllib.parse import urlencode

from aiohttp import web

import admin
import billing
import db
from config import ADMIN_IDS, ADMIN_URL, TASHKENT, WEB_PORT

LOGIN_TTL, SESSION_TTL = 300, 12 * 3600
COOKIE = "__Host-admin"
PAGE = 25
log = logging.getLogger(__name__)
_logins: dict[str, tuple[int, float]] = {}
_sessions: dict[str, dict] = {}
e = html.escape
money = billing.money


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _prune():
    now = time.time()
    for k in [k for k, (_, exp) in _logins.items() if exp < now]:
        del _logins[k]
    for k in [k for k, s in _sessions.items() if s["exp"] < now]:
        del _sessions[k]


def login_link(tg_id: int) -> str:
    _prune()
    token = secrets.token_urlsafe(32)
    _logins[_hash(token)] = (tg_id, time.time() + LOGIN_TTL)
    return f"{ADMIN_URL}/login?t={token}"


def current(request) -> dict | None:
    s = _sessions.get(_hash(request.cookies.get(COOKIE, "")))
    return s if s and s["exp"] > time.time() and s["tg"] in ADMIN_IDS else None


# ---------- ko'rinish ----------

CSS = """
:root{--page:#f9f9f7;--card:#fcfcfb;--ink:#0b0b0b;--ink2:#52514e;--mute:#898781;--grid:#e1e0d9;--axis:#c3c2b7;--series:#2a78d6;--good:#006300;--bad:#d03b3b}
@media(prefers-color-scheme:dark){:root{--page:#0d0d0d;--card:#1a1a19;--ink:#f0efec;--ink2:#c3c2b7;--grid:#2c2c2a;--axis:#383835;--series:#3987e5;--good:#0ca30c;--bad:#e66767}}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
a{color:var(--series)}
header{background:var(--card);border-bottom:1px solid var(--grid)}
header>div,main{max-width:1040px;margin:0 auto;padding:12px 16px}
header>div{display:flex;flex-wrap:wrap;gap:4px 18px;align-items:center}
header b{margin-right:8px}
header a{color:var(--ink2);text-decoration:none;padding:4px 0}
header a.on{color:var(--ink);box-shadow:0 2px 0 var(--series)}
header form{margin-left:auto}
h1{font-size:22px;margin:12px 0}h2{font-size:16px;margin:0 0 10px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin-bottom:12px}
.card{background:var(--card);border:1px solid var(--grid);border-radius:10px;padding:16px;margin-bottom:12px}
.tiles .card{margin:0}
.tile span{display:block;color:var(--ink2);font-size:13px}
.tile strong{font-size:22px;font-weight:600;white-space:nowrap}
.tile small{display:block;color:var(--mute)}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--grid);vertical-align:top}
th{color:var(--ink2);font-weight:500;font-size:13px}
.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
tr:last-child td{border-bottom:0}
input{font:inherit;padding:8px 10px;border:1px solid var(--axis);border-radius:8px;background:var(--page);color:var(--ink);max-width:100%}
button{font:inherit;padding:8px 14px;border:1px solid var(--axis);border-radius:8px;background:var(--page);color:var(--ink);cursor:pointer}
button.main{background:#256abf;border-color:#256abf;color:#fff}
button.link{border:0;background:none;color:var(--ink2);padding:4px 0}
input:focus-visible,button:focus-visible,a:focus-visible{outline:2px solid var(--series);outline-offset:2px}
.row{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.mute{color:var(--mute)}.bad{color:var(--bad)}
.note{border-left:3px solid var(--series)}
pre{margin:0;white-space:pre-wrap;overflow-wrap:anywhere;font:13px/1.45 ui-monospace,Consolas,monospace}
svg{display:block;min-width:560px;width:100%;height:auto}
svg text{fill:var(--mute);font-size:11px}
svg .grid{stroke:var(--grid)}svg .axis{stroke:var(--axis)}svg .bar{fill:var(--series)}
svg .tip{fill:var(--ink);font-size:12px;opacity:0;text-anchor:middle}
svg g.day:hover .tip{opacity:1}svg g.day:hover .bar{opacity:.8}
svg .hit{fill:transparent}
details summary{cursor:pointer;color:var(--ink2);margin-top:8px}
"""

NAV = [("/", "Bosh sahifa"), ("/bookings", "Olib berilganlar"), ("/users", "Foydalanuvchilar"), ("/finance", "Tushum va foyda"), ("/events", "Amallar"), ("/logs", "Loglar")]


def when(ts: float) -> str:
    return f"{datetime.fromtimestamp(ts, TASHKENT):%d.%m.%Y %H:%M}"


def page(title: str, body: str, session: dict | None = None, path: str = "", status: int = 200) -> web.Response:
    head = ""
    if session:
        links = "".join(f'<a href="{u}"{" class=on aria-current=page" if u == path else ""}>{t}</a>' for u, t in NAV)
        head = (f"<header><div><b>Uzum bot</b>{links}<form method=post action=/logout>{csrf(session)}"
                "<button class=link>Chiqish</button></form></div></header>")
    text = ("<!doctype html><html lang=uz><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<meta name=robots content=noindex><title>{e(title)} · Uzum bot</title><link rel=stylesheet href=/style.css></head>"
            f"<body>{head}<main><h1>{e(title)}</h1>{body}</main></body></html>")
    return web.Response(text=text, content_type="text/html", status=status)


def csrf(session: dict) -> str:
    return f'<input type=hidden name=csrf value="{session["csrf"]}">'


def tile(label: str, value, small: str = "") -> str:
    return f"<div class='card tile'><span>{label}</span><strong>{value}</strong><small>{small}</small></div>"


def table(heads: list[str], rows: list[list[str]], empty: str = "Hozircha bo'sh.") -> str:
    """Sarlavhasi "#" bilan boshlangan ustun - raqamli. Kataklar tayyor HTML bo'lib keladi."""
    if not rows:
        return f"<p class=mute>{empty}</p>"
    num = [h.startswith("#") for h in heads]
    th = "".join(f"<th{' class=num' if n else ''}>{h.lstrip('#')}</th>" for h, n in zip(heads, num))
    tr = "".join("<tr>" + "".join(f"<td{' class=num' if n else ''}>{c}</td>" for c, n in zip(r, num)) + "</tr>" for r in rows)
    return f"<div class=scroll><table><tr>{th}</tr>{tr}</table></div>"


def chart(days: list[tuple[str, int]]) -> str:
    """Kunlik tushum ustunlari."""
    w, h, left, top, bottom = 760, 220, 64, 24, 24
    peak = max((v for _, v in days), default=0)
    step = next(s * 10 ** p for p in range(3, 12) for s in (1, 2, 5) if s * 10 ** p * 4 >= peak)
    top_value = max(step, -(-peak // step) * step)
    band, plot = (w - left) / len(days), h - top - bottom

    def y(v):
        return top + plot * (1 - v / top_value)

    out = [f'<svg viewBox="0 0 {w} {h}" role=img aria-label="Kunlik tushum, oxirgi {len(days)} kun">']
    for v in range(0, top_value + 1, step):
        out.append(f'<line class={"grid" if v else "axis"} x1={left} x2={w} y1={y(v):.1f} y2={y(v):.1f} />'
                   f'<text x={left - 8} y={y(v) + 4:.1f} text-anchor=end>{money(v // 1000)}{" ming" if v else ""}</text>')
    bar = min(24, band - 4)
    for i, (d, v) in enumerate(days):
        x = left + band * i + (band - bar) / 2
        mid = x + bar / 2
        out.append(f"<g class=day><title>{d}: {money(v)} so'm</title><rect class=hit x={left + band * i:.1f} y={top} width={band:.1f} height={plot} />")
        if v:
            r = min(4, plot * v / top_value)
            out.append(f'<path class=bar d="M{x:.1f} {y(0):.1f}V{y(v) + r:.1f}q0 {-r:.1f} {r:.1f} {-r:.1f}h{bar - 2 * r:.1f}'
                       f'q{r:.1f} 0 {r:.1f} {r:.1f}V{y(0):.1f}z" />')
            out.append(f'<text class=tip x={min(max(mid, left + 30), w - 34):.1f} y={y(v) - 6:.1f}>{money(v)}</text>')
        out.append("</g>")
        if (len(days) - 1 - i) % 5 == 0:
            out.append(f'<text x={min(mid, w - 16):.1f} y={h - 6} text-anchor=middle>{d[:5]}</text>')
    return "<div class=scroll>" + "".join(out) + "</svg></div>"


def bookings_table(rows, with_user: bool = True) -> str:
    def cells(r):
        state = {1: "✅ tekshirildi", 0: "<span class=bad>⚠️ tekshirilmadi</span>"}.get(r["verified"], "<span class=mute>eski yozuv</span>")
        slot = (f"<span class=mute>{when(r['old_ms'] / 1000)} →</span> " if r["old_ms"] else "") + f"<b>{when(r['slot_ms'] / 1000)}</b>"
        user = [f'<a href="/users/{r["tg_id"]}">{e(admin.user_name(r))}</a>'] if with_user else []
        paid = money(r["amount"]) if r["amount"] else "-"
        return [when(r["ts"]) if r["ts"] else "<span class=mute>noma'lum</span>", *user, e(r["shop_title"] or "-"),
                "№" + e(r["invoice_number"]), slot, state, paid]

    heads = ["Olindi", *(["Kimga"] if with_user else []), "Do'kon", "Nakladnoy", "Ta'minlash vaqti", "Holat", "#Yechildi, so'm"]
    return table(heads, [cells(r) for r in rows], "Hali vaqt olib berilmagan.")


def events_table(rows) -> str:
    kinds = {"paid": "💳 To'lov", "charge": "📅 Band qilish", "bonus": "🎁 Bonus"}
    return table(["Vaqt", "Amal", "Foydalanuvchi", "#Summa, so'm"],
                 [[when(r["ts"]), kinds[r["kind"]], f'<a href="/users/{r["tg_id"]}">{e(admin.user_name(r))}</a>', money(r["amount"])] for r in rows])


# ---------- sahifalar ----------

def create_app(get_conn, grant_bonus) -> web.Application:
    """grant_bonus(key, tg_id, amount, admin_id) -> ok | unsent | duplicate | low."""
    routes = web.RouteTableDef()

    @web.middleware
    async def guard(request, handler):
        try:
            public = request.path in ("/login", "/style.css")
            request["s"] = s = current(request)
            if not public and not s:
                resp = page("Kirish kerak", "<div class=card>Botda <b>/admin</b> yozing va «Saytni ochish» tugmasini bosing.</div>", status=401)
            else:
                if request.method == "POST" and not public:
                    given = str((await request.post()).get("csrf", ""))
                    if not hmac.compare_digest(given.encode(), s["csrf"].encode()):
                        raise web.HTTPForbidden
                resp = await handler(request)
        except web.HTTPRedirection as ex:
            resp = ex
        except web.HTTPException as ex:
            resp = page(f"Xato {ex.status}", "<div class=card>Sahifa topilmadi yoki so'rov noto'g'ri. <a href=/>Bosh sahifa</a></div>",
                        request.get("s"), status=ex.status)
        except Exception:
            log.exception("web %s", request.path)
            resp = page("Xato", "<div class=card>Kutilmagan xato. Batafsil: loglar.</div>", request.get("s"), status=500)
        resp.headers.update({
            "Content-Security-Policy": "default-src 'none'; style-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
            "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})
        if isinstance(resp, web.HTTPException):
            raise resp
        return resp

    @routes.get("/style.css")
    async def style(request):
        return web.Response(text=CSS, content_type="text/css")

    # Havolani Telegram yoki brauzer oldindan ochib ko'rsa, token sarflanmasin: kirish faqat tugma (POST) bilan
    @routes.get("/login")
    async def login_form(request):
        token = request.query.get("t", "")
        return page("Kirish", f'<div class=card><form method=post action=/login><input type=hidden name=t value="{e(token)}">'
                              "<button class=main>Admin saytiga kirish</button></form></div>")

    @routes.post("/login")
    async def login(request):
        _prune()
        found = _logins.pop(_hash(str((await request.post()).get("t", ""))), None)
        if not found or found[0] not in ADMIN_IDS:
            return page("Havola eskirgan", "<div class=card>Botda <b>/admin</b> yozib, yangi havola oling.</div>", status=403)
        token = secrets.token_urlsafe(32)
        _sessions[_hash(token)] = {"tg": found[0], "exp": time.time() + SESSION_TTL, "csrf": secrets.token_urlsafe(32)}
        log.info("web login admin=%s", found[0])
        resp = web.HTTPSeeOther("/")
        resp.set_cookie(COOKIE, token, max_age=SESSION_TTL, path="/", secure=True, httponly=True, samesite="Lax")
        raise resp

    @routes.post("/logout")
    async def logout(request):
        _sessions.pop(_hash(request.cookies.get(COOKIE, "")), None)
        resp = web.HTTPSeeOther("/")
        resp.set_cookie(COOKIE, "", max_age=0, path="/", secure=True, httponly=True, samesite="Lax")
        raise resp

    @routes.get("/")
    async def home(request):
        conn = get_conn()
        f, days = await admin.finance(conn), await admin.daily(conn, 30)
        _, users = await admin.user_page(conn, 0)
        books, total = await admin.bookings(conn, 0, 5)
        tiles = "".join([
            tile("Bugungi tushum", money(f["today"][0]), "so'm"), tile("Tushum, 30 kun", money(f["month"][0]), "so'm"),
            tile("Foyda, 30 kun", money(f["month"][2]), "tushum − xarajat"), tile("Foydalanuvchilar", users), tile("Olib berilgan nakladnoylar", total, "jami, tekinlari ham"),
            tile("Mijozlar balansida", money(f["left"]), "so'm, ishlatilmagan")])
        days_table = table(["Kun", "#Tushum, so'm"], [[d, money(v)] for d, v in reversed(days) if v])
        return page("Bosh sahifa",
                    f"<div class=tiles>{tiles}</div><div class=card><h2>Kunlik tushum, 30 kun</h2>{chart(days)}"
                    f"<details><summary>Jadval</summary>{days_table}</details></div>"
                    f'<div class=card><h2>Oxirgi olib berilganlar</h2>{bookings_table(books)}<p><a href="/bookings">Hammasi</a></p></div>'
                    f"<div class=card><h2>Oxirgi amallar</h2>{events_table(await admin.events(conn, 8))}</div>", request["s"], "/")

    def page_no(request) -> int:
        raw = request.query.get("p", "0")
        return int(raw) if raw.isascii() and raw.isdigit() and len(raw) < 6 else 0

    @routes.get("/bookings")
    async def bookings(request):
        p = page_no(request)
        rows, total = await admin.bookings(get_conn(), p, PAGE)
        nav = " · ".join(([f'<a href="/bookings?p={p - 1}">← Oldingi</a>'] if p else [])
                         + ([f'<a href="/bookings?p={p + 1}">Keyingi →</a>'] if (p + 1) * PAGE < total else []))
        return page("Olib berilgan nakladnoylar", f"<div class=card><p class=mute>Jami: {total} ta. Yechilmagan (-) - admin, tekin yoki "
                    f"tekshirilmagan.</p>{bookings_table(rows)}<p>{nav}</p></div>", request["s"], "/bookings")

    @routes.get("/users")
    async def users(request):
        conn, q = get_conn(), request.query.get("q", "").strip()[:64]
        p = page_no(request)
        rows, total = await admin.user_page(conn, p, q, PAGE)
        heads = ["Ism", "Username", "Do'konlar", "#To'lagan", "#Balans"]
        data = [[f'<a href="/users/{u["tg_id"]}">{e(u["name"] or admin.user_name(u))}</a>', e("@" + u["username"]) if u["username"] else "",
                 e(", ".join(s["title"] for s in await db.list_shops(conn, u["tg_id"]))), money(u["paid"]), money(await billing.balance(conn, u["tg_id"]))] for u in rows]

        def link(n, text):
            return f'<a href="/users?{e(urlencode({"q": q, "p": n}))}">{text}</a>'

        nav = " · ".join(([link(p - 1, "← Oldingi")] if p else []) + ([link(p + 1, "Keyingi →")] if (p + 1) * PAGE < total else []))
        return page("Foydalanuvchilar",
                    f'<div class=card><form class=row><input name=q value="{e(q)}" placeholder="Ism, @username yoki ID" aria-label=Qidirish>'
                    f"<button>Qidirish</button><span class=mute>{total} ta</span></form></div>"
                    f"<div class=card>{table(heads, data, 'Topilmadi.')}<p>{nav}</p></div>",
                    request["s"], "/users")

    async def user_view(request, note: str = "", status: int = 200):
        s = await admin.user_stats(get_conn(), int(request.match_info["id"]))
        if not s:
            raise web.HTTPNotFound
        u = s["user"]
        books, n = await admin.bookings(get_conn(), 0, 50, u["tg_id"])
        tiles = "".join([tile("Balans", money(s["bal"]), "so'm"), tile("To'lagan", money(s["paid"]), "so'm"), tile("Bonus", money(s["bonus"]), "so'm"),
                         tile("Yechilgan", money(s["spent"]), f"{s['booked']} ta band qilish"), tile("Faol kuzatuvlar", s["active"])])
        return page(u["name"] or admin.user_name(u),
                    note + f"<p class=mute>{e('@' + u['username']) + ' · ' if u['username'] else ''}"
                    f"Do'konlar: {e(', '.join(s['shops'])) or '-'}</p><div class=tiles>{tiles}</div>"
                    f"<div class=card><h2>Olib berilgan nakladnoylar: {n}</h2>{bookings_table(books, with_user=False)}</div>"
                    f'<div class=card><h2>Bonus</h2><form method=post action="/users/{u["tg_id"]}/bonus" class=row>{csrf(request["s"])}'
                    "<input name=amount inputmode=text required placeholder=5000 aria-label='Bonus summasi'><button class=main>Davom etish</button></form>"
                    f"<p class=mute>1 000 dan {money(admin.MAX_BONUS)} so'mgacha. Qaytarib olish uchun minus bilan: -5000</p></div>",
                    request["s"], "/users", status)

    def note(text: str) -> str:
        return f"<div class='card note' role=status>{e(text)}</div>"

    NOTES = {"ok": "Bajarildi.", "unsent": "Bonus yozildi, lekin xabar yetmadi: foydalanuvchi botni bloklagan yoki ochmagan bo'lishi mumkin.",
             "duplicate": "Bu bonus allaqachon yozilgan.", "low": "Balans yetmaydi: noldan pastga tushib ketadi."}

    @routes.get(r"/users/{id:\d{1,18}}")
    async def user(request):
        done = NOTES.get(request.query.get("done", ""))
        return await user_view(request, note(done) if done else "")

    @routes.post(r"/users/{id:\d{1,18}}/bonus")
    async def bonus(request):
        form, tg_id = await request.post(), int(request.match_info["id"])
        amount, s = admin.parse_bonus(str(form.get("amount", ""))), await admin.user_stats(get_conn(), tg_id)
        if not s:
            raise web.HTTPNotFound
        if not amount:
            return await user_view(request, note(f"Summa noto'g'ri. 1 000 dan {money(admin.MAX_BONUS)} so'mgacha yozing."), 400)
        key = str(form.get("key", ""))
        if not key:  # birinchi bosish: tasdiqlash sahifasi. Kalit bitta tasdiqni bitta bonusga bog'laydi
            return page("Bonusni tasdiqlang",
                        f"<div class=card><p><b>{e(admin.user_name(s['user']))}</b></p><p>Bonus: <b>{money(amount)} so'm</b><br>"
                        f"Balans: {money(s['bal'])} → {money(s['bal'] + amount)} so'm</p>"
                        f'<form method=post class=row>{csrf(request["s"])}<input type=hidden name=amount value="{amount}">'
                        f'<input type=hidden name=key value="web:{secrets.token_urlsafe(18)}"><button class=main>Tasdiqlash</button>'
                        f'<a href="/users/{tg_id}">Bekor qilish</a></form></div>', request["s"], "/users")
        if not re.fullmatch(r"web:[\w-]{24}", key, re.ASCII):
            raise web.HTTPBadRequest
        res = await grant_bonus(key, tg_id, amount, request["s"]["tg"])
        raise web.HTTPSeeOther(f"/users/{tg_id}?done={res}")

    async def finance_view(request, msg: str = "", status: int = 200):
        conn = get_conn()
        f = await admin.finance(conn)
        names = {"today": "Bugun", "week": "7 kun", "month": "30 kun", "all": "Jami"}
        rows = [[names[p], money(f[p][0]), money(f[p][1]), f"<b>{money(f[p][2])}</b>"] for p in names]
        exps = [[when(x["ts"]), e(x["note"]), money(x["amount"]),
                 f'<form method=post action="/expenses/{x["id"]}/delete">{csrf(request["s"])}<button class=link>O\'chirish</button></form>']
                for x in await admin.last_expenses(conn, 100)]
        tiles = "".join([tile("Pullik band qilishlar", f["booked_n"], f"{money(f['booked'])} so'm"), tile("Berilgan bonus", money(f["bonus"]), "so'm"),
                         tile("Mijozlar balansida", money(f["left"]), "so'm, ishlatilmagan")])
        return page("Tushum va foyda",
                    msg + f"<div class=card>{table(['Davr', '#Tushum', '#Xarajat', '#Foyda'], rows)}"
                    "<p class=mute>So'mda. Foyda = tushum − xarajat. Adminlarning to'lovlari va bonuslar tushumga kirmaydi.</p></div>"
                    f"<div class=tiles>{tiles}</div><div class=card><h2>Xarajatlar</h2><form method=post action=/expenses class=row>{csrf(request['s'])}"
                    "<input name=amount required inputmode=numeric placeholder=60000 aria-label=Summa><input name=note required maxlength=60 placeholder=server aria-label=Izoh>"
                    f"<button class=main>Qo'shish</button></form>{table(['Vaqt', 'Izoh', '#Summa', ''], exps, 'Xarajatlar yozilmagan.')}</div>",
                    request["s"], "/finance", status)

    @routes.get("/finance")
    async def finance(request):
        return await finance_view(request)

    @routes.post("/expenses")
    async def expense_add(request):
        form = await request.post()
        amount, text = billing.parse_topup(str(form.get("amount", ""))), " ".join(str(form.get("note", "")).split())[:60]
        if not amount or not text:
            return await finance_view(request, note(f"Summa ({money(billing.MIN_TOPUP)} dan {money(billing.MAX_TOPUP)} gacha) va izoh yozing."), 400)
        await admin.add_expense(get_conn(), amount, text)
        raise web.HTTPSeeOther("/finance")

    @routes.post(r"/expenses/{id:\d{1,18}}/delete")
    async def expense_delete(request):
        await admin.delete_expense(get_conn(), int(request.match_info["id"]))
        raise web.HTTPSeeOther("/finance")

    @routes.get("/events")
    async def events(request):
        return page("Amallar", f"<div class=card>{events_table(await admin.events(get_conn(), 200))}</div>", request["s"], "/events")

    @routes.get("/logs")
    async def logs(request):
        errors = request.query.get("errors") == "1"
        text = admin.read_log(errors, size=30_000, limit=300)
        tabs = ('<a href="/logs">Hammasi</a> · <b>Xatolar</b>' if errors else '<b>Hammasi</b> · <a href="/logs?errors=1">Xatolar</a>')
        return page("Loglar", f"<p>{tabs}</p><div class=card>" + (f"<pre>{e(text)}</pre>" if text else "<p class=mute>Hozircha bo'sh.</p>") + "</div>",
                    request["s"], "/logs")

    app = web.Application(middlewares=[guard], client_max_size=16 * 1024)
    app.add_routes(routes)
    return app


async def start(get_conn, grant_bonus) -> web.AppRunner:
    # access_log o'chiq: kirish havolasidagi token logga tushmasin
    runner = web.AppRunner(create_app(get_conn, grant_bonus), access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", WEB_PORT).start()
    except BaseException:
        await runner.cleanup()
        raise
    log.info("admin site on 127.0.0.1:%s", WEB_PORT)
    return runner
