"""Ban check middleware to block banned users."""
from typing import Any, Awaitable, Callable, Dict

from aiogram import BaseMiddleware
from aiogram.types import Message, CallbackQuery, TelegramObject
from loguru import logger

from bot.services.database import db_service


class BanCheckMiddleware(BaseMiddleware):
    """Middleware to check if user is banned and block their access."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any]
    ) -> Any:
        user_id = None
        
        if isinstance(event, Message):
            user_id = event.from_user.id
        elif isinstance(event, CallbackQuery):
            user_id = event.from_user.id
        
        if user_id is None:
            return await handler(event, data)
        
        # Check if user is banned
        is_banned = await db_service.is_user_banned(user_id)
        
        if is_banned:
            logger.info(f"Blocked banned user {user_id}")
            
            if isinstance(event, Message):
                await event.answer(
                    "🚫 *Доступ заблокирован*\n\n"
                    "Ваш аккаунт был заблокирован администратором.",
                    parse_mode="Markdown"
                )
            elif isinstance(event, CallbackQuery):
                await event.answer(
                    "🚫 Доступ заблокирован",
                    show_alert=True
                )
            
            return None
        
        return await handler(event, data)
