# ============================================================
#  TechHub KG — handlers/admin.py
# ============================================================

import asyncio
import json
import logging
from datetime import datetime
from typing import Optional
from aiogram import Dispatcher, F, Bot
from aiogram.filters import Command
from aiogram.types import (
    Message, CallbackQuery, ReplyKeyboardRemove, InlineKeyboardButton,
)
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

from database import db
from database.seed import CATEGORIES
from keyboards.admin import (
    admin_menu_kb, cancel_admin_kb, categories_select_kb,
    orders_filter_kb, flash_stop_kb,
)
from keyboards.user import main_menu_kb, cancel_kb
from utils.helpers import fmt, stars, stock_label
from config import ADMIN_ID, CHANNEL_ID, MAX_FLASH_DISCOUNT, VIP_DISCOUNT

log = logging.getLogger(__name__)


def _is_admin(uid: Optional[int]) -> bool:
    return uid == ADMIN_ID


def _order_items_summary(items_json: str) -> tuple[int, str]:
    try:
        items = json.loads(items_json or "[]")
    except Exception:
        return 0, "—"
    if not isinstance(items, list) or not items:
        return 0, "—"

    total_qty = 0
    names = []
    for item in items:
        qty = int(item.get("qty", 0) or 0)
        total_qty += qty
        name = str(item.get("name") or "Товар").strip()
        if name:
            names.append(name)

    preview = ", ".join(names[:2]) if names else "—"
    if len(names) > 2:
        preview += f" и ещё {len(names) - 2}"
    return total_qty, preview


class AddProductState(StatesGroup):
    pid      = State()
    name     = State()
    category = State()
    price    = State()
    specs    = State()
    qty      = State()
    photo    = State()


class EditProductState(StatesGroup):
    pid   = State()
    field = State()
    value = State()


class FlashState(StatesGroup):
    pid      = State()
    discount = State()
    hours    = State()


class AutopostState(StatesGroup):
    pid      = State()
    schedule = State()


class BroadcastState(StatesGroup):
    content = State()


class BanState(StatesGroup):
    target = State()


# ── /admin ───────────────────────────────────────────────────
async def cmd_admin(message: Message, state: FSMContext):
    if message.from_user is None or not _is_admin(message.from_user.id):
        return
    await state.clear()
    await message.answer(
        "🔐 <b>Админ панель TechHub KG</b>",
        parse_mode="HTML",
        reply_markup=admin_menu_kb())


async def admin_exit(message: Message, state: FSMContext):
    if message.from_user is None or not _is_admin(message.from_user.id):
        return
    await state.clear()
    await message.answer("Вышел из админки.", reply_markup=main_menu_kb())


# ── Статистика ───────────────────────────────────────────────
async def admin_stats(message: Message):
    if message.from_user is None or not _is_admin(message.from_user.id):
        return
    u_total = await db.users_count()
    u_today = await db.users_new_today()
    p_count = await db.products_count()
    o_total = await db.orders_count()

    orders_today = list(await db.orders_today() or [])
    o_today, rev = (orders_today if len(orders_today) >= 2 else (0, 0))

    new_ords = list(await db.orders_get(status="new", limit=100) or [])
    reviews_avg = list(await db.reviews_avg() or [])
    avg, cnt = (reviews_avg if len(reviews_avg) >= 2 else (0, 0))
    vip_cnt = len(list(await db.vip_active_list() or []))
    rating   = f"{avg:.1f}/5 ({cnt})" if cnt else "—"

    await message.answer(
        f"📊 <b>Статистика TechHub KG</b>\n\n"
        f"👥 Пользователей: <b>{u_total}</b> (сегодня +{u_today})\n"
        f"💎 VIP активных: <b>{vip_cnt}</b>\n\n"
        f"📦 Товаров: <b>{p_count}</b>\n\n"
        f"🛒 Всего заказов: <b>{o_total}</b>\n"
        f"🆕 Новых: <b>{len(new_ords)}</b>\n"
        f"📅 Сегодня: <b>{o_today}</b>\n"
        f"💰 Выручка сегодня: <b>{fmt(int(rev))} сом</b>\n\n"
        f"⭐ Рейтинг: <b>{rating}</b>",
        parse_mode="HTML",
        reply_markup=admin_menu_kb())


# ── Остатки ──────────────────────────────────────────────────
async def admin_stock(message: Message):
    if message.from_user is None or not _is_admin(message.from_user.id):
        return
    all_p = await db.products_all(available_only=False)
    text = "📦 <b>Остатки:</b>\n\n"
    for cat_key, cat_name in CATEGORIES.items():
        items = [p for p in all_p if p[3] == cat_key]
        if not items:
            continue
        text += f"<b>{cat_name}</b>\n"
        for p in items:
            ok  = "✅" if p[8] else "❌"
            low = " ⚠️" if p[8] and _is_low_qty(p[6]) else ""
            text += (f"  {ok} <code>{p[1]}</code> · "
                     f"{p[2][:28]} · {fmt(p[4])} сом · {p[6]}{low}\n")
        text += "\n"
    if len(text) > 4000:
        text = text[:3990] + "\n...(обрезано)"
    await message.answer(text, parse_mode="HTML", reply_markup=admin_menu_kb())


