# ============================================================
#  TechHub KG — handlers/orders.py
#  История заказов + отзывы + быстрый ответ админа
# ============================================================

import asyncio
import json
import logging
from aiogram import Dispatcher, F, Bot
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from database import db
from keyboards.user import main_menu_kb, review_stars_kb
from keyboards.admin import order_action_kb
from utils.helpers import fmt, stars
from config import ADMIN_ID, ADMIN_USERNAME, VIP_DISCOUNT

log = logging.getLogger(__name__)


class ReviewState(StatesGroup):
    text = State()


def _cb_message(callback: CallbackQuery) -> Message | None:
    return callback.message if isinstance(callback.message, Message) else None


def _order_meta(items_json: str) -> tuple[int, str]:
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

    if not names:
        return total_qty, "—"
    preview = ", ".join(names[:2])
    if len(names) > 2:
        preview += f" и ещё {len(names) - 2}"
    return total_qty, preview


# ── Мои заказы ───────────────────────────────────────────────
async def my_orders(message: Message):
    if message.from_user is None:
        return
    orders = await db.orders_by_user(message.from_user.id)
    if not orders:
        await message.answer(
            "📋 <b>Заказов пока нет</b>\n\nКогда оформим первый заказ, вся история появится здесь.",
            parse_mode="HTML",
            reply_markup=main_menu_kb())
        return
    icons = {
        "pending_payment": "💳",
        "new": "⏳",
        "delivery": "🚚",
        "done": "✅",
        "cancelled": "❌",
    }
    labels = {
        "pending_payment": "Ожидает оплаты",
        "new": "Проверяем оплату",
        "delivery": "В доставке",
        "done": "Завершён",
        "cancelled": "Отклонён",
    }
    text = "📋 <b>История заказов</b>\n\n"
    for o in orders:
        icon = icons.get(o[10], "❓")
        label = labels.get(o[10], o[10])
        items_qty, preview = _order_meta(o[5])
        discount_amount = int(o[14] or 0) if len(o) > 14 and o[14] else 0
        discount_line = f"\n🎁 Скидка: -{fmt(discount_amount)} сом" if discount_amount else ""
        text += (
            f"{icon} <b>#{o[0]}</b> · {o[11][:10]}\n"
            f"📦 {items_qty or 0} шт. · {preview}\n"
            f"💰 {fmt(o[6])} сом · {label}{discount_line}\n"
            f"📍 {o[7] or '—'}\n\n"
        )
    await message.answer(text, parse_mode="HTML", reply_markup=main_menu_kb())


