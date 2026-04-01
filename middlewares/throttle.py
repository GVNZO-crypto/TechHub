# ============================================================
#  TechHub KG — middlewares/throttle.py
#  Антиспам через middleware
# ============================================================

import time
from typing import Any, Awaitable, Callable
from aiogram import BaseMiddleware
from aiogram.types import Message


class ThrottleMiddleware(BaseMiddleware):
    def __init__(self, rate: float = 0.5):
        self.rate = rate
        self._last: dict[int, float] = {}

    async def __call__(
        self,
        handler: Callable[[Message, dict[str, Any]], Awaitable[Any]],
        event: Message,
        data: dict[str, Any],
    ) -> Any:
        if not hasattr(event, "from_user") or not event.from_user:
            return await handler(event, data)
        uid = event.from_user.id
        now = time.monotonic()
        if uid in self._last and now - self._last[uid] < self.rate:
            return  # молча игнорируем
        self._last[uid] = now
        return await handler(event, data)