# ── Заказы ───────────────────────────────────────────────────
async def admin_orders_menu(message: Message):
    if message.from_user is None or not _is_admin(message.from_user.id):
        return
    await message.answer("Выбери статус:", reply_markup=orders_filter_kb())


async def admin_orders_show(callback: CallbackQuery):
    if callback.from_user is None or not _is_admin(callback.from_user.id):
        return
    if not callback.data:
        return
    parts = callback.data.split(":")
    if len(parts) < 2:
        return
    status = parts[1]
    rows   = await db.orders_get(
        status=None if status == "all" else status, limit=15)
    if not rows:
        await callback.answer("Заказов нет", show_alert=True)
        return
    icons  = {
        "pending_payment": "💳",
        "new": "⏳",
        "delivery": "🚚",
        "done": "✅",
        "cancelled": "❌",
    }
    labels = {
        "pending_payment": "Ждёт оплату",
        "new": "Проверка оплаты",
        "delivery": "В доставке",
        "done": "Завершён",
        "cancelled": "Отклонён",
    }
    text   = "🛒 <b>Заказы:</b>\n\n"
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    for o in rows:
        icon = icons.get(o[10], "❓")
        username = f"@{o[2]}" if o[2] else "—"
        items_qty, items_preview = _order_items_summary(o[5])
        discount_amount = int(o[14] or 0) if len(o) > 14 and o[14] else 0
        discount_line = f" · скидка {fmt(discount_amount)}" if discount_amount else ""
        text += (f"{icon} <b>#{o[0]}</b> · {o[11][:10]}\n"
                 f"👤 {o[3]} · {username} · {o[4]}\n"
                 f"📦 {items_qty or 0} шт. · {items_preview}\n"
                 f"💰 {fmt(o[6])} сом{discount_line} · {labels.get(o[10], o[10])}\n"
                 f"📍 {(o[7] or '—')[:40]}\n\n")
        if o[10] == "new":
            builder.row(
                InlineKeyboardButton(
                    text=f"🚚 В доставку #{o[0]}",
                    callback_data=f"adm_ord:delivery:{o[0]}:{o[1]}"),
                InlineKeyboardButton(
                    text=f"❌ Отклонить #{o[0]}",
                    callback_data=f"adm_ord:cancel:{o[0]}:{o[1]}")
            )
        elif o[10] == "delivery":
            builder.row(
                InlineKeyboardButton(
                    text=f"✅ Завершить #{o[0]}",
                    callback_data=f"adm_ord:done:{o[0]}:{o[1]}")
            )
    builder.row(InlineKeyboardButton(
        text="◀️ Назад",
        callback_data="adm_orders_back"))
    if len(text) > 4000:
        text = text[:3990] + "..."
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_text(
                text, parse_mode="HTML", reply_markup=builder.as_markup())
        except Exception:
            await callback.message.answer(
                text, parse_mode="HTML", reply_markup=builder.as_markup())
        await callback.answer()
    else:
        await callback.answer("Открыл список заказов")


async def admin_orders_back(callback: CallbackQuery):
    if isinstance(callback.message, Message):
        await callback.message.edit_text(
            "Выбери статус:", reply_markup=orders_filter_kb())
        await callback.answer()
    else:
        await callback.answer("Открыл фильтр заказов")


# ── Пользователи ─────────────────────────────────────────────
async def admin_users(message: Message):
    if message.from_user is None or not _is_admin(message.from_user.id):
        return
    users = list(await db.users_all() or [])
    text = f"👥 <b>База: {len(users)} чел.</b>\n\n"
    for u in users[:30]:
        name = f"{u[2] or ''} {u[3] or ''}".strip() or "—"
        text += f"· {name} · @{u[1] or '—'} · 📱{u[4] or '—'} · {u[5]}\n"
    if len(users) > 30:
        text += f"\n...и ещё {len(users)-30}"
    if len(text) > 4000:
        text = text[:3990]
    await message.answer(text, parse_mode="HTML", reply_markup=admin_menu_kb())


# ── Отзывы ───────────────────────────────────────────────────
async def admin_reviews(message: Message):
    if message.from_user is None or not _is_admin(message.from_user.id):
        return
    reviews = list(await db.reviews_all(limit=20) or [])
    reviews_avg = list(await db.reviews_avg() or [])
    avg, cnt = (reviews_avg if len(reviews_avg) >= 2 else (0, 0))
    if not reviews:
        await message.answer("Отзывов пока нет.", reply_markup=admin_menu_kb())
        return
    text = f"⭐ <b>Отзывы ({cnt} шт., средний: {avg:.1f}/5)</b>\n\n"
    for r in reviews:
        name = r[6] or f"@{r[7]}" if r[7] else "—"
        text += f"{stars(r[3])} <b>{name}</b> · заказ #{r[2]}\n"
        if r[4]:
            text += f"💬 {r[4]}\n"
        text += f"🕐 {r[5]}\n\n"
    if len(text) > 4000:
        text = text[:3990]
    await message.answer(text, parse_mode="HTML", reply_markup=admin_menu_kb())


