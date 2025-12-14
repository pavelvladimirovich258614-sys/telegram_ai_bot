"""Chat message handler with streaming and regeneration support."""
import asyncio
import time
from typing import Optional

from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.enums import ChatAction
from aiogram.exceptions import TelegramBadRequest
from aiogram.utils.keyboard import InlineKeyboardBuilder
from loguru import logger

from bot.services.openrouter import openrouter_service, ChatResponse, sanitize_text
from bot.services.database import db_service
from bot.config import settings


def _get_model_info_from_id(model_id: str) -> dict:
    """Extract basic model info from model_id string."""
    name = model_id.split("/")[-1].split(":")[0].replace("-", " ").title()
    provider = model_id.split("/")[0] if "/" in model_id else "Unknown"
    return {
        "name": name,
        "short_name": name[:20] if len(name) > 20 else name,
        "provider": provider.title(),
        "emoji": "🤖"
    }

router = Router()

# Store last user messages for regeneration (user_id -> message_text)
_last_user_messages: dict[int, str] = {}


def get_response_keyboard(user_id: int, can_regenerate: bool = True) -> InlineKeyboardMarkup:
    """
    Get enhanced keyboard after AI response.

    Layout:
    Row 1: [🔄 Перегенерировать ответ] (full width)
    Row 2: [🤖 Сменить модель] [🏠 В меню]
    """
    builder = InlineKeyboardBuilder()

    if can_regenerate:
        # Row 1: Regenerate button (full width)
        builder.button(
            text="🔄 Перегенерировать ответ",
            callback_data=f"regenerate:{user_id}"
        )

    # Row 2: Navigation buttons
    builder.button(
        text="🤖 Сменить модель",
        callback_data="nav:change_model"
    )
    builder.button(
        text="🏠 В меню",
        callback_data="nav:main_menu"
    )

    # Adjust layout: 1 button in first row, 2 in second
    if can_regenerate:
        builder.adjust(1, 2)
    else:
        builder.adjust(2)

    return builder.as_markup()


def format_response_with_badge(
    response: str,
    model_info: dict,
    used_fallback: bool = False,
    original_model_info: Optional[dict] = None
) -> str:
    """Format response with model badge and fallback warning."""
    emoji = model_info.get("emoji", "🤖")
    short_name = model_info.get("short_name", "AI")

    badge = f"\n\n_{emoji} {short_name}_"

    # Fallback is now INVISIBLE to the user - log only to console
    # Users should not see infrastructure problems
    
    return response + badge


async def send_typing_periodically(chat_id: int, bot, stop_event: asyncio.Event):
    """Send typing indicator periodically until stopped."""
    while not stop_event.is_set():
        try:
            await bot.send_chat_action(chat_id, ChatAction.TYPING)
            await asyncio.sleep(4)  # Typing indicator lasts ~5 seconds
        except Exception:
            break


async def safe_edit_message(
    msg,
    text: str,
    parse_mode: Optional[str] = None,
    reply_markup=None
) -> bool:
    """
    Safely edit message with automatic Markdown fallback.
    Returns True if successful, False otherwise.
    """
    try:
        await msg.edit_text(text, parse_mode=parse_mode, reply_markup=reply_markup)
        return True
    except TelegramBadRequest as e:
        error_text = str(e).lower()

        # Ignore "not modified" - content is the same
        if "message is not modified" in error_text:
            return True

        # Markdown parsing failed - retry without formatting
        if "can't parse entities" in error_text or "can't find end of" in error_text:
            if parse_mode is not None:
                try:
                    await msg.edit_text(text, parse_mode=None, reply_markup=reply_markup)
                    return True
                except Exception:
                    pass
            return False

        # Other errors - log once and continue
        logger.debug(f"Edit message failed: {e}")
        return False
    except Exception:
        return False


