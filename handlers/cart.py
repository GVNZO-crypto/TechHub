# ============================================================
#  TechHub KG — handlers/cart.py
#  Корзина с кнопками +/- и дожимом продаж через 30 минут
# ============================================================

import asyncio
import logging
from typing import Optional, Union

from aiogram import Dispatcher, F, Bot
from aiogram.types import Message, CallbackQuery, BufferedInputFile
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
import json

from database import db
from keyboards.user import (
    cart_kb, cart_empty_kb, location_kb, cancel_kb,
    main_menu_kb, order_payment_kb
)
from utils.helpers import fmt
from config import (
    ADMIN_ID, ADMIN_USERNAME, VIP_DISCOUNT,
    VIP_QR_CODE, VIP_CARD, VIP_CARD_NAME, VIP_BANK,
)

log = logging.getLogger(__name__)

# Активные задачи напоминания (tg_id -> task)
_reminders: dict[int, asyncio.Task] = {}


class OrderState(StatesGroup):
    address = State()


def _cb_message(callback: CallbackQuery) -> Message | None:
    return callback.message if isinstance(callback.message, Message) else None


def _order_items_text(items_json: str) -> tuple[str, int]:
    try:
        items = json.loads(items_json)
    except Exception:
        return "—", 0

    lines = []
    total_qty = 0
    for item in items:
        qty = int(item.get("qty", 0) or 0)
        price = int(item.get("price", 0) or 0)
        name = item.get("name") or "Товар"
        total_qty += qty
        lines.append(f"  · {name} ×{qty} = {fmt(price * qty)} сом")

    return ("\n".join(lines) if lines else "—", total_qty)


def _invalid_remote_file_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return (
        "wrong remote file identifier" in text
        or "can't unserialize it" in text
    )


def _env_qr_file_id() -> str | None:
    value = (VIP_QR_CODE or "").strip()
    if len(value) < 20 or any(ch.isspace() for ch in value):
        return None
    if not all(ord(ch) < 128 for ch in value):
        return None
    return value


async def _order_payment_qr():
    meta = await db.vip_qr_get_meta()
    if not meta:
        env_qr = _env_qr_file_id()
        if env_qr:
            await db.vip_qr_set(env_qr, source="env_fallback")
            meta = await db.vip_qr_get_meta()
    return meta


async def _send_order_payment_prompt(message: Message, order_id: int,
                                     total: int, address: str,
                                     items_qty: int,
                                     vip_disc: int = 0,
                                     ref_disc: int = 0):
    disc_lines = ""
    if vip_disc:
        disc_lines += f"\n💎 VIP выгода: -{fmt(vip_disc)} сом"
    if ref_disc:
        disc_lines += f"\n🎁 Реферальная выгода: -{fmt(ref_disc)} сом"

    await message.answer(
        f"🧾 <b>Заказ #{order_id} создан</b>\n\n"
        f"Чтобы передать заказ менеджеру, сначала подтверди оплату.\n\n"
        f"📦 Товаров: <b>{items_qty}</b>{disc_lines}\n"
        f"💳 К оплате: <b>{fmt(total)} сом</b>\n"
        f"📍 Адрес: {address}\n\n"
        f"<b>Реквизиты для оплаты:</b>\n\n"
        f"🏦 <b>{VIP_BANK}</b>\n"
        f"💳 Карта: <code>{VIP_CARD}</code>\n"
        f"👤 Получатель: <b>{VIP_CARD_NAME}</b>\n\n"
        f"💬 Комментарий к переводу:\n"
        f"<code>ORDER {order_id}</code>\n\n"
        f"После перевода нажми кнопку под QR, и я отправлю заявку на проверку оплаты.",
        parse_mode="HTML",
        reply_markup=main_menu_kb())

    payment_kb = order_payment_kb(order_id)
    qr_meta = await _order_payment_qr()
    fallback_text = (
        "📲 QR код сейчас недоступен, но реквизиты выше уже готовы для перевода.\n\n"
        "После оплаты нажми кнопку ниже, чтобы отправить заявку на проверку."
    )

    if qr_meta and qr_meta.get("file_bytes"):
        try:
            await message.answer_photo(
                photo=BufferedInputFile(
                    bytes(qr_meta["file_bytes"]),
                    filename=qr_meta.get("file_name") or "vip_qr.png",
                ),
                caption=(
                    "📲 Оплати заказ по QR ниже.\n\n"
                    "После перевода нажми «Я оплатил», и администратор проверит поступление."
                ),
                reply_markup=payment_kb)
            return
        except Exception as e:
            log.warning(f"Order QR binary send failed: {e}")

    if qr_meta and qr_meta.get("file_id"):
        try:
            await message.answer_photo(
                photo=qr_meta["file_id"],
                caption=(
                    "📲 Оплати заказ по QR ниже.\n\n"
                    "После перевода нажми «Я оплатил», и администратор проверит поступление."
                ),
                reply_markup=payment_kb)
            return
        except Exception as e:
            if _invalid_remote_file_error(e):
                await db.vip_qr_mark_broken()
            log.warning(f"Order QR send failed: {e}")

    await message.answer(fallback_text, reply_markup=payment_kb)


