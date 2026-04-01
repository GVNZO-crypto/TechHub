# ============================================================
#  TechHub KG — handlers/referral.py
# ============================================================

from aiogram import Dispatcher, F, Bot
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton

from database import db
from keyboards.user import main_menu_kb
from utils.helpers import fmt
from config import REFERRAL_BONUS


async def referral_page(message: Message, bot: Bot):
    if message.from_user is None:
        return
    tg_id = message.from_user.id
    bot_info = await bot.get_me()
    link = f"https://t.me/{bot_info.username}?start=ref_{tg_id}"
    total, bonused = await db.referral_stats(tg_id)
    balance = await db.discount_balance(tg_id)
    disc_line = (
        f"\n💰 Доступный баланс скидки: <b>{fmt(balance)} сом</b>"
        if balance else "\n💰 Активных скидок сейчас нет")

    await message.answer(
        f"👥 <b>Реферальный клуб TechHub</b>\n\n"
        f"Приглашай друзей в магазин и получай бонусы на будущие заказы.\n\n"
        f"За каждого нового пользователя по твоей ссылке начисляется\n"
        f"<b>{fmt(REFERRAL_BONUS)} сом</b> выгоды.\n\n"
        f"🔗 Твоя персональная ссылка:\n<code>{link}</code>\n\n"
        f"📊 <b>Статистика:</b>\n"
        f"· Приглашено: <b>{total}</b> чел.\n"
        f"· Бонусов получено: <b>{bonused}</b>\n"
        f"· Накоплено выгоды: <b>{fmt(bonused * REFERRAL_BONUS)} сом</b>"
        f"{disc_line}",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(
                text="📤 Поделиться и пригласить",
                url=(f"https://t.me/share/url?url={link}"
                     f"&text=Купи+комплектующие+для+ПК+в+TechHub+KG"
                     f"+—+гарантия+и+доставка+по+КР!"))
        ]]))
    await db.event_log(tg_id, "referral_page")


def register(dp: Dispatcher):
    dp.message.register(referral_page, F.text == "👥 Рефералка")
