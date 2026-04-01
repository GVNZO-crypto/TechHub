# ============================================================
#  TechHub KG — handlers/vip.py
#  VIP: оплата через QR Bakai, одноразовые ссылки,
#       ранний доступ, скидки, закрытый канал
# ============================================================

import asyncio
import io
import logging
from datetime import datetime, timedelta
from aiogram import Dispatcher, F, Bot
from aiogram.types import (
    Message, CallbackQuery,
    InlineKeyboardMarkup, InlineKeyboardButton, BufferedInputFile,
)
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

from database import db
from keyboards.user import main_menu_kb, vip_buy_kb # type: ignore
from keyboards.admin import vip_confirm_kb, vip_grant_months_kb
from utils.helpers import fmt, stars
from config import (
    ADMIN_ID, ADMIN_USERNAME,
    VIP_CHANNEL, VIP_QR_CODE, VIP_CARD, VIP_CARD_NAME, VIP_BANK,
    VIP_PRICE_1M, VIP_PRICE_3M, VIP_PRICE_12M, VIP_DISCOUNT,
)

log = logging.getLogger(__name__)

VIP_PRICES = {1: VIP_PRICE_1M, 3: VIP_PRICE_3M, 12: VIP_PRICE_12M}


class VIPAdminState(StatesGroup):
    grant_tg_id  = State()
    grant_months = State()
    revoke_tg_id = State()
    early_pid    = State()


def _cb_message(callback: CallbackQuery) -> Message | None:
    return callback.message if isinstance(callback.message, Message) else None


def _extract_qr_media(message: Message) -> dict | None:
    if message.photo:
        photo = message.photo[-1]
        return {
            "file_id": photo.file_id,
            "file_unique_id": photo.file_unique_id,
            "file_name": "vip_qr.jpg",
            "mime_type": "image/jpeg",
        }

    document = message.document
    if document and (document.mime_type or "").startswith("image/"):
        return {
            "file_id": document.file_id,
            "file_unique_id": document.file_unique_id,
            "file_name": document.file_name or "vip_qr.png",
            "mime_type": document.mime_type or "image/png",
        }

    reply = message.reply_to_message
    if reply is not None and reply is not message:
        return _extract_qr_media(reply)

    return None


def _invalid_remote_file_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return (
        "wrong remote file identifier" in text
        or "can't unserialize it" in text
    )


async def _download_qr_bytes(message: Message, file_id: str) -> bytes | None:
    try:
        file_info = await message.bot.get_file(file_id)
        buffer = io.BytesIO()
        await message.bot.download_file(file_info.file_path, destination=buffer)
        return buffer.getvalue()
    except Exception as e:
        log.warning(f"QR download failed: {e}")
        return None


def _env_qr_file_id() -> str | None:
    value = (VIP_QR_CODE or "").strip()
    if len(value) < 20 or any(ch.isspace() for ch in value):
        return None
    if not all(ord(ch) < 128 for ch in value):
        return None
    return value


async def _send_vip_qr(message: Message, caption: str, reply_markup):
    meta = await db.vip_qr_get_meta()
    if not meta:
        env_qr = _env_qr_file_id()
        if env_qr:
            await db.vip_qr_set(env_qr, source="env_fallback")
            meta = await db.vip_qr_get_meta()

    if not meta:
        return False

    if meta.get("file_bytes"):
        try:
            await message.answer_photo(
                photo=BufferedInputFile(
                    bytes(meta["file_bytes"]),
                    filename=meta.get("file_name") or "vip_qr.png",
                ),
                caption=caption,
                reply_markup=reply_markup,
            )
            return True
        except Exception as e:
            log.warning(f"VIP QR binary send failed: {e}")

    file_id = (meta.get("file_id") or "").strip()
    if not file_id:
        return False

    try:
        await message.answer_photo(
            photo=file_id,
            caption=caption,
            reply_markup=reply_markup,
        )
        return True
    except Exception as e:
        if _invalid_remote_file_error(e):
            await db.vip_qr_mark_broken()
        log.warning(f"VIP QR send failed: {e}")
        return False


