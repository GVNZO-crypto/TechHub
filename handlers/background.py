# ============================================================
#  TechHub KG — handlers/background.py
#  Фоновые задачи: ежедневный отчёт, флэш-таймер,
#  автопостинг, VIP ранние анонсы, VIP истечение
# ============================================================

import asyncio
import logging
from datetime import datetime, timedelta

from aiogram import Bot
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from database import db
from utils.helpers import fmt, stock_label
from config import ADMIN_ID, CHANNEL_ID, VIP_DISCOUNT

log = logging.getLogger(__name__)


async def daily_report(bot: Bot):
    """Каждый день в 21:00 отправляет отчёт админу"""
    while True:
        now = datetime.now()
        target = now.replace(hour=21, minute=0, second=0, microsecond=0)
        if now >= target:
            target += timedelta(days=1)
        await asyncio.sleep((target - now).total_seconds())

        try:
            u_total = await db.users_count()
            u_new = await db.users_new_today()
            orders_today = await db.orders_today()
            if not orders_today or len(orders_today) < 2:
                o_cnt, revenue = 0, 0
            else:
                o_cnt, revenue = orders_today

            new_ords = list(await db.orders_get(status="new", limit=100) or [])
            low = list(await db.products_low_stock(threshold=2) or [])

            reviews_avg = await db.reviews_avg()
            if not reviews_avg or len(reviews_avg) < 2:
                avg, cnt = 0, 0
            else:
                avg, cnt = reviews_avg

            vip_cnt = len(list(await db.vip_active_list() or []))

            low_text = ""
            if low:
                low_text = "\n\n⚠️ <b>Заканчивается:</b>\n" + "\n".join(
                    f"· {p[2]} — {p[6]} шт." for p in low[:5])

            await bot.send_message(
                ADMIN_ID,
                f"📊 <b>Ежедневный отчёт TechHub KG</b>\n"
                f"📅 {datetime.now().strftime('%d.%m.%Y')}\n\n"
                f"👥 Пользователей: <b>{u_total}</b> (+{u_new} сегодня)\n"
                f"💎 VIP активных: <b>{vip_cnt}</b>\n\n"
                f"🛒 Заказов сегодня: <b>{o_cnt}</b>\n"
                f"💰 Выручка: <b>{fmt(int(revenue))} сом</b>\n"
                f"🆕 Необработанных: <b>{len(new_ords)}</b>\n\n"
                f"⭐ Рейтинг: <b>"
                f"{f'{avg:.1f}/5 ({cnt} отз.)' if cnt else '—'}</b>"
                f"{low_text}",
                parse_mode="HTML")
        except Exception as e:
            log.error(f"daily_report error: {e}")


async def flash_watcher(bot: Bot):
    """Каждую минуту завершает истёкшие флэш-распродажи"""
    while True:
        await asyncio.sleep(60)
        try:
            expired = await db.flash_expired()
            for f in expired:
                flash_id = f[0]
                result   = await db.flash_end(flash_id)
                if result:
                    pid, old_price = result
                    await db.product_update_price(pid, old_price)
                    row = await db.product_get(pid)
                    name = row[2] if row else pid
                    if CHANNEL_ID:
                        try:
                            bot_info = await bot.get_me()
                            await bot.send_message(
                                CHANNEL_ID,
                                f"⏰ <b>Flash Offer завершён</b>\n\n"
                                f"🖥 <b>{name}</b>\n"
                                f"💰 Цена вернулась к <b>{fmt(old_price)} сом</b>\n\n"
                                f"https://t.me/{bot_info.username}",
                                parse_mode="HTML")
                        except Exception as e:
                            log.warning(f"flash end channel post: {e}")
                    log.info(f"Flash {flash_id} завершён автоматически")
        except Exception as e:
            log.error(f"flash_watcher error: {e}")