# ── Рефералы ─────────────────────────────────────────────────
async def admin_referrals(message: Message):
    if message.from_user is None or not _is_admin(message.from_user.id):
        return
    rows = await db.referral_top()
    if not rows:
        await message.answer("Рефералов нет.", reply_markup=admin_menu_kb())
        return
    total_refs = sum(r[3] for r in rows)
    text = f"👥 <b>Топ рефереров</b>\nВсего рефералов: {total_refs}\n\n"
    for r in rows:
        name = r[1] or f"@{r[2]}" if r[2] else f"ID {r[0]}"
        text += f"· {name} — {r[3]} чел. · {r[4]} бонусов\n"
    await message.answer(text, parse_mode="HTML", reply_markup=admin_menu_kb())


# ── Аналитика ────────────────────────────────────────────────
async def admin_analytics(message: Message):
    if message.from_user is None or not _is_admin(message.from_user.id):
        return
    events = await db.events_stats(days=7)
    if not events:
        await message.answer("Данных пока нет.", reply_markup=admin_menu_kb())
        return
    text = "📈 <b>Аналитика за 7 дней:</b>\n\n"
    labels = {
        "new_user":          "👤 Новых пользователей",
        "return_visit":      "🔄 Повторных визитов",
        "catalog_open":      "🗂 Открыли каталог",
        "product_view":      "👁 Просмотров товаров",
        "add_to_cart":       "🛒 Добавлений в корзину",
        "order_start":       "⚡ Начали заказ",
        "order_created":     "🧾 Создали заказ",
        "order_paid_pressed":"💳 Отправили оплату",
        "order_confirmed":   "✅ Подтвердили заказ",
        "order_completed":   "🏁 Завершили заказ",
        "cart_reminder_sent":"🔔 Напоминаний корзины",
        "search":            "🔍 Поиска",
        "budget_build":      "💡 Подбора по бюджету",
        "vip_activated":     "💎 VIP активирован",
        "review_left":       "⭐ Отзывов оставлено",
        "deeplink_product":  "🔗 Переходов по deep link",
        "referral_page":     "👥 Открыли рефералку",
    }
    for event, cnt in events:
        label = labels.get(event, event)
        text += f"· {label}: <b>{cnt}</b>\n"
    await message.answer(text, parse_mode="HTML", reply_markup=admin_menu_kb())


# ── Добавить товар ───────────────────────────────────────────
async def add_product_start(message: Message, state: FSMContext):
    if message.from_user is None or not _is_admin(message.from_user.id):
        return
    await state.set_state(AddProductState.pid)
    await message.answer(
        "➕ <b>Шаг 1/7</b> — Введи ID товара\n"
        "(латиница+цифры, например: rtx4090)",
        parse_mode="HTML",
        reply_markup=cancel_admin_kb())


async def _cancel_check(message, state):
    if (message.text or "") == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено.", reply_markup=admin_menu_kb())
        return True
    return False


async def add_pid(message: Message, state: FSMContext):
    if await _cancel_check(message, state):
        return
    text = (message.text or "").strip().lower().replace(" ", "_")
    await state.update_data(pid=text)
    await state.set_state(AddProductState.name)
    await message.answer("✅\n<b>Шаг 2/7</b> — Название:", parse_mode="HTML")


async def add_name(message: Message, state: FSMContext):
    if await _cancel_check(message, state):
        return
    await state.update_data(name=(message.text or "").strip())
    await state.set_state(AddProductState.category)
    await message.answer(
        "✅\n<b>Шаг 3/7</b> — Выбери категорию:",
        parse_mode="HTML",
        reply_markup=ReplyKeyboardRemove())
    await message.answer("👇", reply_markup=categories_select_kb())


async def set_category(callback: CallbackQuery, state: FSMContext):
    if not callback.data:
        return
    parts = callback.data.split(":")
    if len(parts) < 2:
        return
    cat = parts[1]
    await state.update_data(category=cat)
    await state.set_state(AddProductState.price)
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_text(f"✅ Категория: {CATEGORIES.get(cat, cat)}")
        except Exception:
            pass
        await callback.message.answer(
            "<b>Шаг 4/7</b> — Цена в сомах:",
            parse_mode="HTML",
            reply_markup=cancel_admin_kb())
        await callback.answer()
    else:
        await callback.answer("Категория выбрана. Теперь введи цену.")


async def add_price(message: Message, state: FSMContext):
    if await _cancel_check(message, state):
        return
    txt = (message.text or "").strip()
    try:
        price = int(txt.replace(" ", ""))
    except ValueError:
        await message.answer("Введи цифрами, например: 15000")
        return
    await state.update_data(price=price)
    await state.set_state(AddProductState.specs)
    await message.answer("✅\n<b>Шаг 5/7</b> — Характеристики:",
                         parse_mode="HTML")


async def add_specs(message: Message, state: FSMContext):
    if await _cancel_check(message, state):
        return
    await state.update_data(specs=(message.text or "").strip())
    await state.set_state(AddProductState.qty)
    await message.answer("✅\n<b>Шаг 6/7</b> — Количество:",
                         parse_mode="HTML")


