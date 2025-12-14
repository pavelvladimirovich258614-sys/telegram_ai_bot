"""Throttling middleware for rate limiting."""
from typing import Any, Awaitable, Callable, Dict
from datetime import datetime, timedelta
from collections import defaultdict

from aiogram import BaseMiddleware
from aiogram.types import Message, TelegramObject
from loguru import logger

from bot.config import settings


class ThrottlingMiddleware(BaseMiddleware):
    """Middleware to prevent spam and rate limit users."""

    def __init__(
        self,
        rate_limit: int = None,
        period: int = None
    ):
        self.rate_limit = rate_limit or settings.RATE_LIMIT_MESSAGES
        self.period = period or settings.RATE_LIMIT_PERIOD
        self.user_messages: Dict[int, list] = defaultdict(list)

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any]
    ) -> Any:
        if not isinstance(event, Message):
            return await handler(event, data)

        user_id = event.from_user.id
        current_time = datetime.now()
        cutoff_time = current_time - timedelta(seconds=self.period)

        # Clean old messages
        self.user_messages[user_id] = [
            msg_time for msg_time in self.user_messages[user_id]
            if msg_time > cutoff_time
        ]

        # Check rate limit
        if len(self.user_messages[user_id]) >= self.rate_limit:
            logger.warning(f"User {user_id} exceeded rate limit")

            # Calculate wait time
            oldest_msg = min(self.user_messages[user_id])
            wait_seconds = (oldest_msg + timedelta(seconds=self.period) - current_time).seconds

            await event.answer(
                f"⚠️ *Слишком много сообщений!*\n\n"
                f"Пожалуйста, подождите {wait_seconds} секунд перед отправкой следующего сообщения.\n"
                f"_Лимит: {self.rate_limit} сообщений за {self.period} секунд_",
                parse_mode="Markdown"
            )
            return None

        # Record this message
        self.user_messages[user_id].append(current_time)

        return await handler(event, data)


class AdminOnlyMiddleware(BaseMiddleware):
    """Middleware to restrict access to admins only."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any]
    ) -> Any:
        if not isinstance(event, Message):
            return await handler(event, data)

        user_id = event.from_user.id

        if user_id not in settings.ADMIN_IDS:
            await event.answer(
                "🚫 *Доступ запрещён*\n\n"
                "Эта команда доступна только администраторам.",
                parse_mode="Markdown"
            )
            return None

        return await handler(event, data)


class LoggingMiddleware(BaseMiddleware):
    """Middleware to log all incoming messages."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any]
    ) -> Any:
        if isinstance(event, Message) and event.text:
            user = event.from_user
            logger.debug(
                f"Message from {user.id} ({user.username}): "
                f"{event.text[:50]}{'...' if len(event.text) > 50 else ''}"
            )

        return await handler(event, data)