async def safe_send_message(
    message: Message,
    text: str,
    parse_mode: Optional[str] = "Markdown",
    reply_markup=None
):
    """
    Safely send message with automatic Markdown fallback.
    """
    try:
        return await message.answer(text, parse_mode=parse_mode, reply_markup=reply_markup)
    except TelegramBadRequest as e:
        if "can't parse entities" in str(e).lower():
            return await message.answer(text, parse_mode=None, reply_markup=reply_markup)
        raise


async def process_streaming_response(
    message: Message,
    user_id: int,
    user_model: str,
    messages: list,
    temperature: float,
    original_model_info: dict
) -> Optional[str]:
    """
    Process streaming response with real-time updates.

    Features:
    - Bulletproof error handling (no log spam)
    - Automatic Markdown fallback
    - Network interruption recovery

    Returns the full response text or None on failure.
    """
    sent_message = None
    full_response = ""
    last_update_time = 0
    buffer = ""
    model_used = user_model
    used_fallback = False
    stream_interrupted = False

    try:
        # Send initial "thinking" message
        sent_message = await message.answer(
            "💭 Генерирую ответ...",
            parse_mode=None  # Plain text to avoid any issues
        )

        try:
            async for chunk, is_first, current_model, is_fallback in openrouter_service.chat_completion_stream(
                model=user_model,
                messages=messages,
                temperature=temperature
            ):
                buffer += chunk
                full_response += chunk
                model_used = current_model
                used_fallback = is_fallback

                # Update message periodically
                current_time = time.time()
                should_update = (
                    current_time - last_update_time >= settings.STREAM_UPDATE_INTERVAL
                    and len(buffer) >= settings.MIN_STREAM_CHUNK_SIZE
                )

                if should_update:
                    # Prepare display text with cursor
                    display_text = full_response + " ▌"

                    # Truncate if too long (show end of response)
                    if len(display_text) > settings.MAX_MESSAGE_LENGTH - 100:
                        display_text = "..." + display_text[-(settings.MAX_MESSAGE_LENGTH - 100):]

                    # ALWAYS use plain text during streaming (no Markdown issues)
                    await safe_edit_message(sent_message, display_text, parse_mode=None)
                    last_update_time = current_time
                    buffer = ""

        except (asyncio.CancelledError, GeneratorExit):
            raise
        except Exception as stream_error:
            # Network interruption (TransferEncodingError, etc.)
            error_name = type(stream_error).__name__
            logger.warning(f"Stream interrupted ({error_name}): {stream_error}")
            stream_interrupted = True
            # Continue with whatever we got

        # === FINAL MESSAGE ===
        if sent_message and full_response:
            # Sanitize the COMPLETE response (not chunks!)
            full_response = sanitize_text(full_response)
            
            model_info = _get_model_info_from_id(model_used) if model_used else original_model_info

            # Build final text with badge
            final_text = format_response_with_badge(
                full_response,
                model_info,
                used_fallback,
                original_model_info if used_fallback else None
            )

            # Add interruption warning if stream was cut
            if stream_interrupted:
                final_text += "\n\n⚠️ _Ответ мог быть прерван из-за разрыва соединения._"

            # Handle long responses
            if len(final_text) > settings.MAX_MESSAGE_LENGTH:
                # Delete streaming message and send chunks
                try:
                    await sent_message.delete()
                except Exception:
                    pass

                chunks = split_response(final_text, settings.MAX_MESSAGE_LENGTH)
                for i, chunk in enumerate(chunks):
                    is_last = i == len(chunks) - 1
                    keyboard = get_response_keyboard(user_id) if is_last else None
                    await safe_send_message(message, chunk, parse_mode="Markdown", reply_markup=keyboard)
            else:
                # Try Markdown first, auto-fallback to plain text
                success = await safe_edit_message(
                    sent_message,
                    final_text,
                    parse_mode="Markdown",
                    reply_markup=get_response_keyboard(user_id)
                )

                # If Markdown failed completely, try plain text
                if not success:
                    await safe_edit_message(
                        sent_message,
                        final_text,
                        parse_mode=None,
                        reply_markup=get_response_keyboard(user_id)
                    )

            return full_response

        # No response received
        if sent_message:
            await safe_edit_message(
                sent_message,
                "❌ Не удалось получить ответ от AI. Попробуйте ещё раз.",
                parse_mode=None
            )
        return None

    except Exception as e:
        # Critical error - log it
        logger.error(f"Streaming critical error: {type(e).__name__}: {e}")

        # If we have partial response, return it
        if full_response and sent_message:
            try:
                # Sanitize partial response too
                full_response = sanitize_text(full_response)
                model_info = _get_model_info_from_id(model_used) if model_used else original_model_info
                final_text = format_response_with_badge(full_response, model_info, used_fallback, None)
                final_text += "\n\n⚠️ _Генерация была прервана._"
                await safe_edit_message(
                    sent_message,
                    final_text,
                    parse_mode=None,
                    reply_markup=get_response_keyboard(user_id)
                )
                return full_response
            except Exception:
                pass

        # Show error to user
        if sent_message:
            await safe_edit_message(
                sent_message,
                f"❌ Ошибка: {str(e)[:200]}",
                parse_mode=None
            )

        raise


