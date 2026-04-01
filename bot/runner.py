import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from config import BOT_TOKEN, VIP_QR_CODE
from database import db
from middlewares import ProtectionMiddleware, ThrottleMiddleware
from handlers import register_all
from handlers.background import start_all

log = logging.getLogger(__name__)


async def _bot_main():
    if not BOT_TOKEN or BOT_TOKEN == "ВСТАВЬ_ТОКЕН_СЮДА":
        log.error("BOT_TOKEN не заполнен в .env!")
        return
    await db.init()
    seeded = await db.vip_qr_seed_from_env(VIP_QR_CODE)
    if seeded:
        log.info("QR код перенесён в БД.")
    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    dp.message.middleware(ThrottleMiddleware(rate=0.4))
    dp.message.outer_middleware(ProtectionMiddleware())
    register_all(dp)
    tasks = start_all(bot)
    info = await bot.get_me()
    log.info(f"✅ TechHub KG v5.0 — @{info.username}")
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        for t in tasks:
            t.cancel()
        await bot.session.close()


def run_bot():
    try:
        asyncio.run(_bot_main())
    except Exception as e:
        log.error(f"Bot error: {e}")