# ── Страница VIP ─────────────────────────────────────────────
async def vip_page(message: Message):
    tg_id  = message.from_user.id
    is_vip = await db.vip_is_active(tg_id)

    if is_vip:
        v   = await db.vip_get(tg_id)
        exp = datetime.strptime(v["expires_at"], "%Y-%m-%d %H:%M")
        days_left = (exp - datetime.now()).days
        rows = []
        if VIP_CHANNEL:
            rows.append([InlineKeyboardButton(
                text="📱 Открыть VIP-канал",
                url=f"https://t.me/{VIP_CHANNEL.lstrip('@')}")])
        rows.append([InlineKeyboardButton(
            text="🔄 Продлить VIP",
            callback_data="vip_open")])
        await message.answer(
            f"💎 <b>TechHub VIP активен</b>\n\n"
            f"📅 Статус действует до: <b>{exp.strftime('%d.%m.%Y')}</b>\n"
            f"⏳ Осталось дней: <b>{days_left}</b>\n\n"
            f"<b>Твои привилегии:</b>\n"
            f"⚡ Ранний доступ к новинкам (за 24ч)\n"
            f"💰 Скидка <b>{VIP_DISCOUNT}%</b> на все заказы\n"
            f"📱 Закрытый канал с ноутбуками\n"
            f"🚀 Приоритет обработки заказов",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
        await db.event_log(tg_id, "vip_page_active")
        return

    # Проверяем кол-во подтверждённых заказов
    confirmed = await db.orders_confirmed_count(tg_id)
    if confirmed < 3:
        remaining = 3 - confirmed
        await message.answer(
            f"💎 <b>VIP уровень TechHub</b>\n\n"
            f"⚡ Ранний доступ к новинкам (за 24ч)\n"
            f"💰 Скидка {VIP_DISCOUNT}% на все заказы\n"
            f"📱 Закрытый канал с ноутбуками\n"
            f"🚀 Приоритет обработки заказов\n\n"
            f"━━━━━━━━━━━━━━━━\n"
            f"🔒 VIP открывается после 3 выполненных заказов\n\n"
            f"Твой прогресс: <b>{confirmed}/3</b>\n"
            f"До открытия осталось: <b>{remaining}</b>\n\n"
            f"Сделай ещё "
            f"{'один заказ' if remaining == 1 else f'{remaining} заказа'}"
            f", и доступ откроется автоматически.",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(
                    text="🛍 Перейти в каталог", callback_data="back_cats")
            ]]))
    else:
        await message.answer(
            f"💎 <b>VIP доступ открыт</b>\n\n"
            f"Ты уже оформил <b>{confirmed}</b> заказов в TechHub KG, поэтому можешь подключить VIP.\n\n"
            f"<b>Что входит:</b>\n\n"
            f"⚡ <b>Ранний доступ к новинкам</b>\n"
            f"   Видишь товары за 24ч до публикации\n\n"
            f"💰 <b>Скидка {VIP_DISCOUNT}% на все заказы</b>\n"
            f"   Применяется автоматически\n\n"
            f"📱 <b>Закрытый VIP-канал</b>\n"
            f"   Ноутбуки напрямую от поставщиков\n\n"
            f"🚀 <b>Приоритет обработки заказов</b>\n\n"
            f"Выбери подходящий срок подписки:",
            parse_mode="HTML",
            reply_markup=vip_buy_kb(VIP_PRICE_1M, VIP_PRICE_3M, VIP_PRICE_12M))
    await db.event_log(tg_id, "vip_page_locked" if confirmed < 3 else "vip_page_available")


async def vip_open_cb(callback: CallbackQuery):
    tg_id     = callback.from_user.id
    confirmed = await db.orders_confirmed_count(tg_id)
    if confirmed < 3 and not await db.vip_is_active(tg_id):
        remaining = 3 - confirmed
        await callback.answer(
            f"Чтобы открыть VIP, осталось ещё {remaining} выполненных заказа",
            show_alert=True)
        return
    msg = _cb_message(callback)
    if msg is None:
        await callback.answer("Открываю варианты VIP", show_alert=True)
        return
    try:
        await msg.edit_reply_markup(
            reply_markup=vip_buy_kb(
                VIP_PRICE_1M, VIP_PRICE_3M, VIP_PRICE_12M))
    except Exception:
        pass
    await callback.answer()