# ── Быстрый ответ на заказ (кнопки у уведомления) ────────────
async def admin_order_action(callback: CallbackQuery, bot: Bot):
    if callback.from_user is None or callback.from_user.id != ADMIN_ID:
        return
    if not callback.data:
        return
    parts = callback.data.split(":")
    if len(parts) < 4:
        return
    action = parts[1]
    order_id = int(parts[2])
    buyer_id = int(parts[3])
    row = await db.order_get(order_id)
    if not row:
        await callback.answer("Заказ не найден", show_alert=True)
        return
    current_status = row[10]

    if action == "delivery":
        if current_status == "done":
            await callback.answer("Этот заказ уже завершён", show_alert=True)
            return
        if current_status == "delivery":
            await callback.answer("Заказ уже передан в доставку", show_alert=True)
            return
        if current_status == "cancelled":
            await callback.answer("По этому заказу уже отправлен отказ", show_alert=True)
            return
        if current_status == "pending_payment":
            await callback.answer("Покупатель ещё не отправил заявку об оплате", show_alert=True)
            return

        result = await db.order_start_delivery(order_id)
        if not result or not result.get("ok"):
            issues = result.get("issues") if isinstance(result, dict) else None
            if issues and isinstance(callback.message, Message):
                await callback.message.answer(
                    "⚠️ <b>Заказ пока нельзя передать в доставку</b>\n\n"
                    + "\n".join(f"• {issue}" for issue in issues),
                    parse_mode="HTML")
            reason = result.get("reason") if isinstance(result, dict) else None
            human_reason = {
                "missing": "Заказ не найден",
                "already_done": "Этот заказ уже завершён",
                "already_delivery": "Заказ уже находится в доставке",
                "cancelled": "Заказ уже отменён",
                "pending_payment": "Покупатель ещё не отправил заявку об оплате",
                "bad_items": "Не удалось прочитать состав заказа",
            }.get(reason, "Подтверждение остановлено: остатки или доступность товара изменились")
            await callback.answer(human_reason, show_alert=True)
            return
        await callback.answer("🚚 Заказ передан в доставку")
        if isinstance(callback.message, Message):
            try:
                await callback.message.edit_reply_markup(reply_markup=None)
            except Exception:
                pass
        try:
            await bot.send_message(
                buyer_id,
                f"🚚 <b>Оплата по заказу #{order_id} подтверждена</b>\n\n"
                f"Заказ передан в доставку.\n"
                f"Когда доставка завершится, мы сообщим отдельно.\n"
                f"Если понадобится уточнение, напиши: {ADMIN_USERNAME}",
                parse_mode="HTML")
        except Exception as e:
            log.warning(f"Не удалось уведомить покупателя {buyer_id}: {e}")

        low = await db.products_low_stock(threshold=1)
        if low:
            low_text = "⚠️ <b>Заканчивается:</b>\n" + "\n".join(
                f"· {p[2]} — {p[6]} шт." for p in low[:5])
            try:
                await bot.send_message(ADMIN_ID, low_text, parse_mode="HTML")
            except Exception:
                pass

        await db.event_log(buyer_id, "order_confirmed", {"order_id": order_id})

    elif action == "done":
        result = await db.order_complete(order_id)
        if not result or not result.get("ok"):
            issues = result.get("issues") if isinstance(result, dict) else None
            if issues and isinstance(callback.message, Message):
                await callback.message.answer(
                    "⚠️ <b>Заказ пока нельзя завершить</b>\n\n"
                    + "\n".join(f"• {issue}" for issue in issues),
                    parse_mode="HTML")
            reason = result.get("reason") if isinstance(result, dict) else None
            human_reason = {
                "missing": "Заказ не найден",
                "already_done": "Этот заказ уже завершён",
                "cancelled": "Заказ уже отменён",
                "pending_payment": "Покупатель ещё не отправил заявку об оплате",
                "bad_items": "Не удалось прочитать состав заказа",
            }.get(reason, "Завершение остановлено: проверь состояние заказа и остатки")
            await callback.answer(human_reason, show_alert=True)
            return
        await callback.answer("✅ Заказ завершён")
        if isinstance(callback.message, Message):
            try:
                await callback.message.edit_reply_markup(reply_markup=None)
            except Exception:
                pass
        try:
            await bot.send_message(
                buyer_id,
                f"✅ <b>Заказ #{order_id} завершён</b>\n\n"
                f"Спасибо за покупку в TechHub.\n"
                f"Если понадобится уточнение, напиши: {ADMIN_USERNAME}",
                parse_mode="HTML")
        except Exception as e:
            log.warning(f"Не удалось уведомить покупателя {buyer_id}: {e}")

        if result.get("updated_items"):
            low = await db.products_low_stock(threshold=1)
        else:
            low = []
        if low:
            low_text = "⚠️ <b>Заканчивается:</b>\n" + "\n".join(
                f"· {p[2]} — {p[6]} шт." for p in low[:5])
            try:
                await bot.send_message(ADMIN_ID, low_text, parse_mode="HTML")
            except Exception:
                pass

        await db.event_log(buyer_id, "order_completed", {"order_id": order_id})
        asyncio.create_task(_check_vip_offer(bot, buyer_id))
        asyncio.create_task(_ask_review(bot, buyer_id, order_id))

    elif action == "cancel":
        if current_status == "done":
            await callback.answer("Этот заказ уже завершён", show_alert=True)
            return
        if current_status == "delivery":
            await callback.answer("Нельзя отменить заказ после передачи в доставку без ручного возврата остатков", show_alert=True)
            return
        if current_status == "cancelled":
            await callback.answer("По этому заказу уже отправлен отказ", show_alert=True)
            return
        if current_status == "pending_payment":
            await callback.answer("Покупатель ещё не отправил заявку об оплате", show_alert=True)
            return
        await db.order_set_status(order_id, "cancelled")
        await callback.answer("❌ Заказ отклонён")
        if isinstance(callback.message, Message):
            try:
                await callback.message.edit_reply_markup(reply_markup=None)
            except Exception:
                pass
        try:
            await bot.send_message(
                buyer_id,
                f"❌ <b>Оплата по заказу #{order_id} пока не подтверждена</b>\n\n"
                f"Если перевод уже прошёл, отправь чек менеджеру: {ADMIN_USERNAME}\n"
                f"Если не успел оплатить, можно оформить заказ заново.",
                parse_mode="HTML")
        except Exception as e:
            log.warning(f"cancel notify {buyer_id}: {e}")