# ── Показ корзины ─────────────────────────────────────────────
async def render_cart(target, tg_id: int, edit=False):
    items = await db.cart_get(tg_id)
    if not items:
        text = (
            "🛒 <b>Корзина пока пустая</b>\n\n"
            "Добавь товары из каталога, и бот соберёт всё в один аккуратный заказ."
        )
        kb   = cart_empty_kb()
    else:
        total = sum(qty * p[4] for _, qty, p in items)
        total_after_vip, vip_disc = await db.vip_apply_discount(
            tg_id, total, VIP_DISCOUNT)
        ref_balance = await db.discount_balance(tg_id)
        ref_disc = min(ref_balance, total_after_vip)
        total_after = max(0, total_after_vip - ref_disc)

        lines_list = []
        for _, qty, p in items:
            line = f"• {p[2]} × {qty} = <b>{fmt(p[4]*qty)} сом</b>"
            issue = db.product_stock_issue(p, qty)
            if issue:
                issue_text = issue.split(": ", 1)[1] if ": " in issue else issue
                line += f"\n  ⚠️ {issue_text}"
            lines_list.append(line)
        lines = "\n".join(lines_list)

        total_block = f"💳 К оплате: <b>{fmt(total_after)} сом</b>"
        if vip_disc or ref_disc:
            total_lines = [f"💰 Сумма товаров: <b>{fmt(total)} сом</b>"]
            if vip_disc:
                total_lines.append(f"💎 VIP выгода: -{fmt(vip_disc)} сом")
            if ref_disc:
                total_lines.append(f"🎁 Реферальная выгода: -{fmt(ref_disc)} сом")
            total_lines.append(f"💳 К оплате: <b>{fmt(total_after)} сом</b>")
            total_block = "\n".join(total_lines)
        text = (
            f"🛒 <b>Твоя корзина</b>\n\n{lines}\n\n"
            f"━━━━━━━━━━━━━━━━\n"
            f"{total_block}"
        )
        kb = cart_kb(items, total_after)

    from aiogram.types import Message as Msg, CallbackQuery as CB
    if edit and isinstance(target, CB):
        msg = target.message
        if msg is not None and isinstance(msg, Msg):
            try:
                await msg.edit_text(text, parse_mode="HTML", reply_markup=kb)
            except Exception:
                await msg.answer(text, parse_mode="HTML", reply_markup=kb)
        else:
            await target.answer("Корзина обновлена")
    else:
        msg = target if isinstance(target, Msg) else target.message
        if msg is not None:
            await msg.answer(text, parse_mode="HTML", reply_markup=kb)
        elif isinstance(target, CB):
            await target.answer("Корзина обновлена")



