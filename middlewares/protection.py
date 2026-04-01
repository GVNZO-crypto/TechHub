# ============================================================
#  TechHub KG — middlewares/protection.py
#  Проверка бана и антимат в одном middleware
# ============================================================

import re
import logging
from typing import Any, Awaitable, Callable
from aiogram import BaseMiddleware
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton

from database import db
from config import ADMIN_ID, ADMIN_USERNAME

log = logging.getLogger(__name__)

# Паттерн мата
_MAT = re.compile(
    r"[хx][уyu][йиеёяju]|[пp][иi][зz3][дd]|[еeё][бb][аaуuиiёе]"
    r"|[бb][л][яja]|[сs][уu][кk][аa]|[мm][уu][дd][аa]"
    r"|[нn][аa][хx]|[гg][оo][вv][нn][оo]|[тt][рr][аa][хx]"
    r"|fuck|shit|bitch|cunt|asshole",
    re.IGNORECASE | re.UNICODE,
)

# Кнопки бота — разрешённые тексты
_KNOWN = {
    "🗂 Каталог","🔍 Поиск","🛒 Корзина","💡 Подбор по бюджету",
    "📋 Мои заказы","💎 VIP","👥 Рефералка","📞 Связаться","ℹ️ О нас",
    "📱 Поделиться номером","⏭ Пропустить","❌ Отмена",
    "📍 Отправить геолокацию","✏️ Ввести адрес вручную",
    "⏭ Без фото","🚀 Сейчас",
    "📊 Статистика","📦 Остатки","➕ Добавить товар","✏️ Изменить товар",
    "🛒 Заказы","👥 Пользователи","⭐ Отзывы","👥 Рефералы",
    "⚡ Флэш-продажа","🔴 Остановить флэш","📤 Автопостинг","📢 Рассылка",
    "💎 VIP управление","📈 Аналитика","🏠 Выход",
}

# Сколько дней бана за каждое нарушение
_BAN_DAYS = [1, 7, 0]  # 0 = навсегда

# Счётчик непонятных сообщений
_unknown: dict[int, int] = {}


class ProtectionMiddleware(BaseMiddleware):

    async def __call__(
        self,
        handler: Callable[[Message, dict[str, Any]], Awaitable[Any]],
        event: Message,
        data: dict[str, Any],
    ) -> Any:
        if not isinstance(event, Message):
            return await handler(event, data)
        if not event.from_user:
            return await handler(event, data)

        uid = event.from_user.id
        if uid == ADMIN_ID:
            return await handler(event, data)

        # 1. Проверка бана
        ban_row = await db.ban_get(uid)
        if ban_row and await db.ban_is_active(uid):
            until = "навсегда" if ban_row[3] else ban_row[2][:10]
            await event.answer(
                f"🚫 Ты заблокирован до <b>{until}</b>.\n"
                f"По вопросам: {ADMIN_USERNAME}",
                parse_mode="HTML")
            return

        # 2. Антимат
        text = event.text or event.caption or ""
        if _MAT.search(text):
            count = await db.violation_add(uid)
            step  = min(count - 1, len(_BAN_DAYS) - 1)
            days  = _BAN_DAYS[step]
            try:
                await event.delete()
            except Exception:
                pass
            user = event.from_user
            word = "день" if days == 1 else ("дня" if days in (2,3,4) else "дней")

            if days == 0:
                await db.ban_set(uid, 0, "мат (3-е нарушение)")
                msg = (f"🚫 <b>{user.first_name}</b>, сообщение удалено.\n"
                       f"За систематическое использование мата — <b>бан навсегда</b>.")
            else:
                await db.ban_set(uid, days, f"мат ({count}-е нарушение)")
                msg = (f"🚫 <b>{user.first_name}</b>, сообщение удалено.\n"
                       f"Нецензурная лексика запрещена.\n"
                       f"Бан на <b>{days} {word}</b>. "
                       f"Следующее нарушение — более длительный бан.")

            await event.answer(msg, parse_mode="HTML")

            # Уведомление админу
            try:
                from aiogram import Bot
                bot: Bot = data["bot"]
                await bot.send_message(
                    ADMIN_ID,
                    f"⚠️ <b>Нарушение #{count}</b>\n"
                    f"👤 {user.full_name} · @{user.username or '—'} · <code>{uid}</code>\n"
                    f"Бан: {'навсегда' if days == 0 else f'{days} {word}'}\n"
                    f"Текст: «{text[:100]}»",
                    parse_mode="HTML")
            except Exception as e:
                log.warning(f"Не удалось уведомить админа о нарушении: {e}")
            return

        # 3. Неизвестное сообщение (не кнопка и не команда)
        if (event.text
                and not event.text.startswith("/")
                and event.text not in _KNOWN
                and not event.contact
                and not event.location
                and not event.photo
                and not event.video
                and not event.document
                and not event.voice
                and not event.sticker
                and not event.animation):

            streak = _unknown.get(uid, 0) + 1
            _unknown[uid] = streak

            if streak == 1:
                await event.answer(
                    "🤖 Я не понимаю это сообщение.\n"
                    "Используй кнопки меню 👇",
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(
                            text="🏠 Главное меню",
                            callback_data="main_menu")]
                    ]))
            elif streak == 2:
                await event.answer(
                    "👆 Пожалуйста, используй кнопки - "
                    "я бот и не читаю произвольные сообщения.\n\n"
                    "Вопросы менеджеру - нажми 📞 Связаться")
            else:
                _unknown[uid] = 0
                await event.answer(
                    f"📞 Похоже нужна помощь!\n\n"
                    f"Напиши напрямую: <b>0550-265-300</b> (WhatsApp)\n"
                    f"Или: {ADMIN_USERNAME}",
                    parse_mode="HTML")
            return

        # Сбрасываем счётчик непонятных если пришло нормальное сообщение
        _unknown.pop(uid, None)
        return await handler(event, data)
