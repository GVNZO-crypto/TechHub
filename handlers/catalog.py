# ============================================================
#  TechHub KG — handlers/catalog.py
# ============================================================

from aiogram import Dispatcher, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext

from database import db
from database.seed import CATEGORIES
from keyboards.user import (
    categories_kb, products_list_kb, product_card_kb,
    main_menu_kb, cancel_kb,
)
from services.catalog_service import format_card
from aiogram.fsm.state import State, StatesGroup


class CompareState(StatesGroup):
    second = State()


def _cb_message(callback: CallbackQuery) -> Message | None:
    return callback.message if isinstance(callback.message, Message) else None


async def show_catalog(message: Message):
    if message.from_user is None:
        return
    products = list(await db.products_all())
    await message.answer(
        "🗂 <b>Каталог TechHub</b>\n\nВыбери категорию и открой подборку актуальных товаров:",
        parse_mode="HTML",
        reply_markup=categories_kb(products))
    await db.event_log(message.from_user.id, "catalog_open")


async def back_to_cats(callback: CallbackQuery):
    products = list(await db.products_all())
    msg = _cb_message(callback)
    if msg is not None:
        try:
            await msg.edit_text(
                "🗂 <b>Каталог TechHub</b>\n\nВыбери категорию и открой подборку актуальных товаров:",
                parse_mode="HTML",
                reply_markup=categories_kb(products))
        except Exception:
            await msg.answer(
                "🗂 <b>Каталог TechHub</b>\n\nВыбери категорию и открой подборку актуальных товаров:",
                parse_mode="HTML",
                reply_markup=categories_kb(products))
    else:
        await callback.answer("Каталог открыт")
        return
    await callback.answer()


async def show_category(callback: CallbackQuery):
    if not callback.data:
        return
    parts = callback.data.split(":")
    if len(parts) < 2:
        return
    category = parts[1]
    cat_name = CATEGORIES.get(category, category)
    items = list(await db.products_all(category=category))
    if not items:
        await callback.answer("Пока нет доступных позиций в этой категории", show_alert=True)
        return
    msg = _cb_message(callback)
    if msg is not None:
        await msg.edit_text(
            f"{cat_name}\n\nВыбери товар, чтобы открыть подробную карточку:",
            parse_mode="HTML",
            reply_markup=products_list_kb(items, category))
    else:
        await callback.answer("Категория открыта")
        return
    await callback.answer()
    if callback.from_user is not None:
        await db.event_log(callback.from_user.id, "category_view",
                           {"category": category})


async def show_product(callback: CallbackQuery):
    if not callback.data:
        return
    parts = callback.data.split(":")
    if len(parts) < 2:
        return
    pid = parts[1]
    row = await db.product_get(pid)
    if not row:
        await callback.answer("Похоже, этого товара уже нет в каталоге", show_alert=True)
        return
    if not row[8]:
        await callback.answer("Товар временно скрыт из каталога", show_alert=True)
        return
    if callback.from_user is None:
        return
    msg = _cb_message(callback)
    text = format_card(row)
    kb = await product_card_kb(pid, row[3], callback.from_user.id, row=row)
    if row[7] and msg is not None:
        try:
            await msg.delete()
        except Exception:
            pass
        await msg.answer_photo(
            row[7], caption=text, parse_mode="HTML", reply_markup=kb)
    elif msg is not None:
        try:
            await msg.edit_text(
                text, parse_mode="HTML", reply_markup=kb)
        except Exception:
            await msg.answer(
                text, parse_mode="HTML", reply_markup=kb)
    else:
        await callback.answer("Открываю карточку товара")
        return
    await callback.answer()
    await db.event_log(callback.from_user.id, "product_view", {"pid": pid})