# ── Дожим продаж ─────────────────────────────────────────────
async def _cart_reminder(bot: Bot, tg_id: int):
    await asyncio.sleep(1800)  # 30 минут
    if not await db.cart_has_item(tg_id):
        return
    try:
        await bot.send_message(
            tg_id,
            "🛒 <b>В корзине остались товары</b>\n\n"
            "Мы сохранили выбранные позиции, чтобы ты мог быстро вернуться к оформлению.\n"
            "Если всё актуально, заверши заказ в пару нажатий.",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(
                    text="🛒 Открыть корзину",
                    callback_data="open_cart")
            ]]))
        await db.event_log(tg_id, "cart_reminder_sent")
    except Exception as e:
        log.warning(f"Cart reminder failed {tg_id}: {e}")
    finally:
        _reminders.pop(tg_id, None)


def _schedule_reminder(bot: Bot, tg_id: int):
    # Отменяем старое напоминание если есть
    old = _reminders.pop(tg_id, None)
    if old and not old.done():
        old.cancel()
    task = asyncio.create_task(_cart_reminder(bot, tg_id))
    _reminders[tg_id] = task


# ── Хендлеры ─────────────────────────────────────────────────
async def show_cart(message: Message):
    if message.from_user is None:
        return
    await render_cart(message, message.from_user.id)


async def open_cart_cb(callback: CallbackQuery):
    if callback.from_user is None:
        return
    await render_cart(callback, callback.from_user.id, edit=True)
    if isinstance(callback.message, Message):
        await callback.answer()


async def ignore_cb(callback: CallbackQuery):
    await callback.answer()


async def add_to_cart(callback: CallbackQuery, bot: Bot):
    if not callback.data or callback.from_user is None:
        return
    parts = callback.data.split(":")
    if len(parts) < 2:
        return
    pid = parts[1]
    row = await db.product_get(pid)
    if not row:
        await callback.answer("Похоже, этого товара уже нет в каталоге", show_alert=True)
        return
    tg_id = callback.from_user.id
    desired_qty = await db.cart_item_qty(tg_id, pid) + 1
    issue = db.product_stock_issue(row, desired_qty)
    if issue:
        await callback.answer(issue, show_alert=True)
        return
    await db.cart_add(tg_id, pid)
    count = await db.cart_count(tg_id)
    await callback.answer(f"🛍 Добавлено: {row[2][:18]} · позиций в корзине: {count}")
    _schedule_reminder(bot, tg_id)
    await db.event_log(tg_id, "add_to_cart", {"pid": pid})


async def inc_cart(callback: CallbackQuery, bot: Bot):
    if not callback.data or callback.from_user is None:
        return
    parts = callback.data.split(":")
    if len(parts) < 2:
        return
    pid = parts[1]
    tg_id = callback.from_user.id
    row = await db.product_get(pid)
    issue = db.product_stock_issue(row, await db.cart_item_qty(tg_id, pid) + 1)
    if issue:
        await callback.answer(issue, show_alert=True)
        return
    await db.cart_add(tg_id, pid)
    _schedule_reminder(bot, tg_id)
    await render_cart(callback, tg_id, edit=True)
    if isinstance(callback.message, Message):
        await callback.answer()


async def dec_cart(callback: CallbackQuery):
    if not callback.data or callback.from_user is None:
        return
    parts = callback.data.split(":")
    if len(parts) < 2:
        return
    pid = parts[1]
    tg_id = callback.from_user.id
    await db.cart_dec(tg_id, pid)
    await render_cart(callback, tg_id, edit=True)
    if isinstance(callback.message, Message):
        await callback.answer()


async def del_from_cart(callback: CallbackQuery):
    if not callback.data or callback.from_user is None:
        return
    parts = callback.data.split(":")
    if len(parts) < 2:
        return
    pid = parts[1]
    tg_id = callback.from_user.id
    await db.cart_remove(tg_id, pid)
    await render_cart(callback, tg_id, edit=True)
    if isinstance(callback.message, Message):
        await callback.answer()