async def add_qty(message: Message, state: FSMContext):
    if await _cancel_check(message, state):
        return
    await state.update_data(qty=(message.text or "").strip())
    await state.set_state(AddProductState.photo)
    await message.answer(
        "✅\n<b>Шаг 7/7</b> — Фото товара или «Без фото»:",
        parse_mode="HTML",
        reply_markup=cancel_admin_kb())


async def add_photo(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено.", reply_markup=admin_menu_kb())
        return
    photo = message.photo[-1].file_id if message.photo else None
    await _save_product(message, state, photo)


async def add_no_photo(message: Message, state: FSMContext):
    await _save_product(message, state, None)


async def _save_product(message: Message, state: FSMContext, photo):
    data = await state.get_data()
    await state.clear()
    await db.product_add(
        data["pid"], data["name"], data["category"],
        data["price"], data["specs"], data["qty"], photo)
    if message.bot is None:
        await message.answer("Ошибка сервера.", reply_markup=admin_menu_kb())
        return
    bot_info = await message.bot.get_me()
    await message.answer(
        f"✅ <b>Товар добавлен!</b>\n\n"
        f"ID: <code>{data['pid']}</code>\n"
        f"Deep link для поста:\n"
        f"<code>https://t.me/{bot_info.username}?start={data['pid']}</code>",
        parse_mode="HTML",
        reply_markup=admin_menu_kb())


# ── Изменить товар ───────────────────────────────────────────
async def edit_product_start(message: Message, state: FSMContext):
    if message.from_user is None or not _is_admin(message.from_user.id):
        return
    await state.set_state(EditProductState.pid)
    await message.answer(
        "✏️ Введи ID товара (видно в разделе Остатки):",
        reply_markup=cancel_admin_kb())


async def edit_pid(message: Message, state: FSMContext):
    if await _cancel_check(message, state):
        return
    pid = (message.text or "").strip().lower()
    row = await db.product_get(pid)
    if not row:
        await message.answer(f"Товар «{pid}» не найден.")
        return
    await state.update_data(edit_pid=pid)
    await state.set_state(EditProductState.field)
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    builder.button(text="💰 Цену",       callback_data="ef:price")
    builder.button(text="📊 Количество", callback_data="ef:qty")
    builder.button(text="✅ Включить",   callback_data="ef:enable")
    builder.button(text="❌ Скрыть",     callback_data="ef:disable")
    builder.adjust(2)
    await message.answer(
        f"Товар: <b>{row[2]}</b>\nЧто меняем?",
        parse_mode="HTML",
        reply_markup=builder.as_markup())


async def edit_field(callback: CallbackQuery, state: FSMContext):
    if not callback.data:
        return
    parts = callback.data.split(":")
    if len(parts) < 2:
        return
    field  = parts[1]
    data   = await state.get_data()
    pid    = data.get("edit_pid")
    if not pid:
        return
    if field in ("enable", "disable"):
        await db.product_toggle(pid, field == "enable")
        await state.clear()
        icon = "✅" if field == "enable" else "❌"
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                f"{icon} Товар <code>{pid}</code> обновлён.",
                parse_mode="HTML")
            await callback.message.answer("Готово!", reply_markup=admin_menu_kb())
        await callback.answer("Готово!", show_alert=False)
    else:
        await state.update_data(edit_field=field)
        await state.set_state(EditProductState.value)
        label = "цену (цифры)" if field == "price" else "количество"
        if isinstance(callback.message, Message):
            await callback.message.edit_text(f"Введи новое {label}:")
            await callback.answer()
        else:
            await callback.answer(f"Теперь введи новое {label}")


async def edit_value(message: Message, state: FSMContext, bot: Bot):
    if (message.text or "") == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено.", reply_markup=admin_menu_kb())
        return
    data  = await state.get_data()
    pid   = data.get("edit_pid")
    field = data.get("edit_field")
    await state.clear()
    if not pid or not field:
        await message.answer("Ошибка данных.", reply_markup=admin_menu_kb())
        return
    if field == "price":
        try:
            price = int((message.text or "").strip().replace(" ", ""))
        except ValueError:
            await message.answer("Введи цифры.", reply_markup=admin_menu_kb())
            return
        await db.product_update_price(pid, price)
        # Уведомляем подписчиков на снижение цены
        watchers = list(await db.watch_get_notifiable(pid) or [])
        row = await db.product_get(pid)
        if not row:
            await message.answer("Товар не найден.", reply_markup=admin_menu_kb())
            return
        for w_id, old_price in watchers:
            try:
                from aiogram.utils.keyboard import InlineKeyboardBuilder
                builder = InlineKeyboardBuilder()
                builder.button(
                    text="🛒 Заказать",
                    callback_data=f"order1:{pid}")
                diff_pct = int((old_price - price) / old_price * 100)
                await bot.send_message(
                    w_id,
                    f"🔔 <b>Цена снизилась!</b>\n\n"
                    f"<b>{row[2]}</b>\n"
                    f"Была: {fmt(old_price)} сом\n"
                    f"Стала: <b>{fmt(price)} сом</b> 🎉 (-{diff_pct}%)\n\n"
                    f"Поторопись — таких мало!",
                    parse_mode="HTML",
                    reply_markup=builder.as_markup())
                await db.watch_remove(w_id, pid)
            except Exception:
                pass
        await message.answer(
            f"✅ Цена: {fmt(price)} сом · уведомлено {len(watchers)} подписчиков",
            reply_markup=admin_menu_kb())
    else:
        qty_text = (message.text or "").strip()
        await db.product_update_qty(pid, qty_text)
        await message.answer(
            f"✅ Количество: {qty_text}",
            reply_markup=admin_menu_kb())


