# ============================================================
#  TechHub KG — keyboards/admin.py
# ============================================================

from aiogram.types import ReplyKeyboardMarkup, KeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder


def admin_menu_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="📊 Статистика"),     KeyboardButton(text="📦 Остатки")],
        [KeyboardButton(text="➕ Добавить товар"),  KeyboardButton(text="✏️ Изменить товар")],
        [KeyboardButton(text="🛒 Заказы"),         KeyboardButton(text="👥 Пользователи")],
        [KeyboardButton(text="⭐ Отзывы"),         KeyboardButton(text="👥 Рефералы")],
        [KeyboardButton(text="⚡ Флэш-продажа"),   KeyboardButton(text="🔴 Остановить флэш")],
        [KeyboardButton(text="📤 Автопостинг"),    KeyboardButton(text="📢 Рассылка")],
        [KeyboardButton(text="💎 VIP управление"), KeyboardButton(text="📈 Аналитика")],
        [KeyboardButton(text="🏠 Выход")],
    ], resize_keyboard=True)


def cancel_admin_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="❌ Отмена")]],
        resize_keyboard=True)


def categories_select_kb():
    from database.seed import CATEGORIES
    builder = InlineKeyboardBuilder()
    for key, name in CATEGORIES.items():
        builder.button(text=name, callback_data=f"setcat:{key}")
    builder.adjust(2)
    return builder.as_markup()


def order_action_kb(order_id: int, buyer_id: int):
    builder = InlineKeyboardBuilder()
    builder.button(
        text="🚚 В доставку",
        callback_data=f"adm_ord:delivery:{order_id}:{buyer_id}")
    builder.button(
        text="❌ Оплата не пришла",
        callback_data=f"adm_ord:cancel:{order_id}:{buyer_id}")
    builder.button(
        text="💬 Написать",
        url=f"tg://user?id={buyer_id}")
    builder.adjust(2, 1)
    return builder.as_markup()


def orders_filter_kb():
    builder = InlineKeyboardBuilder()
    builder.button(text="💳 Ждут оплату", callback_data="adm_orders:pending_payment")
    builder.button(text="🆕 Новые",       callback_data="adm_orders:new")
    builder.button(text="🚚 Доставка",   callback_data="adm_orders:delivery")
    builder.button(text="✅ Выполненные", callback_data="adm_orders:done")
    builder.button(text="❌ Отменённые",  callback_data="adm_orders:cancelled")
    builder.button(text="📋 Все",         callback_data="adm_orders:all")
    builder.adjust(2, 2, 2)
    return builder.as_markup()


def vip_confirm_kb(payment_id: int, tg_id: int, months: int):
    builder = InlineKeyboardBuilder()
    builder.button(
        text="✅ Оплата прошла",
        callback_data=f"vip_ok:{payment_id}:{tg_id}:{months}")
    builder.button(
        text="❌ Оплата не прошла",
        callback_data=f"vip_fail:{payment_id}:{tg_id}")
    builder.adjust(1)
    return builder.as_markup()


def vip_grant_months_kb():
    builder = InlineKeyboardBuilder()
    builder.button(text="1 месяц",    callback_data="vip_gm:1")
    builder.button(text="3 месяца",   callback_data="vip_gm:3")
    builder.button(text="12 месяцев", callback_data="vip_gm:12")
    builder.button(text="♾ Навсегда", callback_data="vip_gm:9999")
    builder.adjust(2)
    return builder.as_markup()


def flash_stop_kb(flash_list: list):
    builder = InlineKeyboardBuilder()
    for f in flash_list:
        builder.button(
            text=f"❌ Стоп: {f[1]} (-{f[4]}%)",
            callback_data=f"flash_stop:{f[0]}")
    builder.adjust(1)
    return builder.as_markup()