async def clear_cart(callback: CallbackQuery):
    if callback.from_user is None:
        return
    await db.cart_clear(callback.from_user.id)
    old = _reminders.pop(callback.from_user.id, None)
    if old and not old.done():
        old.cancel()
    await render_cart(callback, callback.from_user.id, edit=True)
    if isinstance(callback.message, Message):
        await callback.answer()


# ── Оформление заказа ────────────────────────────────────────
async def checkout(callback: CallbackQuery, state: FSMContext):
    if callback.from_user is None:
        return
    tg_id = callback.from_user.id
    items = await db.cart_get(tg_id)
    if not items:
        await callback.answer("Корзина пока пустая", show_alert=True)
        return

    total = sum(qty * p[4] for _, qty, p in items)
    issues = [db.product_stock_issue(p, qty) for _, qty, p in items]
    issues = [issue for issue in issues if issue]
    if issues:
        text = "⚠️ <b>Не могу оформить заказ</b>\n\n" + "\n".join(
            f"• {issue}" for issue in issues)
        if callback.message is not None and isinstance(callback.message, Message):
            await callback.message.answer(text, parse_mode="HTML")
        await callback.answer("Сначала проверь наличие товаров в корзине", show_alert=True)
        return

    total_after, disc = await db.vip_apply_discount(tg_id, total, VIP_DISCOUNT)

    ref_balance = await db.discount_balance(tg_id)
    ref_disc = min(ref_balance, total_after)
    total_after = max(0, total_after - ref_disc)

    items_json = json.dumps(
        [{"pid": pid, "name": p[2], "qty": qty, "price": p[4]}
         for pid, qty, p in items],
        ensure_ascii=False)

    await state.update_data(
        items_json=items_json,
        total=total_after,
        vip_disc=disc,
        ref_disc=ref_disc,
        single_pid=None)

    disc_lines = ""
    if disc:
        disc_lines += f"\n💎 VIP выгода: -{fmt(disc)} сом"
    if ref_disc:
        disc_lines += f"\n🎁 Реферальная выгода: -{fmt(ref_disc)} сом"

    if callback.message is not None and isinstance(callback.message, Message):
        try:
            await callback.message.delete()
        except Exception:
            pass
        await callback.message.answer(
            f"🧾 <b>Оформление заказа</b>\n\n"
            f"Товаров в заказе: <b>{sum(qty for _, qty, _ in items)}</b>{disc_lines}\n"
            f"💳 К оплате: <b>{fmt(total_after)} сом</b>\n\n"
            f"📍 Выбери, как удобнее передать адрес доставки:",
            parse_mode="HTML",
            reply_markup=location_kb())
        await callback.answer()
    else:
        await callback.answer("Продолжим оформление в чате бота", show_alert=True)
    await state.set_state(OrderState.address)


# Быстрый заказ одного товара
async def order_single(callback: CallbackQuery, state: FSMContext):
    if not callback.data or callback.from_user is None:
        return
    parts = callback.data.split(":")
    if len(parts) < 2:
        return
    pid = parts[1]
    row = await db.product_get(pid)
    if not row:
        await callback.answer("Похоже, этого товара уже нет в каталоге", show_alert=True)
        return
    issue = db.product_stock_issue(row, 1)
    if issue:
        await callback.answer(issue, show_alert=True)
        return
    tg_id = callback.from_user.id
    total = row[4]
    total_after, disc = await db.vip_apply_discount(tg_id, total, VIP_DISCOUNT)
    ref_balance = await db.discount_balance(tg_id)
    ref_disc = min(ref_balance, total_after)
    total_after = max(0, total_after - ref_disc)

    items_json = json.dumps(
        [{"pid": pid, "name": row[2], "qty": 1, "price": row[4]}],
        ensure_ascii=False)

    await state.update_data(
        items_json=items_json,
        total=total_after,
        vip_disc=disc,
        ref_disc=ref_disc,
        single_pid=pid)

    disc_line = ""
    if disc:
        disc_line += f"\n💎 VIP выгода: -{fmt(disc)} сом"
    if ref_disc:
        disc_line += f"\n🎁 Реферальная выгода: -{fmt(ref_disc)} сом"
    order_text = (
        f"⚡ <b>Быстрый заказ</b>\n\n"
        f"Позиция: <b>{row[2]}</b>\n"
        f"💳 К оплате: <b>{fmt(total_after)} сом</b>{disc_line}\n\n"
        f"📍 Выбери, как удобнее передать адрес доставки:"
    )

    if callback.message is not None and isinstance(callback.message, Message):
        try:
            await callback.message.delete()
        except Exception:
            pass
        await callback.message.answer(
            order_text,
            parse_mode="HTML",
            reply_markup=location_kb())
        await callback.answer()
    else:
        await callback.answer("Продолжим оформление в чате бота", show_alert=True)

    await state.set_state(OrderState.address)
    await db.event_log(tg_id, "order_start", {"pid": pid})