# ── Флэш-распродажа ──────────────────────────────────────────
async def flash_start(message: Message, state: FSMContext):
    if message.from_user is None or not _is_admin(message.from_user.id):
        return
    active = list(await db.flash_active() or [])
    warn = (f"\n\n🔴 Активных: {len(active)}" if active else "")
    await state.set_state(FlashState.pid)
    await message.answer(
        f"⚡ <b>Флэш-распродажа{warn}</b>\n\n"
        f"Шаг 1/3 — ID товара:",
        parse_mode="HTML",
        reply_markup=cancel_admin_kb())


async def flash_pid(message: Message, state: FSMContext):
    if await _cancel_check(message, state):
        return
    pid = (message.text or "").strip().lower()
    row = await db.product_get(pid)
    if not row:
        await message.answer(f"Товар «{pid}» не найден.")
        return
    await state.update_data(flash_pid=pid, flash_old=row[4])
    await state.set_state(FlashState.discount)
    await message.answer(
        f"✅ Товар: <b>{row[2]}</b>\n"
        f"Цена сейчас: <b>{fmt(row[4])} сом</b>\n\n"
        f"Шаг 2/3 — Скидка в % (1-{MAX_FLASH_DISCOUNT}):",
        parse_mode="HTML")


async def flash_discount(message: Message, state: FSMContext):
    if await _cancel_check(message, state):
        return
    txt = (message.text or "").strip()
    try:
        pct = int(txt.replace("%", ""))
        assert 1 <= pct <= MAX_FLASH_DISCOUNT
    except (ValueError, AssertionError):
        await message.answer(f"Введи число 1-{MAX_FLASH_DISCOUNT}")
        return
    data = await state.get_data()
    sale = round((data["flash_old"] * (1 - pct / 100)) / 50) * 50
    await state.update_data(flash_pct=pct, flash_sale=int(sale))
    await state.set_state(FlashState.hours)
    await message.answer(
        f"✅ Скидка: {pct}%\n"
        f"Цена со скидкой: <b>{fmt(int(sale))} сом</b>\n\n"
        f"Шаг 3/3 — Длительность (часов):",
        parse_mode="HTML")


async def flash_hours(message: Message, state: FSMContext, bot: Bot):
    if await _cancel_check(message, state):
        return
    try:
        hours = int((message.text or "").strip())
        assert 1 <= hours <= 72
    except (ValueError, AssertionError):
        await message.answer("Введи число 1-72")
        return
    data = await state.get_data()
    await state.clear()

    pid  = data["flash_pid"]
    sale = data["flash_sale"]
    old  = data["flash_old"]
    pct  = data["flash_pct"]

    result = await db.flash_create(pid, sale, pct, hours)
    if not result:
        await message.answer("Ошибка.", reply_markup=admin_menu_kb())
        return

    flash_id, _, ends_at = result
    row = await db.product_get(pid)
    if not row:
        await message.answer("Товар не найден.", reply_markup=admin_menu_kb())
        return
    bot_info = await bot.get_me()

    post_text = (
        f"⚡ <b>Flash Offer TechHub</b>\n\n"
        f"🖥 <b>{row[2]}</b>\n"
        f"⚙️ {row[5]}\n"
        f"{stock_label(row[6])}\n\n"
        f"💥 Цена по акции: <b>{fmt(sale)} сом</b>\n"
        f"💸 Вместо <s>{fmt(old)} сом</s> · выгода {fmt(old-sale)} сом ({pct}%)\n\n"
        f"⏰ Акция действует до: <b>{ends_at}</b>\n\n"
        f"👇 Открой товар и успей оформить заказ:\n"
        f"https://t.me/{bot_info.username}?start={pid}"
    )
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    order_kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text="⚡ Открыть предложение",
            url=f"https://t.me/{bot_info.username}?start={pid}")
    ]])

    # Публикация в канал
    if CHANNEL_ID:
        try:
            ch_msg = await bot.send_message(
                CHANNEL_ID, post_text,
                parse_mode="HTML", reply_markup=order_kb)
            await db.flash_set_msg(flash_id, ch_msg.message_id)
        except Exception as e:
            log.error(f"Ошибка публикации флэша: {e}")

    # Рассылка пользователям
    users = list(await db.users_all() or [])
    sent = failed = 0
    prog = await message.answer(f"⏳ Рассылаю... 0/{len(users)}")
    for i, u in enumerate(users):
        try:
            await bot.send_message(
                u[0], post_text,
                parse_mode="HTML", reply_markup=order_kb)
            sent += 1
        except Exception:
            failed += 1
        if (i + 1) % 20 == 0:
            try:
                await prog.edit_text(
                    f"⏳ Рассылаю... {i+1}/{len(users)}")
            except Exception:
                pass
        await asyncio.sleep(0.04)

    await prog.edit_text(
        f"✅ Флэш запущен!\n"
        f"Товар: <b>{row[2]}</b>\n"
        f"Цена: {fmt(sale)} сом (было {fmt(old)} сом)\n"
        f"До: {ends_at}\n\n"
        f"📢 В канале опубликовано\n"
        f"📨 Разослано: {sent} · ошибок: {failed}",
        parse_mode="HTML")