async def process_non_streaming_response(
    message: Message,
    user_id: int,
    user_model: str,
    messages: list,
    temperature: float,
    original_model_info: dict
) -> Optional[ChatResponse]:
    """
    Process non-streaming response with typing indicator.

    Returns ChatResponse or None on failure.
    """
    stop_typing = asyncio.Event()
    typing_task = asyncio.create_task(
        send_typing_periodically(message.chat.id, message.bot, stop_typing)
    )

    try:
        response = await openrouter_service.chat_completion(
            model=user_model,
            messages=messages,
            temperature=temperature
        )

        stop_typing.set()
        await typing_task

        # Sanitize the response content
        sanitized_content = sanitize_text(response.content)
        
        model_info = _get_model_info_from_id(response.model_used) if response.model_used else original_model_info
        final_text = format_response_with_badge(
            sanitized_content,
            model_info,
            response.used_fallback,
            original_model_info if response.used_fallback else None
        )

        # Split long responses
        if len(final_text) > settings.MAX_MESSAGE_LENGTH:
            chunks = split_response(final_text, settings.MAX_MESSAGE_LENGTH)
            for i, chunk in enumerate(chunks):
                if i == len(chunks) - 1:
                    try:
                        await message.answer(
                            chunk,
                            parse_mode="Markdown",
                            reply_markup=get_response_keyboard(user_id)
                        )
                    except TelegramBadRequest:
                        await message.answer(
                            chunk,
                            reply_markup=get_response_keyboard(user_id)
                        )
                else:
                    try:
                        await message.answer(chunk, parse_mode="Markdown")
                    except TelegramBadRequest:
                        await message.answer(chunk)
        else:
            try:
                await message.answer(
                    final_text,
                    parse_mode="Markdown",
                    reply_markup=get_response_keyboard(user_id)
                )
            except TelegramBadRequest:
                await message.answer(
                    final_text,
                    reply_markup=get_response_keyboard(user_id)
                )

        return response

    finally:
        stop_typing.set()
        if not typing_task.done():
            typing_task.cancel()


def split_response(text: str, max_length: int) -> list[str]:
    """Split long response into chunks."""
    if len(text) <= max_length:
        return [text]

    chunks = []
    current = ""

    paragraphs = text.split("\n\n")
    for para in paragraphs:
        if len(current) + len(para) + 2 <= max_length:
            current += ("\n\n" if current else "") + para
        else:
            if current:
                chunks.append(current)
            if len(para) > max_length:
                # Split by sentences
                for i in range(0, len(para), max_length):
                    chunks.append(para[i:i + max_length])
                current = ""
            else:
                current = para

    if current:
        chunks.append(current)

    return chunks