async def _check_vip_offer(bot: Bot, tg_id: int):
    if await db.vip_is_active(tg_id):
        return
    count = await db.orders_confirmed_count(tg_id)
    if count == 3:
        await asyncio.sleep(3)
        try:
            from keyboards.user import vip_buy_kb
            from config import VIP_PRICE_1M, VIP_PRICE_3M, VIP_PRICE_12M
            await bot.send_message(
                tg_id,
                f"🎉 <b>Ты уже оформил 3 заказа в TechHub KG</b>\n\n"
                f"Это отличный повод открыть для тебя <b>VIP доступ</b>.\n\n"
                f"Что внутри:\n"
                f"⚡ Новинки за 24 часа до публикации\n"
                f"💰 Скидка {VIP_DISCOUNT}% на все заказы\n"
                f"📱 Закрытый канал с выгодными позициями\n\n"
                f"Хочешь открыть VIP прямо сейчас?",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(
                        text="💎 Хочу VIP",
                        callback_data="vip_open")],
                    [InlineKeyboardButton(
                        text="Может позже",
                        callback_data="vip_later")],
                ]))
        except Exception as e:
            log.warning(f"VIP offer {tg_id}: {e}")


async def _ask_review(bot: Bot, buyer_id: int, order_id: int):
    await asyncio.sleep(2)
    if await db.review_exists(order_id):
        return
    try:
        await bot.send_message(
            buyer_id,
            "🙏 Как тебе заказ из TechHub?\n\nОставь короткий отзыв, это займёт меньше минуты:",
            reply_markup=review_stars_kb(order_id))
    except Exception as e:
        log.warning(f"Review ask {buyer_id}: {e}")


# ── Отзывы ───────────────────────────────────────────────────
async def review_stars(callback: CallbackQuery, state: FSMContext):
    if not callback.data:
        return
    parts = callback.data.split(":")
    if len(parts) < 3:
        return
    order_id = int(parts[1])
    rating = int(parts[2])
    if await db.review_exists(order_id):
        await callback.answer("Ты уже оставил отзыв", show_alert=True)
        return
    await state.update_data(rev_order=order_id, rev_rating=rating)
    await state.set_state(ReviewState.text)
    msg = _cb_message(callback)
    if msg is not None:
        await msg.edit_text(
            f"Оценка: {stars(rating)}\n\n"
            f"Если хочешь, напиши пару слов о заказе.\n"
            f"Или отправь <code>.</code>, чтобы пропустить текст.",
            parse_mode="HTML")
        await callback.answer()
    else:
        await callback.answer("Оценка принята. Можешь написать текст отзыва следующим сообщением.")


async def review_text_handler(message: Message, state: FSMContext, bot: Bot):
    if message.from_user is None:
        return
    data = await state.get_data()
    await state.clear()
    text = "" if message.text == "." else (message.text or "")
    await db.review_add(
        message.from_user.id,
        data["rev_order"],
        data["rev_rating"],
        text)
    user = message.from_user
    try:
        await bot.send_message(
            ADMIN_ID,
            f"⭐ <b>Новый отзыв!</b>\n\n"
            f"👤 {user.full_name or '—'} @{user.username or '—'}\n"
            f"Оценка: {stars(data['rev_rating'])} ({data['rev_rating']}/5)\n"
            f"Заказ #{data['rev_order']}\n\n"
            f"💬 {text or '(без текста)'}",
            parse_mode="HTML")
    except Exception:
        pass
    await message.answer(
        f"🙏 Спасибо за отзыв!\n\nТвоя оценка: {stars(data['rev_rating'])}",
        reply_markup=main_menu_kb())
    await db.event_log(message.from_user.id, "review_left",
                       {"rating": data["rev_rating"]})


async def vip_later(callback: CallbackQuery):
    await callback.answer("Раздел 💎 VIP всегда доступен в главном меню.")
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass


def register(dp: Dispatcher):
    dp.message.register(my_orders, F.text == "📋 Мои заказы")
    dp.callback_query.register(
        admin_order_action, F.data.startswith("adm_ord:"))
    dp.callback_query.register(
        review_stars, F.data.startswith("rev_stars:"))
    dp.message.register(review_text_handler, ReviewState.text)
    dp.callback_query.register(vip_later, F.data == "vip_later")
