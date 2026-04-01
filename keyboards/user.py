# ============================================================
#  TechHub KG — keyboards/user.py
# ============================================================

from aiogram.types import (
    ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder
from database.seed import CATEGORIES
from utils.helpers import fmt
from config import ADMIN_USERNAME


def main_menu_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="🗂 Каталог"),    KeyboardButton(text="🔍 Поиск")],
        [KeyboardButton(text="🛒 Корзина"),    KeyboardButton(text="💡 Подбор по бюджету")],
        [KeyboardButton(text="📋 Мои заказы"), KeyboardButton(text="💎 VIP")],
        [KeyboardButton(text="👥 Рефералка"),  KeyboardButton(text="📞 Связаться")],
        [KeyboardButton(text="ℹ️ О нас")],
    ], resize_keyboard=True)


def phone_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="📱 Поделиться номером", request_contact=True)],
        [KeyboardButton(text="⏭ Пропустить")],
    ], resize_keyboard=True)


def location_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="📍 Отправить геолокацию", request_location=True)],
        [KeyboardButton(text="✏️ Ввести адрес вручную")],
        [KeyboardButton(text="❌ Отмена")],
    ], resize_keyboard=True)


def cancel_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="❌ Отмена")]],
        resize_keyboard=True)


def categories_kb(products: list) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for key, name in CATEGORIES.items():
        count = sum(1 for p in products if p[3] == key)
        if count:
            builder.button(
                text=f"{name} • {count}",
                callback_data=f"cat:{key}")
    builder.adjust(2)
    return builder.as_markup()


def products_list_kb(items: list, category: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for row in items:
        builder.button(
            text=f"{row[2]} · {fmt(row[4])} сом",
            callback_data=f"prod:{row[1]}")
    builder.button(text="◀️ К категориям", callback_data="back_cats")
    builder.adjust(1)
    return builder.as_markup()


async def product_card_kb(pid: str, category: str,
                          tg_id: int, row=None) -> InlineKeyboardMarkup:
    from database import db
    if row is None:
        row = await db.product_get(pid)
    watching = await db.watch_exists(tg_id, pid)
    w_text = "🔔 Цена под контролем" if watching else "🔔 Следить за ценой"
    orderable = db.product_is_orderable(row)
    builder = InlineKeyboardBuilder()
    if orderable:
        builder.button(text="🛍 В корзину",     callback_data=f"addcart:{pid}")
        builder.button(text="⚡ Купить сейчас", callback_data=f"order1:{pid}")
    else:
        builder.button(text="⏳ Сейчас нет в наличии", callback_data="cart_ignore")
    builder.button(text=w_text,              callback_data=f"watch:{pid}")
    builder.button(text="⚖️ Сравнить",       callback_data=f"cmp:{pid}")
    builder.button(text="◀️ К категории",    callback_data=f"cat:{category}")
    builder.button(text="🏠 Главное меню",   callback_data="main_menu")
    builder.adjust(2 if orderable else 1, 1, 1, 2)
    return builder.as_markup()


def cart_kb(items: list, total: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for pid, qty, p in items:
        name_short = p[2][:22]
        builder.row(
            InlineKeyboardButton(text="➖", callback_data=f"cdec:{pid}"),
            InlineKeyboardButton(
                text=f"{qty} × {fmt(p[4])} сом",
                callback_data="cart_ignore"),
            InlineKeyboardButton(text="➕", callback_data=f"cinc:{pid}"),
        )
        builder.row(
            InlineKeyboardButton(
                text=f"🗑 Удалить {name_short}",
                callback_data=f"cdel:{pid}")
        )
    builder.row(InlineKeyboardButton(
        text=f"💳 Оформить заказ · {fmt(total)} сом",
        callback_data="checkout"))
    builder.row(InlineKeyboardButton(
        text="🗑 Очистить корзину",
        callback_data="cart_clear"))
    builder.row(InlineKeyboardButton(
        text="🛍 Продолжить покупки",
        callback_data="back_cats"))
    return builder.as_markup()


def cart_empty_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🛍 Перейти в каталог", callback_data="back_cats")
    return builder.as_markup()


def vip_buy_kb(p1m, p3m, p12m) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text=f"1 месяц · {fmt(p1m)} сом",
                   callback_data="vip_order:1")
    builder.button(
        text=f"3 месяца · {fmt(p3m)} сом (-{fmt(p1m*3 - p3m)})",
        callback_data="vip_order:3")
    builder.button(
        text=f"12 месяцев · {fmt(p12m)} сом (-{fmt(p1m*12 - p12m)})",
        callback_data="vip_order:12")
    builder.adjust(1)
    return builder.as_markup()


def order_payment_kb(order_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="✅ Я оплатил",
        callback_data=f"order_paid:{order_id}")
    if ADMIN_USERNAME:
        builder.button(
            text="💬 Менеджер",
            url=f"https://t.me/{ADMIN_USERNAME.lstrip('@')}")
    builder.adjust(1)
    return builder.as_markup()


def review_stars_kb(order_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for i in range(1, 6):
        builder.button(
            text="⭐" * i,
            callback_data=f"rev_stars:{order_id}:{i}")
    builder.adjust(5)
    return builder.as_markup()
# coding_by_GVNZO