@router.message(F.text & ~F.text.startswith("/"))
async def handle_chat_message(message: Message):
    """Handle chat messages with streaming support."""
    # Skip button commands
    button_commands = [
        "🤖 Выбрать модель",
        "💬 Текущая модель",
        "🗑 Очистить историю",
        "⚙️ Настройки",
        "❓ Помощь"
    ]

    if message.text in button_commands:
        return

    user_id = message.from_user.id

    # Store message for regeneration
    _last_user_messages[user_id] = message.text

    # Get user settings
    user_model = await db_service.get_user_model(user_id)
    if not user_model:
        user_model = settings.DEFAULT_MODEL

    model_info = _get_model_info_from_id(user_model)
    temperature = await db_service.get_user_temperature(user_id)

    # Get chat history
    history = await db_service.get_chat_history(
        user_id,
        limit=settings.MAX_HISTORY_MESSAGES
    )

    # Build messages for API (system prompt is added by openrouter_service)
    messages = []
    for msg in history:
        messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": message.text})

    try:
        # Try streaming first (better UX)
        try:
            response_text = await process_streaming_response(
                message, user_id, user_model, messages, temperature, model_info
            )
            if response_text:
                # Save to history
                await db_service.add_message(user_id, "user", message.text, user_model)
                await db_service.add_message(user_id, "assistant", response_text, user_model)
                await db_service.add_usage_stat(user_id, user_model)
                logger.info(f"User {user_id} got streaming response from {user_model}")
                return
        except Exception as e:
            logger.warning(f"Streaming failed, falling back to non-streaming: {e}")

        # Fallback to non-streaming
        response = await process_non_streaming_response(
            message, user_id, user_model, messages, temperature, model_info
        )

        if response:
            # Save to history
            await db_service.add_message(user_id, "user", message.text, user_model)
            await db_service.add_message(user_id, "assistant", response.content, response.model_used)
            await db_service.add_usage_stat(user_id, response.model_used)
            logger.info(f"User {user_id} got response from {response.model_used}")

    except Exception as e:
        error_msg = str(e)
        logger.error(f"Chat error for user {user_id}: {error_msg}")

        # User-friendly error messages based on error type
        if "429" in error_msg or "rate" in error_msg.lower():
            await message.answer(
                "⏳ *Сервис временно перегружен*\n\n"
                "Все AI-модели сейчас заняты. Подождите 30 секунд и попробуйте снова.\n\n"
                "💡 _Совет: попробуйте сменить модель через /model_",
                parse_mode="Markdown"
            )
        elif "timeout" in error_msg.lower() or "недоступны" in error_msg.lower():
            await message.answer(
                "⏳ *Модели временно недоступны*\n\n"
                "Попробуйте через минуту или выберите другую модель.",
                parse_mode="Markdown"
            )
        else:
            await message.answer(
                f"❌ *Ошибка при получении ответа*\n\n"
                f"Попробуйте ещё раз или выберите другую модель.\n\n"
                f"_Ошибка: {error_msg[:150]}_",
                parse_mode="Markdown"
            )


