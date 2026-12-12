"""Admin xabarini hamma foydalanuvchiga tarqatish.

Admin botga yuborgan xabar (matn, rasm, video, fayl) har bir foydalanuvchiga nusxa (copy_message) bo'lib ketadi.
Kimga yuborilgani bazaga yoziladi: bot o'rtada qayta ishga tushsa, qolganlarga davom etadi, hech kimga ikki marta ketmaydi.
"""
import asyncio
import logging
import time

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter

import db
from config import ADMIN_IDS
from i18n import tr

log = logging.getLogger(__name__)

GAP = 0.1          # xabarlar orasidagi pauza, soniya: ~10 ta/s, Telegram cheklovidan (30 ta/s) ancha past
TRIES = 3          # tarmoq xatosida bitta foydalanuvchiga urinishlar soni
_task: asyncio.Task | None = None


async def recipients(conn) -> list[int]:
    """Botga /start bosgan hamma, adminlar va xizmat yozuvisiz."""
    rows = await db.fetchall(conn, "SELECT tg_id FROM users WHERE tg_id>0 ORDER BY tg_id")
    return [r["tg_id"] for r in rows if r["tg_id"] not in ADMIN_IDS]


async def current(conn):
    return await db.fetchone(conn, "SELECT * FROM broadcasts WHERE status='sending' ORDER BY id LIMIT 1")


async def progress(conn, bc_id: int) -> tuple[int, int]:
    """(yuborilganlar, jami qabul qiluvchilar)."""
    row = await db.fetchone(conn, "SELECT COUNT(*) n FROM broadcast_sent WHERE bc_id=?", (bc_id,))
    return row["n"], len(await recipients(conn))


async def create(conn, admin_id: int, chat_id: int, msg_id: int) -> str:
    """ok | busy (boshqasi ketyapti) | duplicate (shu xabar allaqachon tarqatilgan)."""
    if await current(conn):
        return "busy"
    cur = await conn.execute("INSERT OR IGNORE INTO broadcasts (admin_id, chat_id, msg_id, status, created) "
                             "VALUES (?, ?, ?, 'sending', ?)", (admin_id, chat_id, msg_id, time.time()))
    await conn.commit()
    return "ok" if cur.rowcount else "duplicate"


def start(conn, bot: Bot):
    """Tugallanmagan tarqatishni fonda boshlaydi (yoki davom ettiradi). Bittadan ortiq ishlamaydi."""
    global _task
    if _task and not _task.done():
        return
    _task = asyncio.create_task(run(conn, bot))


async def send_one(bot: Bot, b, tg_id: int) -> str:
    """ok | blocked | failed | lost (asl xabar o'chirilgan)."""
    for i in range(TRIES):
        try:
            await bot.copy_message(tg_id, b["chat_id"], b["msg_id"])
            return "ok"
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 1)
        except TelegramForbiddenError:
            return "blocked"
        except TelegramBadRequest as e:
            return "lost" if "message to copy not found" in str(e).lower() else "failed"
        except Exception as e:
            log.warning("broadcast tg=%s: %s", tg_id, type(e).__name__)
            await asyncio.sleep(5 * (i + 1))
    return "failed"


async def run(conn, bot: Bot):
    try:
        while b := await current(conn):
            done = {r["tg_id"] for r in await db.fetchall(conn, "SELECT tg_id FROM broadcast_sent WHERE bc_id=?", (b["id"],))}
            status = "done"
            for tg_id in await recipients(conn):
                if tg_id in done:
                    continue
                res = await send_one(bot, b, tg_id)
                if res == "lost":
                    status = "lost"
                    break
                await conn.execute("INSERT OR IGNORE INTO broadcast_sent (bc_id, tg_id, result) VALUES (?, ?, ?)",
                                   (b["id"], tg_id, res))
                await conn.commit()
                await asyncio.sleep(GAP)
            await conn.execute("UPDATE broadcasts SET status=?, finished=? WHERE id=?", (status, time.time(), b["id"]))
            await conn.commit()
            await report(conn, bot, b, status)
    except asyncio.CancelledError:
        raise
    except Exception:
        log.exception("broadcast")


async def report(conn, bot: Bot, b, status: str):
    rows = {r["result"]: r["n"] for r in await db.fetchall(
        conn, "SELECT result, COUNT(*) n FROM broadcast_sent WHERE bc_id=? GROUP BY result", (b["id"],))}
    log.info("broadcast %s %s: %s", b["id"], status, rows)
    lang = await db.get_lang(conn, b["admin_id"]) or "uz"
    text = tr(lang, "bc_report", ok=rows.get("ok", 0), blocked=rows.get("blocked", 0), failed=rows.get("failed", 0))
    if status == "lost":
        text = tr(lang, "bc_lost") + "\n\n" + text
    try:
        await bot.send_message(b["admin_id"], text, reply_to_message_id=b["msg_id"], allow_sending_without_reply=True)
    except Exception as e:
        log.warning("broadcast report: %s", type(e).__name__)