async def got_location(message: Message, state: FSMContext, bot: Bot):
    if message.location is None:
        await message.answer(
            "Не удалось получить геолокацию. Попробуй ещё раз или введи адрес вручную.",
            reply_markup=location_kb())
        return
    lat = message.location.latitude
    lon = message.location.longitude
    address = f"📍 {lat:.5f}, {lon:.5f}"
    await _finish_order(message, state, bot, address, lat, lon)


async def got_address_prompt(message: Message):
    await message.answer("Напиши адрес в одном сообщении:", reply_markup=cancel_kb())


async def got_address_text(message: Message, state: FSMContext, bot: Bot):
    text = message.text or ""
    if text == "❌ Отмена":
        await state.clear()
        await message.answer("Оформление заказа отменено.", reply_markup=main_menu_kb())
        return
    if text == "✏️ Ввести адрес вручную":
        return
    await _finish_order(message, state, bot, text.strip(), None, None)


async def _finish_order(message: Message, state: FSMContext,
                        bot: Bot, address: str, lat, lon):
    if message.from_user is None:
        return
    data = await state.get_data()
    await state.clear()

    user = message.from_user
    u_row = await db.user_get(user.id)
    phone    = u_row[5] if u_row and len(u_row) > 5 else "—"
    name     = f"{user.first_name or ''} {user.last_name or ''}".strip()
    items_js = data["items_json"]
    total    = data["total"]
    ref_disc = max(int(data.get("ref_disc", 0) or 0), 0)

    order_id = await db.order_create(
        tg_id=user.id, username=user.username or "",
        full_name=name, phone=phone,
        items_json=items_js, total_price=total,
        address=address, lat=lat, lon=lon,
        status="pending_payment",
        discount_id=None,
        discount_amount=ref_disc)

    if order_id is None:
        log.error("order_create вернул None")
        return
    order_id = int(order_id)

    await db.cart_clear(user.id)

    # Отменяем напоминание
    old = _reminders.pop(user.id, None)
    if old and not old.done():
        old.cancel()

    _, items_qty = _order_items_text(items_js)
    await _send_order_payment_prompt(
        message,
        order_id=order_id,
        total=total,
        address=address,
        items_qty=items_qty,
        vip_disc=data.get("vip_disc", 0),
        ref_disc=data.get("ref_disc", 0),
    )

    await db.event_log(user.id, "order_created",
                       {"order_id": order_id, "total": total,
                        "status": "pending_payment"})


