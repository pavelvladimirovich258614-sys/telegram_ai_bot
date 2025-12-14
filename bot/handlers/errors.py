"""
Global Error Handler for Telegram Bot.

Catches ALL unhandled exceptions and ensures the bot never crashes.
Provides user-friendly error messages while logging detailed info for admins.
"""
import traceback
from typing import Any, Callable, Awaitable

from aiogram import Router, Bot
from aiogram.types import Update, ErrorEvent
from aiogram.exceptions import (
    TelegramForbiddenError,
    TelegramRetryAfter,
    TelegramNetworkError,
    TelegramBadRequest,
    TelegramAPIError,
)
from loguru import logger

from bot.config import settings

router = Router()


# User-friendly error message (don't scare the user with technical details)
USER_ERROR_MESSAGE = "😔 Произошла техническая ошибка. Администратор уже уведомлён."


async def notify_admin(bot: Bot, error: Exception, user_id: int = None) -> None:
    """
    Send error notification to admin (optional, if ADMIN_ID is set).
    Only for critical errors, not for expected ones like user blocks.
    """
    try:
        admin_id = getattr(settings, 'ADMIN_ID', None)
        if admin_id:
            error_type = type(error).__name__
            short_msg = str(error)[:200]
            
            await bot.send_message(
                admin_id,
                f"🚨 *Критическая ошибка*\n\n"
                f"Тип: `{error_type}`\n"
                f"User ID: `{user_id or 'N/A'}`\n"
                f"Сообщение: {short_msg}",
                parse_mode="Markdown"
            )
    except Exception:
        # Don't let admin notification failure cause more problems
        pass


@router.error()
async def global_error_handler(event: ErrorEvent) -> bool:
    """
    Global error handler that catches ALL unhandled exceptions.
    
    Returns True to indicate the error was handled (prevents re-raising).
    """
    exception = event.exception
    update: Update = event.update
    
    # Extract useful info for logging
    user_id = None
    chat_id = None
    
    if update:
        if update.message:
            user_id = update.message.from_user.id if update.message.from_user else None
            chat_id = update.message.chat.id
        elif update.callback_query:
            user_id = update.callback_query.from_user.id if update.callback_query.from_user else None
            chat_id = update.callback_query.message.chat.id if update.callback_query.message else None
    
    # === HANDLE SPECIFIC TELEGRAM ERRORS ===
    
    # 1. User blocked the bot - just log and ignore
    if isinstance(exception, TelegramForbiddenError):
        logger.warning(
            f"User {user_id} blocked the bot or chat is unavailable. "
            f"Error: {exception}"
        )
        return True  # Handled, don't re-raise
    
    # 2. Flood control - log wait time
    if isinstance(exception, TelegramRetryAfter):
        retry_after = exception.retry_after
        logger.warning(
            f"Telegram flood control triggered. "
            f"Retry after {retry_after} seconds. User: {user_id}"
        )
        return True  # Handled
    
    # 3. Network errors - log warning, don't crash
    if isinstance(exception, TelegramNetworkError):
        logger.warning(
            f"Telegram network error (will retry automatically): {exception}"
        )
        return True  # Handled
    
    # 4. Bad request (usually invalid message format) - log and notify user
    if isinstance(exception, TelegramBadRequest):
        logger.error(
            f"Telegram bad request from user {user_id}: {exception}"
        )
        # Try to send error message to user
        if chat_id and update and hasattr(event, 'bot'):
            try:
                await event.bot.send_message(
                    chat_id,
                    "❌ Не удалось обработать запрос. Попробуйте ещё раз.",
                    parse_mode=None
                )
            except Exception:
                pass
        return True  # Handled
    
    # 5. Other Telegram API errors
    if isinstance(exception, TelegramAPIError):
        logger.error(
            f"Telegram API error: {type(exception).__name__}: {exception}"
        )
        return True  # Handled
    
    # === HANDLE UNKNOWN/CRITICAL ERRORS ===
    
    # Log full traceback for debugging
    logger.error(
        f"CRITICAL UNHANDLED ERROR\n"
        f"User ID: {user_id}\n"
        f"Chat ID: {chat_id}\n"
        f"Error type: {type(exception).__name__}\n"
        f"Error message: {exception}\n"
        f"Traceback:\n{traceback.format_exc()}"
    )
    
    # Try to notify user (don't fail if this fails)
    if chat_id and hasattr(event, 'bot'):
        try:
            await event.bot.send_message(
                chat_id,
                USER_ERROR_MESSAGE,
                parse_mode=None
            )
        except Exception as notify_error:
            logger.warning(f"Failed to notify user about error: {notify_error}")
    
    # Optionally notify admin about critical error
    if hasattr(event, 'bot'):
        await notify_admin(event.bot, exception, user_id)
    
    # Return True - error is handled, bot continues running
    return True


def setup_error_handlers(dp) -> None:
    """
    Setup global error handlers on the dispatcher.
    Call this in main.py during bot initialization.
    """
    dp.include_router(router)
    logger.info("Global error handlers registered")