async def flash_stop_menu(message: Message):
    if message.from_user is None or not _is_admin(message.from_user.id):
        return
    active = list(await db.flash_active() or [])
    if not active:
        await message.answer("Нет активных флэш-продаж.",
                             reply_markup=admin_menu_kb())
        return
    await message.answer(
        "Выбери распродажу для остановки:",
        reply_markup=flash_stop_kb(active))


async def flash_stop_cb(callback: CallbackQuery, bot: Bot):
    if callback.from_user is None or not _is_admin(callback.from_user.id):
        return
    if not callback.data:
        return
    parts = callback.data.split(":")
    if len(parts) < 2:
        return
    flash_id = int(parts[1])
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
                    f"Смотри другие предложения в магазине: "
                    f"https://t.me/{bot_info.username}",
                    parse_mode="HTML")
            except Exception:
                pass
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                f"✅ Распродажа остановлена.\n"
                f"<b>{name}</b> · цена возвращена: {fmt(old_price)} сом",
                parse_mode="HTML")
            await callback.answer()
        else:
            await callback.answer("✅ Распродажа остановлена.", show_alert=False)
    else:
        await callback.answer("Не найдено", show_alert=True)


# ── Автопостинг ──────────────────────────────────────────────
async def autopost_start(message: Message, state: FSMContext):
    if message.from_user is None or not _is_admin(message.from_user.id):
        return
    await state.set_state(AutopostState.pid)
    await message.answer(
        "📤 <b>Автопостинг</b>\n\nВведи ID товара:",
        parse_mode="HTML",
        reply_markup=cancel_admin_kb())


async def autopost_pid(message: Message, state: FSMContext):
    if await _cancel_check(message, state):
        return
    pid = (message.text or "").strip().lower()
    row = await db.product_get(pid)
    if not row:
        await message.answer(f"Товар «{pid}» не найден.")
        return
    await state.update_data(ap_pid=pid)
    await state.set_state(AutopostState.schedule)

    if message.bot is None:
        await message.answer("Ошибка сервера.", reply_markup=admin_menu_kb())
        return
    bot_info = await message.bot.get_me()
    from database.seed import CATEGORIES as C
    cat = C.get(row[3], row[3])
    preview = (
        f"🖥 <b>{row[2]}</b>\n\n"
        f"🏷 Категория: {cat}\n"
        f"⚙️ {row[5]}\n"
        f"{stock_label(row[6])}\n\n"
        f"💰 Цена сегодня: <b>{fmt(row[4])} сом</b>\n"
        f"🛡 Гарантия · 🚚 Доставка по КР")

    from aiogram.types import ReplyKeyboardMarkup, KeyboardButton
    await message.answer(
        f"✅ Товар: <b>{row[2]}</b>\n\n"
        f"<b>Предпросмотр:</b>\n{preview}\n\n"
        f"Когда публиковать?\n"
        f"· «🚀 Сейчас» — немедленно\n"
        f"· Или время: <code>25.03 18:00</code>",
        parse_mode="HTML",
        reply_markup=ReplyKeyboardMarkup(keyboard=[
            [KeyboardButton(text="🚀 Сейчас")],
            [KeyboardButton(text="❌ Отмена")],
        ], resize_keyboard=True))


async def autopost_schedule(message: Message, state: FSMContext, bot: Bot):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено.", reply_markup=admin_menu_kb())
        return
    data = await state.get_data()
    pid  = data["ap_pid"]
    await state.clear()

    row = await db.product_get(pid)
    if not row:
        await message.answer("Товар не найден.", reply_markup=admin_menu_kb())
        return

    bot_info = await bot.get_me()
    from database.seed import CATEGORIES as C
    cat = C.get(row[3], row[3])
    post_text = (
        f"🖥 <b>{row[2]}</b>\n\n"
        f"🏷 Категория: {cat}\n"
        f"⚙️ {row[5]}\n"
        f"{stock_label(row[6])}\n\n"
        f"💰 Цена сегодня: <b>{fmt(row[4])} сом</b>\n"
        f"🛡 Гарантия · 🚚 Доставка по КР"
    )
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    order_kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text="🛍 Открыть товар",
            url=f"https://t.me/{bot_info.username}?start={pid}")
    ]])

    now_text = (message.text or "").strip().lower()
    now_flag = now_text in ("сейчас", "🚀 сейчас")

    if now_flag:
        if not CHANNEL_ID:
            await message.answer(
                "⚠️ CHANNEL_ID не указан в .env",
                reply_markup=admin_menu_kb())
            return
        try:
            if row[7]:
                await bot.send_photo(
                    CHANNEL_ID, row[7],
                    caption=post_text,
                    parse_mode="HTML", reply_markup=order_kb)
            else:
                await bot.send_message(
                    CHANNEL_ID, post_text,
                    parse_mode="HTML", reply_markup=order_kb)
            await db.autopost_add(pid)
            await message.answer(
                f"✅ <b>Пост опубликован!</b>\n\nТовар: <b>{row[2]}</b>",
                parse_mode="HTML",
                reply_markup=admin_menu_kb())
        except Exception as e:
            await message.answer(
                f"❌ Ошибка: {e}\n\n"
                f"Проверь что бот — администратор канала {CHANNEL_ID}",
                reply_markup=admin_menu_kb())
    else:
        try:
            year = datetime.now().year
            dt = datetime.strptime(
                f"{year}.{now_text}", "%Y.%d.%m %H:%M")
            await db.autopost_add(pid, dt.strftime("%Y-%m-%d %H:%M"))
            await message.answer(
                f"✅ Запланировано!\n<b>{row[2]}</b> · {now_text}",
                parse_mode="HTML",
                reply_markup=admin_menu_kb())
        except ValueError:
            await message.answer(
                "Неверный формат. Используй: <code>25.03 18:00</code>",
                parse_mode="HTML",
                reply_markup=admin_menu_kb())