async def order_paid(callback: CallbackQuery, bot: Bot):
    if not callback.data or callback.from_user is None:
        return
    parts = callback.data.split(":")
    if len(parts) < 2:
        return
    order_id = int(parts[1])
    user = callback.from_user
    row = await db.order_get(order_id)
    if not row:
        await callback.answer("Заказ не найден", show_alert=True)
        return
    if row[1] != user.id:
        await callback.answer("Эта кнопка доступна только владельцу заказа", show_alert=True)
        return

    submit_result = await db.order_submit_payment(order_id)
    if submit_result == "missing":
        await callback.answer("Заказ не найден", show_alert=True)
        return
    if submit_result == "new":
        await callback.answer("Заявка уже отправлена на проверку оплаты", show_alert=True)
        return
    if submit_result == "done":
        await callback.answer("Заказ уже подтверждён", show_alert=True)
        return
    if submit_result == "cancelled":
        await callback.answer("По этому заказу уже есть решение. Если нужна помощь, напиши менеджеру.", show_alert=True)
        return

    msg = _cb_message(callback)
    user_wait_text = (
        f"⏳ <b>Заявка по заказу #{order_id} отправлена</b>\n\n"
        f"Мы проверим оплату и сразу вернёмся с ответом.\n"
        f"Обычно это занимает до 15 минут.\n\n"
        f"Если хочешь ускорить диалог, напиши: <b>{ADMIN_USERNAME}</b>"
    )
    if msg is not None:
        try:
            await msg.edit_caption(
                caption=user_wait_text,
                parse_mode="HTML",
                reply_markup=None)
        except Exception:
            try:
                await msg.edit_text(
                    user_wait_text,
                    parse_mode="HTML",
                    reply_markup=None)
            except Exception:
                await msg.answer(user_wait_text, parse_mode="HTML")

    username_text = f"@{row[2]}" if row[2] else "нет"
    items_text, _ = _order_items_text(row[5])
    admin_text = (
        f"💳 <b>Оплата по заказу #{order_id} ожидает проверки</b>\n\n"
        f"👤 {row[3] or user.full_name or '—'}\n"
        f"📱 {row[4] or '—'}\n"
        f"🔗 {username_text} · <code>{row[1]}</code>\n\n"
        f"📦 Состав:\n{items_text}\n\n"
        f"💰 К оплате: <b>{fmt(row[6])} сом</b>\n"
        f"📍 Адрес: {row[7] or '—'}\n"
        f"💬 Комментарий к переводу: <code>ORDER {order_id}</code>\n\n"
        f"Пользователь нажал кнопку «Я оплатил». Проверь поступление и выбери решение:"
    )

    from keyboards.admin import order_action_kb
    try:
        await bot.send_message(
            ADMIN_ID,
            admin_text,
            parse_mode="HTML",
            reply_markup=order_action_kb(order_id, user.id))
        if row[8] and row[9]:
            await bot.send_location(ADMIN_ID, row[8], row[9])
    except Exception as e:
        log.error(f"Не удалось уведомить админа о заявке заказа: {e}")

    await callback.answer("Заявка на проверку оплаты отправлена")
    await db.event_log(user.id, "order_paid_pressed", {"order_id": order_id})


def register(dp: Dispatcher):
    dp.message.register(show_cart, F.text == "🛒 Корзина")
    dp.callback_query.register(open_cart_cb, F.data == "open_cart")
    dp.callback_query.register(ignore_cb, F.data == "cart_ignore")
    dp.callback_query.register(add_to_cart, F.data.startswith("addcart:"))
    dp.callback_query.register(inc_cart, F.data.startswith("cinc:"))
    dp.callback_query.register(dec_cart, F.data.startswith("cdec:"))
    dp.callback_query.register(del_from_cart, F.data.startswith("cdel:"))
    dp.callback_query.register(clear_cart, F.data == "cart_clear")
    dp.callback_query.register(checkout, F.data == "checkout")
    dp.callback_query.register(order_single, F.data.startswith("order1:"))
    dp.callback_query.register(order_paid, F.data.startswith("order_paid:"))
    dp.message.register(got_location, OrderState.address, F.location)
    dp.message.register(got_address_prompt,
                        OrderState.address,
                        F.text == "✏️ Ввести адрес вручную")
    dp.message.register(got_address_text, OrderState.address, F.text)