# ── Оформление оплаты ────────────────────────────────────────
async def vip_order(callback: CallbackQuery):
    months = int(callback.data.split(":")[1])
    amount = VIP_PRICES.get(months, VIP_PRICE_1M)
    tg_id  = callback.from_user.id
    msg = _cb_message(callback)
    if msg is None:
        await callback.answer("Не удалось открыть оплату. Попробуй ещё раз из чата с ботом.", show_alert=True)
        return

    payment_id = await db.vip_payment_create(tg_id, months, amount)

    try:
        await msg.delete()
    except Exception:
        pass

    # Шаг 1 — привилегии + реквизиты
    priv_text = (
        f"💎 <b>VIP доступ на {months} мес. · {fmt(amount)} сом</b>\n\n"
        f"<b>Что активируется после подтверждения:</b>\n"
        f"⚡ Ранний доступ к новинкам (за 24ч)\n"
        f"💰 Скидка {VIP_DISCOUNT}% на ВСЕ заказы автоматически\n"
        f"📱 Закрытый канал с ноутбуками от поставщиков\n"
        f"🚀 Приоритет обработки заказов\n\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"<b>Реквизиты для оплаты:</b>\n\n"
        f"🏦 <b>{VIP_BANK}</b>\n"
        f"💳 Карта: <code>{VIP_CARD}</code>\n"
        f"👤 Получатель: <b>{VIP_CARD_NAME}</b>\n\n"
        f"💬 <b>Комментарий к переводу:</b>\n"
        f"<code>VIP {tg_id}</code>\n\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"💰 Сумма: <b>{fmt(amount)} сом</b>\n\n"
        f"Ниже QR для быстрой оплаты:"
    )
    await msg.answer(priv_text, parse_mode="HTML")

    # Шаг 2 — QR код + кнопка "Я оплатил"
    paid_kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text="✅ Я оплатил",
            callback_data=f"vip_paid:{payment_id}:{tg_id}:{months}:{amount}")
    ]])

    fallback_text = (
        "📲 Используй реквизиты выше для оплаты.\n\n"
        "После перевода нажми кнопку ниже, чтобы отправить заявку на активацию."
    )
    sent = await _send_vip_qr(
        msg,
        caption=(
            "📲 QR код загружен из базы данных.\n\n"
            "Отсканируй его или переведи вручную по реквизитам выше, "
            "а после оплаты нажми кнопку ниже."
        ),
        reply_markup=paid_kb,
    )
    if not sent:
        log.warning("VIP QR is missing in database")
        await msg.answer(
            "⚠️ QR код пока не загружен в базу данных.\n\n"
            f"{fallback_text}",
            reply_markup=paid_kb)

    await callback.answer()
    await db.event_log(tg_id, "vip_order_start",
                       {"months": months, "amount": amount})


# ── Пользователь нажал "Я оплатил" ───────────────────────────
async def vip_paid(callback: CallbackQuery, bot: Bot):
    await callback.answer(
        "Заявку отправляй только после реального перевода.\n"
        "Администратор проверит оплату и активирует VIP.",
        show_alert=True)

    parts      = callback.data.split(":")
    payment_id = int(parts[1])
    tg_id      = int(parts[2])
    months     = int(parts[3])
    amount     = int(parts[4])
    user       = callback.from_user
    msg        = _cb_message(callback)

    # Обновляем сообщение покупателю
    if msg is not None:
        try:
            await msg.edit_caption(
                caption=(
                    f"⏳ <b>Заявка на VIP отправлена</b>\n\n"
                    f"Осталось дождаться подтверждения оплаты.\n"
                    f"Обычно активация занимает до 15 минут.\n\n"
                    f"Если ответ задерживается, напиши: {ADMIN_USERNAME}"),
                parse_mode="HTML")
        except Exception:
            try:
                await msg.edit_text(
                    f"⏳ <b>Заявка на VIP отправлена</b>\n\n"
                    f"Ждём подтверждения оплаты. Обычно активация занимает до 15 минут.",
                    parse_mode="HTML")
            except Exception:
                pass

    # Уведомление тебе
    try:
        await bot.send_message(
            ADMIN_ID,
            f"💎 <b>Новая заявка на VIP</b>\n\n"
            f"👤 {user.full_name}\n"
            f"🔗 @{user.username or '—'} · <code>{tg_id}</code>\n\n"
            f"📅 Срок: <b>{months} мес.</b>\n"
            f"💰 Сумма: <b>{fmt(amount)} сом</b>\n\n"
            f"Комментарий к переводу:\n"
            f"<code>VIP {tg_id}</code>\n\n"
            f"Проверьте поступление в {VIP_BANK} и подтвердите оплату:",
            parse_mode="HTML",
            reply_markup=vip_confirm_kb(payment_id, tg_id, months))
    except Exception as e:
        log.error(f"Не удалось уведомить админа о VIP заявке: {e}")

    await db.event_log(tg_id, "vip_paid_pressed",
                       {"payment_id": payment_id, "months": months})