async def main_menu_cb(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    msg = _cb_message(callback)
    if msg is not None:
        try:
            await msg.delete()
        except Exception:
            pass
        await msg.answer(
            "🏠 <b>Главное меню TechHub KG</b>",
            parse_mode="HTML",
            reply_markup=main_menu_kb())
    else:
        await callback.answer("Главное меню открыто")
        return
    await callback.answer()


async def toggle_watch(callback: CallbackQuery):
    if not callback.data or callback.from_user is None:
        return
    parts = callback.data.split(":")
    if len(parts) < 2:
        return
    pid = parts[1]
    tg_id = callback.from_user.id
    row = await db.product_get(pid)
    if not row:
        await callback.answer("Похоже, этого товара уже нет в каталоге", show_alert=True)
        return
    exists = await db.watch_exists(tg_id, pid)
    if exists:
        await db.watch_remove(tg_id, pid)
        await callback.answer("🔕 Слежение за ценой отключено")
    else:
        await db.watch_add(tg_id, pid, row[4])
        from utils.helpers import fmt
        await callback.answer(
            f"🔔 Отлично, цена под контролем.\n"
            f"Как только стоимость снизится, сразу напишу.\n"
            f"Текущая цена: {fmt(row[4])} сом",
            show_alert=True)
    kb = await product_card_kb(pid, row[3], tg_id, row=row)
    msg = _cb_message(callback)
    if msg is not None:
        try:
            await msg.edit_reply_markup(reply_markup=kb)
        except Exception:
            pass


async def compare_start(callback: CallbackQuery, state: FSMContext):
    if not callback.data:
        return
    parts = callback.data.split(":")
    if len(parts) < 2:
        return
    pid = parts[1]
    row = await db.product_get(pid)
    if not row:
        await callback.answer("Похоже, этого товара уже нет в каталоге", show_alert=True)
        return
    await state.update_data(cmp_pid=pid)
    await state.set_state(CompareState.second)
    msg = _cb_message(callback)
    if msg is not None:
        await msg.answer(
            f"⚖️ <b>Сравнение товаров</b>\n\n"
            f"Первый товар: <b>{row[2]}</b>\n\n"
            f"Теперь введи название второго товара для сравнения:",
            parse_mode="HTML",
            reply_markup=cancel_kb())
    else:
        await callback.answer("Сравнение открыто")
        return
    await callback.answer()


async def compare_do(message: Message, state: FSMContext):
    text = message.text or ""
    if text == "❌ Отмена":
        await state.clear()
        await message.answer("Сравнение отменено.", reply_markup=main_menu_kb())
        return
    data = await state.get_data()
    await state.clear()
    cmp_pid = data.get("cmp_pid")
    if not isinstance(cmp_pid, str):
        await message.answer("Не удалось найти первый товар для сравнения.", reply_markup=main_menu_kb())
        return
    row1 = await db.product_get(cmp_pid)
    if not row1:
        await message.answer("Не удалось найти первый товар для сравнения.", reply_markup=main_menu_kb())
        return
    results = list(await db.products_search(text))
    if not results:
        await message.answer(
            f"Не удалось найти товар по запросу «{text}».",
            reply_markup=main_menu_kb())
        return
    row2 = results[0]
    from utils.helpers import fmt
    if row1[4] is None or row2[4] is None:
        await message.answer("Не удалось сравнить товары.", reply_markup=main_menu_kb())
        return
    diff = row2[4] - row1[4]
    diff_s = (f"+{fmt(diff)}" if diff > 0 else fmt(diff)) + " сом"
    diff_pct = int(abs(diff) / row1[4] * 100) if row1[4] else 0
    text = (
        f"⚖️ <b>Сравнение товаров</b>\n\n"
        f"{'─'*28}\n"
        f"<b>{row1[2]}</b>\n⚙️ {row1[5]}\n"
        f"📊 {row1[6]} шт.\n💰 <b>{fmt(row1[4])} сом</b>\n\n"
        f"{'─'*28}\n"
        f"<b>{row2[2]}</b>\n⚙️ {row2[5]}\n"
        f"📊 {row2[6]} шт.\n💰 <b>{fmt(row2[4])} сом</b>\n\n"
        f"{'─'*28}\n"
        f"Разница в цене: <b>{diff_s}</b> ({diff_pct}%)"
    )
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    if db.product_is_orderable(row1):
        builder.button(
            text=f"🛒 {row1[2][:25] if row1[2] else 'товар'}",
            callback_data=f"addcart:{row1[1]}")
    else:
        builder.button(
            text=f"⏳ {row1[2][:22] if row1[2] else 'нет в наличии'}",
            callback_data="cart_ignore")
    if db.product_is_orderable(row2):
        builder.button(
            text=f"🛒 {row2[2][:25] if row2[2] else 'товар'}",
            callback_data=f"addcart:{row2[1]}")
    else:
        builder.button(
            text=f"⏳ {row2[2][:22] if row2[2] else 'нет в наличии'}",
            callback_data="cart_ignore")
    builder.adjust(1)
    await message.answer(text, parse_mode="HTML", reply_markup=builder.as_markup())
    await message.answer("👆 Выбери подходящий вариант и добавь его в корзину.", reply_markup=main_menu_kb())


def register(dp: Dispatcher):
    dp.message.register(show_catalog, F.text == "🗂 Каталог")
    dp.callback_query.register(back_to_cats, F.data == "back_cats")
    dp.callback_query.register(main_menu_cb, F.data == "main_menu")
    dp.callback_query.register(show_category, F.data.startswith("cat:"))
    dp.callback_query.register(show_product, F.data.startswith("prod:"))
    dp.callback_query.register(toggle_watch, F.data.startswith("watch:"))
    dp.callback_query.register(compare_start, F.data.startswith("cmp:"))
    dp.message.register(compare_do, CompareState.second)
