# ============================================================
#  TechHub KG — handlers/start.py
# ============================================================

import logging
from typing import Optional, Union

from aiogram import Dispatcher, F, Bot
from aiogram.filters import CommandStart
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext

from database import db
from keyboards.user import main_menu_kb, phone_kb
from config import REFERRAL_BONUS

log = logging.getLogger(__name__)


async def cmd_start(message: Message, state: FSMContext, bot: Bot):
    await state.clear()
    user = message.from_user
    if user is None:
        log.warning("cmd_start: message.from_user is None")
        return

    existing = await db.user_get(user.id)
    is_new = not existing

    await db.user_save(
        user.id, user.username or "",
        user.first_name or "", user.last_name or "")

    args = (message.text or "").split()

    # ── Deep link ────────────────────────────────────────────
    if len(args) > 1:
        param = args[1].lower()

        # Реферальная ссылка
        if param.startswith("ref_") and is_new:
            try:
                referrer_id = int(param[4:])
                if referrer_id != user.id:
                    ok = await db.referral_add(referrer_id, user.id)
                    if ok:
                        granted = await db.referral_give_bonus(
                            referrer_id, user.id, REFERRAL_BONUS,
                            "Реферальный бонус за приглашённого друга")
                        if granted:
                            try:
                                await bot.send_message(
                                    referrer_id,
                                    f"🎉 <b>Новый друг по твоей ссылке зарегистрировался!</b>\n\n"
                                    f"На твой аккаунт уже начислена выгода "
                                    f"<b>{REFERRAL_BONUS:,} сом</b> на следующий заказ в TechHub KG.",
                                    parse_mode="HTML")
                            except Exception:
                                pass
            except (ValueError, IndexError):
                pass

        # Ссылка на товар
        else:
            row = await db.product_get(param)
            if row and row[8]:  # available
                if is_new:
                    await message.answer(
                        f"✨ <b>Добро пожаловать в TechHub KG</b>\n\n"
                        f"<b>{user.first_name}</b>, ты открыл товар по прямой ссылке.\n"
                        f"Ниже уже подготовили его карточку со всеми деталями:",
                        parse_mode="HTML",
                        reply_markup=main_menu_kb())

                from keyboards.user import product_card_kb
                from services.catalog_service import format_card
                text = format_card(row)
                kb   = await product_card_kb(param, row[3], user.id, row=row)
                if row[7]:
                    await message.answer_photo(
                        row[7], caption=text,
                        parse_mode="HTML", reply_markup=kb)
                else:
                    await message.answer(text, parse_mode="HTML", reply_markup=kb)

                if is_new:
                    await message.answer(
                        "📱 Оставь номер, чтобы мы могли быстро подтвердить заказ и доставку:",
                        reply_markup=phone_kb())
                await db.event_log(user.id, "deeplink_product", {"pid": param})
                return

    # ── Обычный старт ────────────────────────────────────────
    if is_new:
        await message.answer(
            f"✨ <b>Добро пожаловать в TechHub KG</b>\n\n"
            f"<b>{user.first_name}</b>, здесь удобно подбирать комплектующие,"
            f" быстро оформлять заказ и получать понятную поддержку после покупки.\n\n"
            f"Что у нас есть:\n"
            f"🎮 Видеокарты\n"
            f"💾 Процессоры\n"
            f"🖥 Материнские платы\n"
            f"⚡ ОЗУ, SSD, БП, корпуса и охлаждение\n\n"
            f"🛡 Гарантия на товары\n"
            f"🚚 Доставка по Бишкеку и по КР\n"
            f"🤝 Помощь с подбором и совместимостью\n\n"
            f"Оставь номер, чтобы мы могли быстрее подтвердить заказ:",
            parse_mode="HTML",
            reply_markup=phone_kb())
        await db.event_log(user.id, "new_user")
    else:
        await message.answer(
            f"👋 <b>{user.first_name}</b>, рады видеть тебя снова!\n\n"
            f"TechHub KG уже готов к новым заказам. Выбери нужный раздел ниже:",
            parse_mode="HTML",
            reply_markup=main_menu_kb())
        await db.event_log(user.id, "return_visit")


async def got_contact(message: Message):
    contact = message.contact
    if contact is None or contact.phone_number is None or message.from_user is None:
        log.warning("got_contact: missing contact or from_user")
        return

    phone = contact.phone_number
    await db.user_set_phone(message.from_user.id, phone)
    await message.answer(
        "✅ Номер сохранён. Теперь можно быстро оформить заказ.\n\nВыбери нужный раздел ниже:",
        reply_markup=main_menu_kb())


async def skip_phone(message: Message):
    await message.answer(
        "Хорошо, номер можно добавить позже.\n\nОсновные разделы уже доступны:",
        reply_markup=main_menu_kb())


async def back_to_main(
    callback_or_message: Union[Message, CallbackQuery],
    state: Optional[FSMContext] = None,
):
    if state is not None:
        await state.clear()

    if isinstance(callback_or_message, CallbackQuery):
        msg = callback_or_message.message
        if msg is not None and isinstance(msg, Message):
            try:
                await msg.delete()
            except Exception:
                pass
            await msg.answer("🏠 <b>Главное меню TechHub KG</b>", parse_mode="HTML", reply_markup=main_menu_kb())
        else:
            await callback_or_message.answer("Главное меню открыто")
    else:
        await callback_or_message.answer("🏠 <b>Главное меню TechHub KG</b>", parse_mode="HTML", reply_markup=main_menu_kb())


def register(dp: Dispatcher):
    dp.message.register(cmd_start, CommandStart())
    dp.message.register(got_contact, F.contact)
    dp.message.register(skip_phone, F.text == "⏭ Пропустить")