@router.callback_query(F.data.startswith("regenerate:"))
async def handle_regenerate(callback: CallbackQuery):
    """Handle regenerate button click."""
    user_id = callback.from_user.id
    callback_user_id = int(callback.data.split(":")[1])

    # Security check - only the original user can regenerate
    if user_id != callback_user_id:
        await callback.answer("Эта кнопка не для вас", show_alert=True)
        return

    # Get last message
    last_message = _last_user_messages.get(user_id)
    if not last_message:
        await callback.answer("Нет сообщения для перегенерации", show_alert=True)
        return

    await callback.answer("🔄 Перегенерирую...")

    # Get user settings
    user_model = await db_service.get_user_model(user_id)
    if not user_model:
        user_model = settings.DEFAULT_MODEL

    model_info = _get_model_info_from_id(user_model)
    temperature = await db_service.get_user_temperature(user_id)

    # Get chat history (excluding the last assistant message)
    history = await db_service.get_chat_history(
        user_id,
        limit=settings.MAX_HISTORY_MESSAGES
    )

    # Remove last assistant message if present
    if history and history[-1].get("role") == "assistant":
        history = history[:-1]

    # Build messages
    messages = []
    for msg in history:
        messages.append({"role": msg["role"], "content": msg["content"]})

    # Re-add the last user message if it's not already there
    if not messages or messages[-1].get("content") != last_message:
        messages.append({"role": "user", "content": last_message})

    try:
        # Delete the old response message
        try:
            await callback.message.delete()
        except Exception:
            pass

        # Create a fake message object for processing
        class FakeMessage:
            def __init__(self, original):
                self.chat = original.chat
                self.from_user = callback.from_user
                self.bot = callback.bot
                self.text = last_message

            async def answer(self, *args, **kwargs):
                return await self.bot.send_message(self.chat.id, *args, **kwargs)

        fake_msg = FakeMessage(callback.message)

        # Try streaming
        try:
            response_text = await process_streaming_response(
                fake_msg, user_id, user_model, messages, temperature, model_info
            )
            if response_text:
                # Update history (remove old assistant, add new)
                await db_service.add_message(user_id, "assistant", response_text, user_model)
                await db_service.add_usage_stat(user_id, user_model)
                logger.info(f"User {user_id} regenerated response")
                return
        except Exception as e:
            logger.warning(f"Streaming failed on regenerate: {e}")

        # Fallback to non-streaming
        response = await process_non_streaming_response(
            fake_msg, user_id, user_model, messages, temperature, model_info
        )

        if response:
            await db_service.add_message(user_id, "assistant", response.content, response.model_used)
            await db_service.add_usage_stat(user_id, response.model_used)
            logger.info(f"User {user_id} regenerated response")

    except Exception as e:
        logger.error(f"Regenerate error: {e}")
        await callback.message.answer(
            f"❌ *Ошибка при перегенерации*\n\n_{str(e)[:200]}_",
            parse_mode="Markdown"
        )


@router.message(F.text == "🗑 Очистить историю")
async def show_clear_history_confirm(message: Message):
    """Show clear history confirmation."""
    from bot.keyboards.main_menu import get_clear_history_keyboard

    await message.answer(
        "🗑 *Очистка истории*\n\n"
        "Вы уверены, что хотите очистить историю диалога?\n"
        "Это действие нельзя отменить.",
        reply_markup=get_clear_history_keyboard(),
        parse_mode="Markdown"
    )


@router.callback_query(F.data == "confirm_clear_history")
async def confirm_clear_history(callback: CallbackQuery):
    """Confirm and clear chat history."""
    await callback.answer("История очищена")  # Instant feedback

    user_id = callback.from_user.id
    deleted_count = await db_service.clear_history(user_id)

    # Also clear regeneration cache
    _last_user_messages.pop(user_id, None)

    await callback.message.edit_text(
        f"✅ *История очищена!*\n\n"
        f"Удалено сообщений: {deleted_count}\n"
        f"Теперь контекст диалога сброшен.",
        parse_mode="Markdown"
    )
    logger.info(f"User {user_id} cleared history ({deleted_count} messages)")


# ============== NAVIGATION HANDLERS ==============

@router.callback_query(F.data == "nav:change_model")
async def nav_change_model(callback: CallbackQuery):
    """Navigate to model selection from response keyboard."""
    await callback.answer()  # Instant UI response

    from bot.handlers.model_selection import _get_models_keyboard
    from bot.services.model_manager import model_manager
    
    await model_manager.fetch_models()
    keyboard = await _get_models_keyboard(page=0)

    await callback.message.answer(
        "🤖 *Выберите AI модель*\n\n"
        "⭐ — рекомендуемые модели\n"
        "Нажмите на модель, чтобы увидеть описание.",
        reply_markup=keyboard,
        parse_mode="Markdown"
    )


@router.callback_query(F.data == "nav:main_menu")
async def nav_main_menu(callback: CallbackQuery):
    """Navigate back to main menu from response keyboard."""
    await callback.answer()  # Instant UI response

    from bot.keyboards.main_menu import get_main_menu

    await callback.message.answer(
        "🏠 *Главное меню*\n\n"
        "Выберите действие или просто напишите мне сообщение:",
        reply_markup=get_main_menu(),
        parse_mode="Markdown"
    )