# ── Рассылка ─────────────────────────────────────────────────
async def broadcast_start(message: Message, state: FSMContext):
    if message.from_user is None or not _is_admin(message.from_user.id):
        return
    count = await db.users_count()
    await state.set_state(BroadcastState.content)
    await message.answer(
        f"📢 <b>Рассылка</b>\n\n"
        f"Получат: <b>{count}</b> пользователей\n\n"
        f"Отправь любое сообщение:\n"
        f"текст · фото · видео · документ · голосовое · стикер · GIF",
        parse_mode="HTML",
        reply_markup=cancel_admin_kb())


async def broadcast_send(message: Message, state: FSMContext, bot: Bot):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено.", reply_markup=admin_menu_kb())
        return
    await state.clear()
    users = list(await db.users_all() or [])
    count = len(users)
    prog  = await message.answer(f"⏳ Отправляю... 0/{count}")
    sent = failed = 0

    for i, u in enumerate(users):
        try:
            if message.photo:
                await bot.send_photo(
                    u[0], message.photo[-1].file_id,
                    caption=message.caption or "",
                    parse_mode="HTML")
            elif message.video:
                await bot.send_video(
                    u[0], message.video.file_id,
                    caption=message.caption or "",
                    parse_mode="HTML")
            elif message.video_note:
                await bot.send_video_note(u[0], message.video_note.file_id)
            elif message.voice:
                await bot.send_voice(
                    u[0], message.voice.file_id,
                    caption=message.caption or "",
                    parse_mode="HTML")
            elif message.audio:
                await bot.send_audio(
                    u[0], message.audio.file_id,
                    caption=message.caption or "",
                    parse_mode="HTML")
            elif message.document:
                await bot.send_document(
                    u[0], message.document.file_id,
                    caption=message.caption or "",
                    parse_mode="HTML")
            elif message.sticker:
                await bot.send_sticker(u[0], message.sticker.file_id)
            elif message.animation:
                await bot.send_animation(
                    u[0], message.animation.file_id,
                    caption=message.caption or "",
                    parse_mode="HTML")
            elif message.text:
                await bot.send_message(
                    u[0], message.text, parse_mode="HTML")
            else:
                await bot.forward_message(
                    u[0], message.chat.id, message.message_id)
            sent += 1
        except Exception:
            failed += 1
        if (i + 1) % 10 == 0 or (i + 1) == count:
            try:
                await prog.edit_text(f"⏳ {i+1}/{count}")
            except Exception:
                pass
        await asyncio.sleep(0.04)

    await prog.edit_text(
        f"📢 <b>Рассылка завершена!</b>\n\n"
        f"✅ Отправлено: <b>{sent}</b>\n"
        f"❌ Не доставлено: <b>{failed}</b>",
        parse_mode="HTML")


# ── /ban / /unban ────────────────────────────────────────────
async def cmd_ban(message: Message):
    if message.from_user is None or not _is_admin(message.from_user.id):
        return
    args = (message.text or "").split()
    if len(args) < 2:
        await message.answer(
            "Использование:\n/ban ID [дней]\n"
            "Без дней = навсегда")
        return
    try:
        target = int(args[1])
        days   = int(args[2]) if len(args) > 2 else 0
    except (ValueError, IndexError):
        await message.answer("Неверные параметры")
        return
    await db.ban_set(target, days)
    word = "навсегда" if days == 0 else f"на {days} дн."
    await message.answer(f"🚫 {target} заблокирован {word}")
    if message.bot is not None:
        try:
            await message.bot.send_message(
                target,
                f"🚫 Тебя заблокировал администратор ({word}).")
        except Exception:
            pass


async def cmd_unban(message: Message):
    if message.from_user is None or not _is_admin(message.from_user.id):
        return
    args = (message.text or "").split()
    if len(args) < 2:
        await message.answer("Использование: /unban ID")
        return
    try:
        target = int(args[1])
    except ValueError:
        await message.answer("Неверный ID")
        return
    await db.ban_remove(target)
    await message.answer(f"✅ {target} разбанен")
    if message.bot is not None:
        try:
            await message.bot.send_message(
                target,
                "✅ Твой бан снят. Добро пожаловать обратно!")
        except Exception:
            pass