# ── Подтверждение оплаты (тобой) ─────────────────────────────
async def vip_confirm(callback: CallbackQuery, bot: Bot):
    if callback.from_user.id != ADMIN_ID:
        return
    parts      = callback.data.split(":")
    payment_id = int(parts[1])
    tg_id      = int(parts[2])
    months     = int(parts[3])

    row = await db.vip_payment_confirm(payment_id)
    if not row:
        await callback.answer("Платёж не найден", show_alert=True)
        return
    msg = _cb_message(callback)

    expires_at = await db.vip_grant(tg_id, months, granted_by="payment")
    exp_str    = expires_at.strftime("%d.%m.%Y")

    # Одноразовая ссылка в VIP канал (сгорает после 1 использования)
    invite_link = None
    if VIP_CHANNEL:
        try:
            link = await bot.create_chat_invite_link(
                VIP_CHANNEL,
                member_limit=1,
                expire_date=int(
                    (datetime.now() + timedelta(hours=48)).timestamp()))
            invite_link = link.invite_link
        except Exception as e:
            log.warning(f"Invite link error: {e}")

    # Сообщение покупателю
    kb_rows = []
    if invite_link:
        kb_rows.append([InlineKeyboardButton(
            text="📱 Войти в VIP-канал →",
            url=invite_link)])
    kb_rows.append([InlineKeyboardButton(
        text="🗂 В каталог", callback_data="back_cats")])

    try:
        await bot.send_message(
            tg_id,
            f"💎 <b>VIP активирован</b>\n\n"
            f"📅 Доступ открыт до: <b>{exp_str}</b>\n\n"
            f"<b>Привилегии уже работают:</b>\n"
            f"⚡ Ранний доступ к новинкам (за 24ч)\n"
            f"💰 Скидка {VIP_DISCOUNT}% на все заказы\n"
            f"📱 Закрытый канал с ноутбуками\n"
            f"🚀 Приоритет обработки заказов\n\n"
            f"{'⚠️ Ссылка в VIP-канал одноразовая, открой её сразу.' if invite_link else ''}",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows))
    except Exception as e:
        log.error(f"Не удалось уведомить {tg_id}: {e}")

    if msg is not None:
        await msg.edit_text(
            f"✅ <b>VIP подтверждён!</b>\n\n"
            f"Пользователь: <code>{tg_id}</code>\n"
            f"{months} мес. · до {exp_str}\n\n"
            f"{'Ссылка отправлена.' if invite_link else '⚠️ Ссылку создать не удалось.'}",
            parse_mode="HTML")

    await callback.answer("VIP подтверждён")

    await db.event_log(tg_id, "vip_activated",
                       {"months": months, "expires": exp_str})


# ── Отказ в оплате ────────────────────────────────────────────
async def vip_fail(callback: CallbackQuery, bot: Bot):
    if callback.from_user.id != ADMIN_ID:
        return
    parts    = callback.data.split(":")
    buyer_id = int(parts[2])
    msg = _cb_message(callback)
    try:
        await bot.send_message(
            buyer_id,
            f"❌ <b>Оплата пока не подтверждена</b>\n\n"
            f"Мы не нашли перевод по этой заявке.\n\n"
            f"Проверь, пожалуйста:\n"
            f"· карту: <code>{VIP_CARD}</code>\n"
            f"· сумму перевода\n"
            f"· комментарий: <code>VIP {buyer_id}</code>\n\n"
            f"Если оплата уже прошла, отправь чек менеджеру:\n"
            f"<b>{ADMIN_USERNAME}</b>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(
                    text="💬 Написать менеджеру + скинуть чек",
                    url=f"https://t.me/{ADMIN_USERNAME.lstrip('@')}")
            ]]))
    except Exception:
        pass
    if msg is not None:
        await msg.edit_text("❌ Уведомление об отказе отправлено пользователю.")
    await callback.answer("Отказ отправлен")


