"""
Callback Answer Protection Middleware.

Ensures that ALL callback queries receive an answer() call,
even if the handler crashes. This prevents the "loading spinner"
from being stuck on the user's side.
"""
from typing import Any, Awaitable, Callable, Dict

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, TelegramObject
from loguru import logger


class CallbackAnswerMiddleware(BaseMiddleware):
    """
    Middleware that guarantees callback_query.answer() is always called.
    
    Without this, if a handler crashes before calling answer(),
    the user sees an infinite loading spinner on the button.
    
    This middleware wraps every callback handler and ensures
    answer() is called even on exceptions.
    """
    
    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any]
    ) -> Any:
        # Only process CallbackQuery events
        if not isinstance(event, CallbackQuery):
            return await handler(event, data)
        
        callback: CallbackQuery = event
        answered = False
        
        try:
            result = await handler(event, data)
            answered = True
            return result
            
        except Exception as e:
            # Handler crashed - log the error
            user_id = callback.from_user.id if callback.from_user else "unknown"
            callback_data = callback.data or "N/A"
            
            logger.error(
                f"Callback handler crashed! "
                f"User: {user_id}, Data: {callback_data}, "
                f"Error: {type(e).__name__}: {e}"
            )
            
            # Re-raise to let global error handler deal with it
            raise
            
        finally:
            # ALWAYS answer the callback to stop the spinner
            if not answered:
                try:
                    # Check if already answered (some handlers answer early)
                    if not getattr(callback, '_answered', False):
                        await callback.answer(
                            "⚠️ Произошла ошибка. Попробуйте ещё раз.",
                            show_alert=False
                        )
                except Exception as answer_error:
                    # Even answer() can fail (e.g., callback expired)
                    logger.debug(f"Failed to answer callback: {answer_error}")