async def cmd_violations(message: Message):
    if message.from_user is None or not _is_admin(message.from_user.id):
        return
    rows = list(await db.violations_all() or [])
    if not rows:
        await message.answer("Нарушителей нет.")
        return
    text = "📋 <b>Нарушители:</b>\n\n"
    for uid, cnt in rows[:20]:
        banned = "🚫" if await db.ban_is_active(uid) else "✅"
        text += f"{banned} <code>{uid}</code> · {cnt} нарушений\n"
    await message.answer(text, parse_mode="HTML")


# ── О нас / Связаться ────────────────────────────────────────
async def about(message: Message):
    reviews_avg = await db.reviews_avg() or (0, 0)
    avg, cnt = reviews_avg
    rating   = f"{avg:.1f}/5 ({cnt} отзывов)" if cnt else "пока нет"
    await message.answer(
        f"🖥 <b>TechHub KG</b>\n\n"
        f"Магазин комплектующих для ПК в Бишкеке с акцентом на удобный сервис и честный подбор.\n\n"
        f"🛡 Гарантия на товары\n"
        f"🧪 Проверка перед продажей\n"
        f"💡 Подбор конфигурации под бюджет\n"
        f"🚚 Доставка по Бишкеку и по КР\n\n"
        f"⭐ Рейтинг клиентов: <b>{rating}</b>",
        parse_mode="HTML",
        reply_markup=main_menu_kb())


async def contact(message: Message):
    from config import ADMIN_USERNAME
    await message.answer(
        f"📞 <b>Связь с TechHub KG</b>\n\n"
        f"💬 Telegram: {ADMIN_USERNAME}\n"
        f"📱 WhatsApp: 0550-265-300\n\n"
        f"🕐 Время работы: 10:30 - 20:30\n"
        f"🚚 Доставка по Бишкеку и регионам\n"
        f"🤝 Поможем с подбором, совместимостью и оформлением заказа",
        parse_mode="HTML",
        reply_markup=main_menu_kb())


# ── helpers ──────────────────────────────────────────────────
def _is_low_qty(qty_str):
    try:
        return int(qty_str) <= 1
    except (ValueError, TypeError):
        return False


def register(dp: Dispatcher):
    dp.message.register(cmd_admin, Command("admin"))
    dp.message.register(admin_exit, F.text == "🏠 Выход")
    dp.message.register(admin_stats, F.text == "📊 Статистика")
    dp.message.register(admin_stock, F.text == "📦 Остатки")
    dp.message.register(admin_orders_menu, F.text == "🛒 Заказы")
    dp.callback_query.register(
        admin_orders_show, F.data.startswith("adm_orders:"))
    dp.callback_query.register(admin_orders_back, F.data == "adm_orders_back")
    dp.message.register(admin_users, F.text == "👥 Пользователи")
    dp.message.register(admin_reviews, F.text == "⭐ Отзывы")
    dp.message.register(admin_referrals, F.text == "👥 Рефералы")
    dp.message.register(admin_analytics, F.text == "📈 Аналитика")
    dp.message.register(add_product_start, F.text == "➕ Добавить товар")
    dp.message.register(add_pid, AddProductState.pid)
    dp.message.register(add_name, AddProductState.name)
    dp.callback_query.register(set_category, F.data.startswith("setcat:"))
    dp.message.register(add_price, AddProductState.price)
    dp.message.register(add_specs, AddProductState.specs)
    dp.message.register(add_qty, AddProductState.qty)
    dp.message.register(add_no_photo,
                        AddProductState.photo, F.text == "⏭ Без фото")
    dp.message.register(add_photo, AddProductState.photo)
    dp.message.register(edit_product_start, F.text == "✏️ Изменить товар")
    dp.message.register(edit_pid, EditProductState.pid)
    dp.callback_query.register(edit_field, F.data.startswith("ef:"))
    dp.message.register(edit_value, EditProductState.value)
    dp.message.register(flash_start, F.text == "⚡ Флэш-продажа")
    dp.message.register(flash_pid, FlashState.pid)
    dp.message.register(flash_discount, FlashState.discount)
    dp.message.register(flash_hours, FlashState.hours)
    dp.message.register(flash_stop_menu, F.text == "🔴 Остановить флэш")
    dp.callback_query.register(flash_stop_cb, F.data.startswith("flash_stop:"))
    dp.message.register(autopost_start, F.text == "📤 Автопостинг")
    dp.message.register(autopost_pid, AutopostState.pid)
    dp.message.register(autopost_schedule, AutopostState.schedule)
    dp.message.register(broadcast_start, F.text == "📢 Рассылка")
    dp.message.register(broadcast_send, BroadcastState.content)
    dp.message.register(cmd_ban, Command("ban"))
    dp.message.register(cmd_unban, Command("unban"))
    dp.message.register(cmd_violations, Command("violations"))
    dp.message.register(about, F.text == "ℹ️ О нас")
    dp.message.register(contact, F.text == "📞 Связаться")