# ── Команда /setqr ────────────────────────────────────────────
async def set_qr(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    media = _extract_qr_media(message)
    if media is not None:
        file_bytes = await _download_qr_bytes(message, media["file_id"])
        await db.vip_qr_set(
            media["file_id"],
            media["file_unique_id"],
            file_name=media.get("file_name"),
            mime_type=media.get("mime_type"),
            file_bytes=file_bytes,
        )
        await message.answer(
            f"✅ <b>QR код сохранён в базе данных</b>\n\n"
            f"🧾 File ID: <code>{media['file_id']}</code>\n"
            f"🗂 Ключ: <code>vip_qr</code>\n\n"
            f"Теперь бот будет брать QR из БД как основной источник при отправке VIP и оплаты заказов.\n"
            f"{'Бинарная копия изображения тоже сохранена в SQLite.' if file_bytes else 'Не удалось скачать бинарную копию, но file_id сохранён.'}",
            parse_mode="HTML")
    else:
        await message.answer(
            "Пришли QR код одним из способов:\n"
            "1. фото с подписью /setqr\n"
            "2. изображение-документ с подписью /setqr\n"
            "3. команду /setqr в ответ на уже отправленное фото")


# ── Admin VIP управление ─────────────────────────────────────
async def admin_vip_menu(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    active   = await db.vip_active_list()
    expiring = await db.vip_expiring(days=3)
    warn = (f"\n⚠️ Истекает у {len(expiring)} чел. через 3 дня"
            if expiring else "")
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    builder.button(text="➕ Выдать VIP",   callback_data="avip:grant")
    builder.button(text="❌ Забрать VIP",  callback_data="avip:revoke")
    builder.button(text="📋 Список VIP",   callback_data="avip:list")
    builder.button(text="⚡ Ранний анонс", callback_data="avip:early")
    builder.adjust(2)
    await message.answer(
        f"💎 <b>VIP управление</b>\n\n"
        f"Активных VIP: <b>{len(active)}</b>{warn}",
        parse_mode="HTML",
        reply_markup=builder.as_markup())


async def admin_vip_cb(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        return
    action = callback.data.split(":")[1]
    from keyboards.user import cancel_kb as ckb
    msg = _cb_message(callback)

    if action == "list":
        active = await db.vip_active_list()
        if not active:
            await callback.answer("Нет активных VIP", show_alert=True)
            return
        text = f"💎 <b>Активные VIP ({len(active)}):</b>\n\n"
        for v in active:
            u = await db.user_get(v[1])
            name  = u[2] if u else f"ID {v[1]}"
            uname = f"@{u[1]}" if u and u[1] else "—"
            exp   = datetime.strptime(v[4], "%Y-%m-%d %H:%M")
            days  = (exp - datetime.now()).days
            icon  = "⚠️" if days <= 3 else "💎"
            text += f"{icon} {name} · {uname}\n   до {exp.strftime('%d.%m.%Y')} · {days} дн.\n\n"
        if len(text) > 4000:
            text = text[:3990] + "..."
        if msg is not None:
            await msg.edit_text(text, parse_mode="HTML")
        await callback.answer()

    elif action == "grant":
        await state.set_state(VIPAdminState.grant_tg_id)
        if msg is not None:
            await msg.answer(
                "Введи Telegram ID пользователя:",
                reply_markup=ckb())
        await callback.answer()

    elif action == "revoke":
        await state.set_state(VIPAdminState.revoke_tg_id)
        if msg is not None:
            await msg.answer(
                "Введи Telegram ID для отзыва VIP:",
                reply_markup=ckb())
        await callback.answer()

    elif action == "early":
        await state.set_state(VIPAdminState.early_pid)
        if msg is not None:
            await msg.answer(
                "⚡ Введи ID товара для раннего анонса VIP:\n"
                "(VIP получат сейчас, публичный канал — через 24ч)",
                reply_markup=ckb())
        await callback.answer()


async def admin_grant_id(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено.")
        return
    try:
        target = int(message.text.strip())
    except ValueError:
        await message.answer("Введи числовой ID")
        return
    await state.update_data(vip_target=target)
    await state.set_state(VIPAdminState.grant_months)
    await message.answer(
        f"ID: <code>{target}</code>\nНа сколько?",
        parse_mode="HTML",
        reply_markup=vip_grant_months_kb())


async def admin_grant_months(callback: CallbackQuery, state: FSMContext,
                              bot: Bot):
    if callback.from_user.id != ADMIN_ID:
        return
    months    = int(callback.data.split(":")[1])
    data      = await state.get_data()
    target_id = data.get("vip_target")
    await state.clear()
    if not target_id:
        await callback.answer("Ошибка", show_alert=True)
        return
    msg = _cb_message(callback)

    expires = await db.vip_grant(target_id, months, granted_by="admin")
    exp_str = "навсегда" if months == 9999 else expires.strftime("%d.%m.%Y")

    invite_link = None
    if VIP_CHANNEL:
        try:
            link = await bot.create_chat_invite_link(
                VIP_CHANNEL, member_limit=1,
                expire_date=int(
                    (datetime.now() + timedelta(hours=24)).timestamp()))
            invite_link = link.invite_link
        except Exception as e:
            log.warning(f"Invite link: {e}")

    kb = []
    if invite_link:
        kb.append([InlineKeyboardButton(
            text="📱 Войти в VIP-канал", url=invite_link)])

    try:
        await bot.send_message(
            target_id,
            f"💎 <b>Тебе выдан VIP статус!</b>\n\n"
            f"✅ До: <b>{exp_str}</b>\n\n"
            f"⚡ Ранний доступ к новинкам\n"
            f"💰 Скидка {VIP_DISCOUNT}% на заказы\n"
            f"📱 Закрытый канал с ноутбуками\n"
            f"🚀 Приоритет обработки",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=kb) if kb else None)
    except Exception as e:
        log.error(f"Не удалось уведомить {target_id}: {e}")
        if msg is not None:
            await msg.answer(
                f"⚠️ VIP выдан, но уведомить {target_id} не удалось.")

    if msg is not None:
        await msg.edit_text(
            f"✅ VIP выдан <code>{target_id}</code> · до {exp_str}",
            parse_mode="HTML")
    await callback.answer("VIP выдан")


async def admin_revoke_id(message: Message, state: FSMContext, bot: Bot):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено.")
        return
    try:
        target = int(message.text.strip())
    except ValueError:
        await message.answer("Введи числовой ID")
        return
    await state.clear()
    await db.vip_revoke(target)
    await message.answer(f"❌ VIP отозван у {target}")
    try:
        await bot.send_message(
            target,
            f"❌ Твой VIP статус отозван.\n"
            f"По вопросам: {ADMIN_USERNAME}")
    except Exception:
        pass


async def admin_early_pid(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено.")
        return
    pid = message.text.strip().lower()
    row = await db.product_get(pid)
    if not row:
        await message.answer(f"Товар «{pid}» не найден.")
        return
    await state.clear()
    await db.vip_early_add(pid, hours=24)
    active = await db.vip_active_list()
    await message.answer(
        f"✅ <b>Ранний анонс поставлен!</b>\n\n"
        f"Товар: <b>{row[2]}</b>\n"
        f"VIP получат: <b>{len(active)}</b> чел.\n"
        f"Публичный канал: через 24 часа",
        parse_mode="HTML")


def register(dp: Dispatcher):
    from aiogram.filters import Command
    dp.message.register(vip_page, F.text == "💎 VIP")
    dp.callback_query.register(vip_open_cb, F.data == "vip_open")
    dp.callback_query.register(vip_order, F.data.startswith("vip_order:"))
    dp.callback_query.register(vip_paid, F.data.startswith("vip_paid:"))
    dp.callback_query.register(vip_confirm, F.data.startswith("vip_ok:"))
    dp.callback_query.register(vip_fail, F.data.startswith("vip_fail:"))
    dp.message.register(set_qr, Command("setqr"))
    dp.message.register(set_qr, F.photo, F.caption.startswith("/setqr"))
    dp.message.register(set_qr, F.document, F.caption.startswith("/setqr"))
    dp.message.register(admin_vip_menu, F.text == "💎 VIP управление")
    dp.callback_query.register(admin_vip_cb, F.data.startswith("avip:"))
    dp.message.register(admin_grant_id, VIPAdminState.grant_tg_id)
    dp.callback_query.register(admin_grant_months, F.data.startswith("vip_gm:"))
    dp.message.register(admin_revoke_id, VIPAdminState.revoke_tg_id)
    dp.message.register(admin_early_pid, VIPAdminState.early_pid)