async def autopost_worker(bot: Bot):
    """Каждую минуту проверяет запланированные посты"""
    # Добавляем небольшой сдвиг чтобы не постить дважды сразу
    await asyncio.sleep(30)
    while True:
        await asyncio.sleep(60)
        try:
            pending = await db.autopost_pending()
            for item in pending:
                post_id = item[0]
                pid     = item[1]
                row     = await db.product_get(pid)
                if not row:
                    await db.autopost_done(post_id)
                    continue
                if not CHANNEL_ID:
                    continue

                bot_info = await bot.get_me()
                from database.seed import CATEGORIES
                cat = CATEGORIES.get(row[3], row[3])
                post_text = (
                    f"🖥 <b>{row[2]}</b>\n\n"
                    f"🏷 Категория: {cat}\n"
                    f"⚙️ {row[5]}\n"
                    f"{stock_label(row[6])}\n\n"
                    f"💰 Цена сегодня: <b>{fmt(row[4])} сом</b>\n"
                    f"🛡 Гарантия · 🚚 Доставка по КР"
                )
                order_kb = InlineKeyboardMarkup(inline_keyboard=[[
                    InlineKeyboardButton(
                        text="🛍 Открыть товар",
                        url=f"https://t.me/{bot_info.username}?start={pid}")
                ]])
                try:
                    if row[7]:
                        msg = await bot.send_photo(
                            CHANNEL_ID, row[7],
                            caption=post_text,
                            parse_mode="HTML",
                            reply_markup=order_kb)
                    else:
                        msg = await bot.send_message(
                            CHANNEL_ID, post_text,
                            parse_mode="HTML",
                            reply_markup=order_kb)
                    await db.autopost_done(post_id, msg.message_id)
                    await bot.send_message(
                        ADMIN_ID,
                        f"📤 Автопост опубликован!\n"
                        f"Товар: <b>{row[2]}</b>",
                        parse_mode="HTML")
                    log.info(f"Autopost {post_id} ({pid}) опубликован")
                except Exception as e:
                    log.error(f"Autopost {post_id} error: {e}")
        except Exception as e:
            log.error(f"autopost_worker error: {e}")


async def vip_early_worker(bot: Bot):
    """Рассылает ранние анонсы VIP пользователям"""
    while True:
        await asyncio.sleep(60)
        try:
            pending = await db.vip_early_pending()
            for item in pending:
                post_id = item[0]
                pid     = item[1]
                row     = await db.product_get(pid)
                if not row:
                    await db.vip_early_sent(post_id)
                    continue

                bot_info  = await bot.get_me()
                vip_price = int(row[4] * (1 - VIP_DISCOUNT / 100))
                text = (
                    f"⚡ <b>VIP Early Access</b>\n\n"
                    f"Эта позиция появится в публичном канале только через 24 часа.\n"
                    f"Ты видишь её раньше остальных.\n\n"
                    f"🖥 <b>{row[2]}</b>\n"
                    f"⚙️ {row[5]}\n"
                    f"{stock_label(row[6])}\n\n"
                    f"💰 Обычная цена: <s>{fmt(row[4])} сом</s>\n"
                    f"💎 Твоя VIP цена: <b>{fmt(vip_price)} сом</b> "
                    f"(-{VIP_DISCOUNT}%)\n\n"
                    f"👇 Открой товар и оформи заказ первым."
                )
                order_kb = InlineKeyboardMarkup(inline_keyboard=[[
                    InlineKeyboardButton(
                        text="⚡ Открыть первым",
                        url=f"https://t.me/{bot_info.username}?start={pid}")
                ]])

                vip_users = await db.vip_active_list()
                sent = 0
                for v in vip_users:
                    try:
                        if row[7]:
                            await bot.send_photo(
                                v[1], row[7], caption=text,
                                parse_mode="HTML", reply_markup=order_kb)
                        else:
                            await bot.send_message(
                                v[1], text,
                                parse_mode="HTML", reply_markup=order_kb)
                        sent += 1
                    except Exception:
                        pass
                    await asyncio.sleep(0.05)

                await db.vip_early_sent(post_id)
                log.info(f"VIP early {pid}: {sent} пользователей")
        except Exception as e:
            log.error(f"vip_early_worker error: {e}")


async def vip_expiry_worker(bot: Bot):
    """Каждый час, в 10:00 уведомляет об истекающем VIP"""
    while True:
        await asyncio.sleep(3600)
        try:
            if datetime.now().hour != 10:
                continue
            expiring = await db.vip_expiring(days=3)
            from keyboards.user import vip_buy_kb
            from config import VIP_PRICE_1M, VIP_PRICE_3M, VIP_PRICE_12M
            for v in expiring:
                exp  = datetime.strptime(v[4], "%Y-%m-%d %H:%M")
                days = (exp - datetime.now()).days
                try:
                    await bot.send_message(
                        v[1],
                        f"⏰ <b>VIP скоро завершится</b>\n\n"
                        f"До окончания осталось: <b>{days} дн.</b>\n"
                        f"Дата завершения: {exp.strftime('%d.%m.%Y')}\n\n"
                        f"Продли доступ, чтобы сохранить скидки и ранний доступ:",
                        parse_mode="HTML",
                        reply_markup=vip_buy_kb(
                            VIP_PRICE_1M, VIP_PRICE_3M, VIP_PRICE_12M))
                except Exception:
                    pass
        except Exception as e:
            log.error(f"vip_expiry_worker error: {e}")


def start_all(bot: Bot) -> list:
    """Запускает все фоновые задачи, возвращает список"""
    return [
        asyncio.create_task(daily_report(bot)),
        asyncio.create_task(flash_watcher(bot)),
        asyncio.create_task(autopost_worker(bot)),
        asyncio.create_task(vip_early_worker(bot)),
        asyncio.create_task(vip_expiry_worker(bot)),
    ]
