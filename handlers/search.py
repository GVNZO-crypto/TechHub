# ============================================================
#  TechHub KG — handlers/search.py
# ============================================================

from typing import List, Optional

from aiogram import Dispatcher, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder

from database import db
from keyboards.user import main_menu_kb, cancel_kb
from utils.helpers import fmt


class SearchState(StatesGroup):
    query = State()


class BudgetState(StatesGroup):
    amount = State()


async def search_start(message: Message, state: FSMContext):
    await state.set_state(SearchState.query)
    await message.answer(
        "🔍 <b>Поиск по каталогу</b>\n\nНапиши название товара, модели или ключевое слово:",
        parse_mode="HTML",
        reply_markup=cancel_kb())


async def search_do(message: Message, state: FSMContext):
    text = message.text or ""
    if text == "❌ Отмена":
        await state.clear()
        await message.answer("Поиск отменён.", reply_markup=main_menu_kb())
        return

    await state.clear()
    results = await db.products_search(text)
    results = list(results)

    user = message.from_user
    if user is None:
        return

    if not results:
        await message.answer(
            f"😔 По запросу «{text}» пока ничего не нашли.\n\nПопробуй модель, бренд или более короткий запрос.",
            reply_markup=main_menu_kb())
        await db.event_log(user.id, "search", {"query": text, "results": 0})
        return

    builder = InlineKeyboardBuilder()
    for row in results[:10]:
        builder.button(
            text=f"{row[2]} — {fmt(row[4])} сом",
            callback_data=f"prod:{row[1]}")
    builder.adjust(1)
    await message.answer(
        f"🔍 <b>Нашли {len(results)} вариантов</b>\n\nВыбери товар из списка ниже:",
        parse_mode="HTML",
        reply_markup=builder.as_markup())
    await db.event_log(user.id, "search", {"query": text, "results": len(results)})


async def budget_start(message: Message, state: FSMContext):
    await state.set_state(BudgetState.amount)
    await message.answer(
        "💡 <b>Подбор сборки по бюджету</b>\n\n"
        "Напиши бюджет в сомах, а я подберу оптимальные комплектующие.\n"
        "Пример: <code>50000</code>",
        parse_mode="HTML",
        reply_markup=cancel_kb())


async def budget_calc(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Подбор по бюджету отменён.", reply_markup=main_menu_kb())
        return
    raw_text = message.text or ""
    try:
        budget = int(raw_text.strip().replace(" ", "").replace(",", ""))
    except ValueError:
        await message.answer("Введи бюджет цифрами, например: 50000")
        return
    await state.clear()
    if budget < 5000:
        await message.answer(
            "😔 Минимальный бюджет для подбора начинается от 5 000 сом.",
            reply_markup=main_menu_kb())
        return
    selected, spent = await db.products_by_budget(budget)
    if not selected:
        await message.answer(
            "😔 Пока не удалось собрать достойную конфигурацию в этом бюджете.\nПопробуй немного увеличить сумму.",
            reply_markup=main_menu_kb())
        return

    from database.seed import CAT_LABELS
    text = f"💡 <b>Оптимальная конфигурация под бюджет {fmt(budget)} сом</b>\n\n"
    builder = InlineKeyboardBuilder()
    for cat, row in selected.items():
        label = CAT_LABELS.get(cat, cat)
        text += (
            f"{label}\n"
            f"<b>{row[2]}</b>\n"
            f"💰 {fmt(row[4])} сом\n\n"
        )
        builder.button(text=f"🛒 {row[2][:28]}", callback_data=f"addcart:{row[1]}")
    remainder = budget - spent
    text += (
        f"━━━━━━━━━━━━━━━━\n"
        f"💳 Стоимость сборки: <b>{fmt(spent)} сом</b>\n"
        f"💵 Остаток бюджета: <b>{fmt(remainder)} сом</b>"
    )
    builder.adjust(1)
    await message.answer(text, parse_mode="HTML", reply_markup=builder.as_markup())
    await message.answer(
        "👆 Нажми на нужный компонент, если хочешь сразу отправить его в корзину.",
        reply_markup=main_menu_kb())

    user = message.from_user
    if user is not None:
        await db.event_log(user.id, "budget_build",
                           {"budget": budget, "spent": spent})


def register(dp: Dispatcher):
    dp.message.register(search_start, F.text == "🔍 Поиск")
    dp.message.register(search_do, SearchState.query)
    dp.message.register(budget_start, F.text == "💡 Подбор по бюджету")
    dp.message.register(budget_calc, BudgetState.amount)
