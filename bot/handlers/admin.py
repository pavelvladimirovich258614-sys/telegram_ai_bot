"""Admin panel handlers with broadcast wizard and user management."""
import asyncio
import io
from typing import Optional
from dataclasses import dataclass, field

from aiogram import Router, F, Bot
from aiogram.types import (
    Message, CallbackQuery,
    InlineKeyboardMarkup, InlineKeyboardButton,
    ContentType
)
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter, TelegramBadRequest
from loguru import logger

from bot.services.database import db_service
from bot.config import settings

# ============== CONFIGURATION ==============

# Get admin ID from environment (settings.ADMIN_IDS[0]) with fallback
ADMIN_ID = settings.ADMIN_IDS[0] if settings.ADMIN_IDS else 0
MAX_VIDEO_SIZE_MB = 20
MAX_VIDEO_SIZE_BYTES = MAX_VIDEO_SIZE_MB * 1024 * 1024

router = Router()


# ============== FSM STATES ==============

class BroadcastStates(StatesGroup):
    """States for broadcast wizard."""
    waiting_media = State()      # Step 1: Media
    waiting_text = State()       # Step 2: Text
    waiting_button = State()     # Step 3: Button (optional)
    preview = State()            # Step 4: Preview


class BanStates(StatesGroup):
    """States for ban wizard."""
    waiting_user_id = State()


# ============== BROADCAST DATA ==============

@dataclass
class BroadcastData:
    """Data container for broadcast message."""
    photo_file_id: Optional[str] = None
    video_file_id: Optional[str] = None
    text: Optional[str] = None
    button_text: Optional[str] = None
    button_url: Optional[str] = None


# ============== HELPER FUNCTIONS ==============

def is_admin(user_id: int) -> bool:
    """Check if user is the admin."""
    return user_id == ADMIN_ID


def get_admin_keyboard() -> InlineKeyboardMarkup:
    """Main admin panel keyboard."""
    builder = InlineKeyboardBuilder()
    builder.button(text="📢 Рассылка", callback_data="admin:broadcast")
    builder.button(text="👥 Пользователи", callback_data="admin:users")
    builder.button(text="📊 Статистика", callback_data="admin:stats")
    builder.button(text="🔨 Забанить", callback_data="admin:ban")
    builder.button(text="✅ Разбанить", callback_data="admin:unban")
    builder.adjust(2, 2, 1)
    return builder.as_markup()


def get_media_keyboard() -> InlineKeyboardMarkup:
    """Keyboard for media step."""
    builder = InlineKeyboardBuilder()
    builder.button(text="⏭ Пропустить", callback_data="broadcast:skip_media")
    builder.button(text="❌ Отмена", callback_data="broadcast:cancel")
    builder.adjust(1)
    return builder.as_markup()


def get_text_keyboard(has_media: bool = False) -> InlineKeyboardMarkup:
    """Keyboard for text step."""
    builder = InlineKeyboardBuilder()
    if has_media:
        builder.button(text="⬅️ Назад", callback_data="broadcast:back_to_media")
    builder.button(text="❌ Отмена", callback_data="broadcast:cancel")
    builder.adjust(2 if has_media else 1)
    return builder.as_markup()


def get_button_keyboard() -> InlineKeyboardMarkup:
    """Keyboard for button step."""
    builder = InlineKeyboardBuilder()
    builder.button(text="⏭ Пропустить", callback_data="broadcast:skip_button")
    builder.button(text="⬅️ Назад", callback_data="broadcast:back_to_text")
    builder.button(text="❌ Отмена", callback_data="broadcast:cancel")
    builder.adjust(2, 1)
    return builder.as_markup()


def get_preview_keyboard() -> InlineKeyboardMarkup:
    """Keyboard for preview step."""
    builder = InlineKeyboardBuilder()
    builder.button(text="🚀 Начать рассылку", callback_data="broadcast:start")
    builder.button(text="✏️ Редактировать", callback_data="broadcast:edit")
    builder.button(text="❌ Отмена", callback_data="broadcast:cancel")
    builder.adjust(1)
    return builder.as_markup()


def get_edit_keyboard() -> InlineKeyboardMarkup:
    """Keyboard for editing broadcast."""
    builder = InlineKeyboardBuilder()
    builder.button(text="🖼 Изменить медиа", callback_data="broadcast:edit_media")
    builder.button(text="📝 Изменить текст", callback_data="broadcast:edit_text")
    builder.button(text="🔘 Изменить кнопку", callback_data="broadcast:edit_button")
    builder.button(text="⬅️ К предпросмотру", callback_data="broadcast:back_to_preview")
    builder.adjust(2, 1, 1)
    return builder.as_markup()


def get_back_keyboard(callback_data: str) -> InlineKeyboardMarkup:
    """Simple back keyboard."""
    builder = InlineKeyboardBuilder()
    builder.button(text="⬅️ Назад", callback_data=callback_data)
    return builder.as_markup()


async def send_broadcast_preview(
    message: Message,
    data: BroadcastData,
    edit: bool = False
) -> None:
    """Send broadcast preview to admin."""
    # Build inline button if exists
    reply_markup = None
    if data.button_text and data.button_url:
        builder = InlineKeyboardBuilder()
        builder.button(text=data.button_text, url=data.button_url)
        reply_markup = builder.as_markup()

    try:
        if data.photo_file_id:
            if edit:
                await message.delete()
            await message.answer_photo(
                photo=data.photo_file_id,
                caption=data.text,
                reply_markup=reply_markup,
                parse_mode="HTML"
            )
        elif data.video_file_id:
            if edit:
                await message.delete()
            await message.answer_video(
                video=data.video_file_id,
                caption=data.text,
                reply_markup=reply_markup,
                parse_mode="HTML"
            )
        else:
            if edit:
                await message.edit_text(
                    data.text,
                    reply_markup=reply_markup,
                    parse_mode="HTML"
                )
            else:
                await message.answer(
                    data.text,
                    reply_markup=reply_markup,
                    parse_mode="HTML"
                )
    except TelegramBadRequest:
        # Fallback without HTML parsing
        if data.photo_file_id:
            await message.answer_photo(
                photo=data.photo_file_id,
                caption=data.text,
                reply_markup=reply_markup
            )
        elif data.video_file_id:
            await message.answer_video(
                video=data.video_file_id,
                caption=data.text,
                reply_markup=reply_markup
            )
        else:
            await message.answer(
                data.text,
                reply_markup=reply_markup
            )

    # Send control buttons
    await message.answer(
        "👆 *Предпросмотр рассылки*\n\n"
        "Так увидят сообщение пользователи.",
        reply_markup=get_preview_keyboard(),
        parse_mode="Markdown"
    )


# ============== ADMIN PANEL ==============

@router.message(Command("admin"))
async def admin_command(message: Message, state: FSMContext):
    """Show admin panel."""
    if not is_admin(message.from_user.id):
        await message.answer(
            "🚫 *Доступ запрещён*\n\n"
            "Эта команда доступна только администраторам.\n"
            "Вы не являетесь администратором бота.",
            parse_mode="Markdown"
        )
        return

    await state.clear()  # Reset any active state

    stats = await db_service.get_users_count()

    await message.answer(
        "🔐 *Админ-панель*\n\n"
        f"👥 Всего пользователей: {stats['total']}\n"
        f"✅ Активных: {stats['active']}\n"
        f"🚫 Заблокированных: {stats['banned']}\n"
        f"💤 Неактивных: {stats['inactive']}\n\n"
        "Выберите действие:",
        reply_markup=get_admin_keyboard(),
        parse_mode="Markdown"
    )


@router.callback_query(F.data == "admin:back")
async def back_to_admin(callback: CallbackQuery, state: FSMContext):
    """Return to admin panel."""
    if not is_admin(callback.from_user.id):
        await callback.answer("🚫 Доступ запрещён", show_alert=True)
        return

    await callback.answer()
    await state.clear()

    stats = await db_service.get_users_count()

    await callback.message.edit_text(
        "🔐 *Админ-панель*\n\n"
        f"👥 Всего пользователей: {stats['total']}\n"
        f"✅ Активных: {stats['active']}\n"
        f"🚫 Заблокированных: {stats['banned']}\n"
        f"💤 Неактивных: {stats['inactive']}\n\n"
        "Выберите действие:",
        reply_markup=get_admin_keyboard(),
        parse_mode="Markdown"
    )


# ============== BROADCAST WIZARD ==============

@router.callback_query(F.data == "admin:broadcast")
async def start_broadcast(callback: CallbackQuery, state: FSMContext):
    """Start broadcast wizard - Step 1: Media."""
    if not is_admin(callback.from_user.id):
        await callback.answer("🚫 Доступ запрещён", show_alert=True)
        return

    await callback.answer()
    await state.set_state(BroadcastStates.waiting_media)
    await state.update_data(broadcast=BroadcastData())

    await callback.message.edit_text(
        "📢 *Создание рассылки*\n\n"
        "*Шаг 1/3: Медиа*\n\n"
        "Пришлите фото или видео (до 20 МБ).\n"
        "Или нажмите «Пропустить» для текстовой рассылки.",
        reply_markup=get_media_keyboard(),
        parse_mode="Markdown"
    )


@router.message(BroadcastStates.waiting_media, F.photo)
async def receive_photo(message: Message, state: FSMContext):
    """Receive photo for broadcast."""
    if not is_admin(message.from_user.id):
        return

    data = await state.get_data()
    broadcast = data.get("broadcast", BroadcastData())

    # Get highest quality photo
    photo = message.photo[-1]
    broadcast.photo_file_id = photo.file_id
    broadcast.video_file_id = None  # Clear video if was set

    await state.update_data(broadcast=broadcast)
    await state.set_state(BroadcastStates.waiting_text)

    await message.answer(
        "✅ Фото получено!\n\n"
        "*Шаг 2/3: Текст*\n\n"
        "Введите текст поста.\n"
        "Поддерживается HTML-разметка: <b>жирный</b>, <i>курсив</i>, <code>код</code>",
        reply_markup=get_text_keyboard(has_media=True),
        parse_mode="Markdown"
    )


@router.message(BroadcastStates.waiting_media, F.video)
async def receive_video(message: Message, state: FSMContext):
    """Receive video for broadcast."""
    if not is_admin(message.from_user.id):
        return

    video = message.video

    # Check file size
    if video.file_size and video.file_size > MAX_VIDEO_SIZE_BYTES:
        await message.answer(
            f"⚠️ *Слишком большой файл!*\n\n"
            f"Размер: {video.file_size / 1024 / 1024:.1f} МБ\n"
            f"Максимум: {MAX_VIDEO_SIZE_MB} МБ\n\n"
            "Пришлите видео меньшего размера или нажмите «Пропустить».",
            reply_markup=get_media_keyboard(),
            parse_mode="Markdown"
        )
        return

    data = await state.get_data()
    broadcast = data.get("broadcast", BroadcastData())

    broadcast.video_file_id = video.file_id
    broadcast.photo_file_id = None  # Clear photo if was set

    await state.update_data(broadcast=broadcast)
    await state.set_state(BroadcastStates.waiting_text)

    await message.answer(
        "✅ Видео получено!\n\n"
        "*Шаг 2/3: Текст*\n\n"
        "Введите текст поста.\n"
        "Поддерживается HTML-разметка: <b>жирный</b>, <i>курсив</i>, <code>код</code>",
        reply_markup=get_text_keyboard(has_media=True),
        parse_mode="Markdown"
    )


@router.callback_query(F.data == "broadcast:skip_media")
async def skip_media(callback: CallbackQuery, state: FSMContext):
    """Skip media step."""
    if not is_admin(callback.from_user.id):
        await callback.answer("🚫 Доступ запрещён", show_alert=True)
        return

    await callback.answer()
    await state.set_state(BroadcastStates.waiting_text)

    await callback.message.edit_text(
        "*Шаг 2/3: Текст*\n\n"
        "Введите текст поста.\n"
        "Поддерживается HTML-разметка: <b>жирный</b>, <i>курсив</i>, <code>код</code>",
        reply_markup=get_text_keyboard(has_media=False),
        parse_mode="Markdown"
    )


@router.callback_query(F.data == "broadcast:back_to_media")
async def back_to_media(callback: CallbackQuery, state: FSMContext):
    """Go back to media step."""
    if not is_admin(callback.from_user.id):
        await callback.answer("🚫 Доступ запрещён", show_alert=True)
        return

    await callback.answer()
    await state.set_state(BroadcastStates.waiting_media)

    # Clear media
    data = await state.get_data()
    broadcast = data.get("broadcast", BroadcastData())
    broadcast.photo_file_id = None
    broadcast.video_file_id = None
    await state.update_data(broadcast=broadcast)

    await callback.message.edit_text(
        "📢 *Создание рассылки*\n\n"
        "*Шаг 1/3: Медиа*\n\n"
        "Пришлите фото или видео (до 20 МБ).\n"
        "Или нажмите «Пропустить» для текстовой рассылки.",
        reply_markup=get_media_keyboard(),
        parse_mode="Markdown"
    )


@router.message(BroadcastStates.waiting_text, F.text)
async def receive_text(message: Message, state: FSMContext):
    """Receive text for broadcast."""
    if not is_admin(message.from_user.id):
        return

    data = await state.get_data()
    broadcast = data.get("broadcast", BroadcastData())
    broadcast.text = message.text

    await state.update_data(broadcast=broadcast)
    await state.set_state(BroadcastStates.waiting_button)

    await message.answer(
        "✅ Текст сохранён!\n\n"
        "*Шаг 3/3: Кнопка (опционально)*\n\n"
        "Отправьте текст кнопки и ссылку в формате:\n"
        "`Название - https://ссылка`\n\n"
        "Или нажмите «Пропустить».",
        reply_markup=get_button_keyboard(),
        parse_mode="Markdown"
    )


@router.callback_query(F.data == "broadcast:back_to_text")
async def back_to_text(callback: CallbackQuery, state: FSMContext):
    """Go back to text step."""
    if not is_admin(callback.from_user.id):
        await callback.answer("🚫 Доступ запрещён", show_alert=True)
        return

    await callback.answer()

    data = await state.get_data()
    broadcast = data.get("broadcast", BroadcastData())
    has_media = bool(broadcast.photo_file_id or broadcast.video_file_id)

    await state.set_state(BroadcastStates.waiting_text)

    await callback.message.edit_text(
        "*Шаг 2/3: Текст*\n\n"
        "Введите текст поста.\n"
        "Поддерживается HTML-разметка: <b>жирный</b>, <i>курсив</i>, <code>код</code>\n\n"
        f"_Текущий текст:_\n{broadcast.text or 'Не задан'}",
        reply_markup=get_text_keyboard(has_media=has_media),
        parse_mode="Markdown"
    )


@router.message(BroadcastStates.waiting_button, F.text)
async def receive_button(message: Message, state: FSMContext):
    """Receive button for broadcast."""
    if not is_admin(message.from_user.id):
        return

    text = message.text.strip()

    # Parse "Name - URL" format
    if " - " not in text:
        await message.answer(
            "⚠️ Неверный формат!\n\n"
            "Используйте: `Название - https://ссылка`\n\n"
            "Например:\n"
            "`Перейти на сайт - https://example.com`",
            reply_markup=get_button_keyboard(),
            parse_mode="Markdown"
        )
        return

    parts = text.split(" - ", 1)
    button_text = parts[0].strip()
    button_url = parts[1].strip()

    # Validate URL
    if not button_url.startswith(("http://", "https://")):
        await message.answer(
            "⚠️ Неверная ссылка!\n\n"
            "Ссылка должна начинаться с http:// или https://",
            reply_markup=get_button_keyboard(),
            parse_mode="Markdown"
        )
        return

    data = await state.get_data()
    broadcast = data.get("broadcast", BroadcastData())
    broadcast.button_text = button_text
    broadcast.button_url = button_url

    await state.update_data(broadcast=broadcast)
    await state.set_state(BroadcastStates.preview)

    await message.answer("✅ Кнопка добавлена! Формирую предпросмотр...")
    await send_broadcast_preview(message, broadcast)


@router.callback_query(F.data == "broadcast:skip_button")
async def skip_button(callback: CallbackQuery, state: FSMContext):
    """Skip button step and show preview."""
    if not is_admin(callback.from_user.id):
        await callback.answer("🚫 Доступ запрещён", show_alert=True)
        return

    await callback.answer()

    data = await state.get_data()
    broadcast = data.get("broadcast", BroadcastData())

    await state.set_state(BroadcastStates.preview)

    await callback.message.edit_text("⏳ Формирую предпросмотр...")
    await send_broadcast_preview(callback.message, broadcast)


@router.callback_query(F.data == "broadcast:back_to_preview")
async def back_to_preview(callback: CallbackQuery, state: FSMContext):
    """Go back to preview from edit menu."""
    if not is_admin(callback.from_user.id):
        await callback.answer("🚫 Доступ запрещён", show_alert=True)
        return

    await callback.answer()

    data = await state.get_data()
    broadcast = data.get("broadcast", BroadcastData())

    await state.set_state(BroadcastStates.preview)
    await send_broadcast_preview(callback.message, broadcast, edit=True)


@router.callback_query(F.data == "broadcast:edit")
async def edit_broadcast(callback: CallbackQuery, state: FSMContext):
    """Show edit menu."""
    if not is_admin(callback.from_user.id):
        await callback.answer("🚫 Доступ запрещён", show_alert=True)
        return

    await callback.answer()

    await callback.message.edit_text(
        "✏️ *Редактирование рассылки*\n\n"
        "Выберите, что хотите изменить:",
        reply_markup=get_edit_keyboard(),
        parse_mode="Markdown"
    )


@router.callback_query(F.data == "broadcast:edit_media")
async def edit_media(callback: CallbackQuery, state: FSMContext):
    """Edit media."""
    if not is_admin(callback.from_user.id):
        await callback.answer("🚫 Доступ запрещён", show_alert=True)
        return

    await callback.answer()
    await state.set_state(BroadcastStates.waiting_media)

    await callback.message.edit_text(
        "🖼 *Изменение медиа*\n\n"
        "Пришлите новое фото или видео (до 20 МБ).\n"
        "Или нажмите «Пропустить» для текстовой рассылки.",
        reply_markup=get_media_keyboard(),
        parse_mode="Markdown"
    )


@router.callback_query(F.data == "broadcast:edit_text")
async def edit_text(callback: CallbackQuery, state: FSMContext):
    """Edit text."""
    if not is_admin(callback.from_user.id):
        await callback.answer("🚫 Доступ запрещён", show_alert=True)
        return

    await callback.answer()

    data = await state.get_data()
    broadcast = data.get("broadcast", BroadcastData())

    await state.set_state(BroadcastStates.waiting_text)

    await callback.message.edit_text(
        "📝 *Изменение текста*\n\n"
        "Введите новый текст поста.\n"
        "Поддерживается HTML-разметка.\n\n"
        f"_Текущий текст:_\n{broadcast.text[:500]}{'...' if len(broadcast.text or '') > 500 else ''}",
        reply_markup=get_back_keyboard("broadcast:back_to_preview"),
        parse_mode="Markdown"
    )


@router.callback_query(F.data == "broadcast:edit_button")
async def edit_button(callback: CallbackQuery, state: FSMContext):
    """Edit button."""
    if not is_admin(callback.from_user.id):
        await callback.answer("🚫 Доступ запрещён", show_alert=True)
        return

    await callback.answer()
    await state.set_state(BroadcastStates.waiting_button)

    await callback.message.edit_text(
        "🔘 *Изменение кнопки*\n\n"
        "Отправьте текст кнопки и ссылку в формате:\n"
        "`Название - https://ссылка`\n\n"
        "Или нажмите «Пропустить» чтобы убрать кнопку.",
        reply_markup=get_button_keyboard(),
        parse_mode="Markdown"
    )


@router.callback_query(F.data == "broadcast:cancel")
async def cancel_broadcast(callback: CallbackQuery, state: FSMContext):
    """Cancel broadcast."""
    if not is_admin(callback.from_user.id):
        await callback.answer("🚫 Доступ запрещён", show_alert=True)
        return

    await callback.answer("Рассылка отменена")
    await state.clear()

    await callback.message.edit_text(
        "❌ *Рассылка отменена*\n\n"
        "Возвращаюсь в админ-панель...",
        reply_markup=get_back_keyboard("admin:back"),
        parse_mode="Markdown"
    )


# ============== BROADCAST EXECUTION ==============

@router.callback_query(F.data == "broadcast:start")
async def start_broadcast_execution(callback: CallbackQuery, state: FSMContext, bot: Bot):
    """Start sending broadcast to all users."""
    if not is_admin(callback.from_user.id):
        await callback.answer("🚫 Доступ запрещён", show_alert=True)
        return

    await callback.answer("🚀 Запускаю рассылку...")

    data = await state.get_data()
    broadcast = data.get("broadcast", BroadcastData())

    if not broadcast.text:
        await callback.message.edit_text(
            "⚠️ Ошибка: текст рассылки пуст!",
            reply_markup=get_back_keyboard("admin:back")
        )
        return

    # Get active users
    user_ids = await db_service.get_active_user_ids()

    if not user_ids:
        await callback.message.edit_text(
            "⚠️ Нет активных пользователей для рассылки!",
            reply_markup=get_back_keyboard("admin:back")
        )
        return

    # Clear state
    await state.clear()

    # Send status message
    status_msg = await callback.message.answer(
        f"📢 *Рассылка запущена*\n\n"
        f"👥 Получателей: {len(user_ids)}\n"
        f"⏳ Прогресс: 0/{len(user_ids)}",
        parse_mode="Markdown"
    )

    # Build inline button if exists
    reply_markup = None
    if broadcast.button_text and broadcast.button_url:
        builder = InlineKeyboardBuilder()
        builder.button(text=broadcast.button_text, url=broadcast.button_url)
        reply_markup = builder.as_markup()

    # Execute broadcast (non-blocking)
    asyncio.create_task(
        execute_broadcast(
            bot=bot,
            user_ids=user_ids,
            broadcast=broadcast,
            reply_markup=reply_markup,
            status_msg=status_msg,
            admin_id=callback.from_user.id
        )
    )


async def execute_broadcast(
    bot: Bot,
    user_ids: list,
    broadcast: BroadcastData,
    reply_markup: Optional[InlineKeyboardMarkup],
    status_msg: Message,
    admin_id: int
) -> None:
    """Execute broadcast to all users (runs as background task)."""
    delivered = 0
    blocked = 0
    errors = 0
    total = len(user_ids)

    for i, user_id in enumerate(user_ids):
        try:
            # Send message based on content type
            if broadcast.photo_file_id:
                await bot.send_photo(
                    chat_id=user_id,
                    photo=broadcast.photo_file_id,
                    caption=broadcast.text,
                    reply_markup=reply_markup,
                    parse_mode="HTML"
                )
            elif broadcast.video_file_id:
                await bot.send_video(
                    chat_id=user_id,
                    video=broadcast.video_file_id,
                    caption=broadcast.text,
                    reply_markup=reply_markup,
                    parse_mode="HTML"
                )
            else:
                await bot.send_message(
                    chat_id=user_id,
                    text=broadcast.text,
                    reply_markup=reply_markup,
                    parse_mode="HTML"
                )

            delivered += 1

        except TelegramForbiddenError:
            # User blocked the bot
            blocked += 1
            await db_service.set_user_active(user_id, False)
            logger.info(f"User {user_id} blocked the bot, marked as inactive")

        except TelegramRetryAfter as e:
            # Rate limit - wait and retry
            logger.warning(f"Rate limited, waiting {e.retry_after}s")
            await asyncio.sleep(e.retry_after)

            # Retry this user
            try:
                if broadcast.photo_file_id:
                    await bot.send_photo(
                        chat_id=user_id,
                        photo=broadcast.photo_file_id,
                        caption=broadcast.text,
                        reply_markup=reply_markup,
                        parse_mode="HTML"
                    )
                elif broadcast.video_file_id:
                    await bot.send_video(
                        chat_id=user_id,
                        video=broadcast.video_file_id,
                        caption=broadcast.text,
                        reply_markup=reply_markup,
                        parse_mode="HTML"
                    )
                else:
                    await bot.send_message(
                        chat_id=user_id,
                        text=broadcast.text,
                        reply_markup=reply_markup,
                        parse_mode="HTML"
                    )
                delivered += 1
            except Exception:
                errors += 1

        except TelegramBadRequest as e:
            # HTML parsing error - try without formatting
            try:
                if broadcast.photo_file_id:
                    await bot.send_photo(
                        chat_id=user_id,
                        photo=broadcast.photo_file_id,
                        caption=broadcast.text,
                        reply_markup=reply_markup
                    )
                elif broadcast.video_file_id:
                    await bot.send_video(
                        chat_id=user_id,
                        video=broadcast.video_file_id,
                        caption=broadcast.text,
                        reply_markup=reply_markup
                    )
                else:
                    await bot.send_message(
                        chat_id=user_id,
                        text=broadcast.text,
                        reply_markup=reply_markup
                    )
                delivered += 1
            except TelegramForbiddenError:
                blocked += 1
                await db_service.set_user_active(user_id, False)
            except Exception:
                errors += 1
                logger.debug(f"Failed to send to {user_id}: {e}")

        except Exception as e:
            errors += 1
            logger.debug(f"Failed to send to {user_id}: {e}")

        # Update status every 10 users
        if (i + 1) % 10 == 0:
            try:
                await status_msg.edit_text(
                    f"📢 *Рассылка в процессе*\n\n"
                    f"👥 Получателей: {total}\n"
                    f"⏳ Прогресс: {i + 1}/{total}\n"
                    f"✅ Доставлено: {delivered}\n"
                    f"🚫 Заблокировали: {blocked}\n"
                    f"❌ Ошибок: {errors}",
                    parse_mode="Markdown"
                )
            except Exception:
                pass

        # Small delay to avoid rate limits
        await asyncio.sleep(0.05)

    # Final report
    try:
        await status_msg.edit_text(
            f"✅ *Рассылка завершена!*\n\n"
            f"👥 Всего: {total}\n"
            f"✅ Доставлено: {delivered}\n"
            f"🚫 Заблокировали бота: {blocked}\n"
            f"❌ Ошибок: {errors}",
            reply_markup=get_back_keyboard("admin:back"),
            parse_mode="Markdown"
        )
    except Exception:
        # Status message might be deleted, send new one
        await bot.send_message(
            chat_id=admin_id,
            text=f"✅ *Рассылка завершена!*\n\n"
                 f"👥 Всего: {total}\n"
                 f"✅ Доставлено: {delivered}\n"
                 f"🚫 Заблокировали бота: {blocked}\n"
                 f"❌ Ошибок: {errors}",
            reply_markup=get_back_keyboard("admin:back"),
            parse_mode="Markdown"
        )

    logger.info(
        f"Broadcast completed: {delivered}/{total} delivered, "
        f"{blocked} blocked, {errors} errors"
    )


# ============== USER MANAGEMENT ==============

@router.callback_query(F.data == "admin:users")
async def show_users(callback: CallbackQuery):
    """Show users list."""
    if not is_admin(callback.from_user.id):
        await callback.answer("🚫 Доступ запрещён", show_alert=True)
        return

    await callback.answer()

    users = await db_service.get_all_users()

    if not users:
        await callback.message.edit_text(
            "👥 Пользователей пока нет.",
            reply_markup=get_back_keyboard("admin:back")
        )
        return

    if len(users) <= 50:
        # Show as message
        lines = []
        for u in users:
            username = f"@{u['username']}" if u['username'] else "—"
            full_name = u['full_name'] or "—"
            status = "🚫" if u['is_banned'] else ("✅" if u['is_active'] else "💤")
            lines.append(f"{status} {username} | {full_name} | <code>{u['user_id']}</code>")

        text = "👥 <b>Список пользователей</b>\n\n" + "\n".join(lines)

        # Truncate if too long
        if len(text) > 4000:
            text = text[:3950] + "\n\n... (список обрезан)"

        await callback.message.edit_text(
            text,
            reply_markup=get_back_keyboard("admin:back"),
            parse_mode="HTML"
        )
    else:
        # Send as file
        lines = ["username | full_name | user_id | status"]
        for u in users:
            username = u['username'] or "—"
            full_name = u['full_name'] or "—"
            status = "banned" if u['is_banned'] else ("active" if u['is_active'] else "inactive")
            lines.append(f"{username} | {full_name} | {u['user_id']} | {status}")

        content = "\n".join(lines)
        file = io.BytesIO(content.encode("utf-8"))
        file.name = "users.txt"

        await callback.message.delete()
        await callback.message.answer_document(
            document=file,
            caption=f"👥 Список пользователей ({len(users)} чел.)",
            reply_markup=get_back_keyboard("admin:back")
        )


@router.callback_query(F.data == "admin:stats")
async def show_stats(callback: CallbackQuery):
    """Show global statistics."""
    if not is_admin(callback.from_user.id):
        await callback.answer("🚫 Доступ запрещён", show_alert=True)
        return

    await callback.answer()

    stats = await db_service.get_global_stats()
    user_counts = await db_service.get_users_count()

    text = (
        "📊 *Статистика бота*\n\n"
        f"👥 Всего пользователей: {user_counts['total']}\n"
        f"✅ Активных: {user_counts['active']}\n"
        f"💤 Неактивных: {user_counts['inactive']}\n"
        f"🚫 Заблокированных: {user_counts['banned']}\n\n"
        f"💬 Всего сообщений: {stats['total_messages']}\n"
    )

    if stats['popular_models']:
        text += "\n*Популярные модели:*\n"
        for model, count in list(stats['popular_models'].items())[:5]:
            model_short = model.split("/")[-1].replace(":free", "")
            text += f"• {model_short}: {count}\n"

    await callback.message.edit_text(
        text,
        reply_markup=get_back_keyboard("admin:back"),
        parse_mode="Markdown"
    )


# ============== BAN/UNBAN ==============

@router.callback_query(F.data == "admin:ban")
async def start_ban(callback: CallbackQuery, state: FSMContext):
    """Start ban wizard."""
    if not is_admin(callback.from_user.id):
        await callback.answer("🚫 Доступ запрещён", show_alert=True)
        return

    await callback.answer()
    await state.set_state(BanStates.waiting_user_id)
    await state.update_data(action="ban")

    await callback.message.edit_text(
        "🔨 *Бан пользователя*\n\n"
        "Введите ID пользователя для бана.\n"
        "ID можно скопировать из списка пользователей.",
        reply_markup=get_back_keyboard("admin:back"),
        parse_mode="Markdown"
    )


@router.callback_query(F.data == "admin:unban")
async def start_unban(callback: CallbackQuery, state: FSMContext):
    """Start unban wizard."""
    if not is_admin(callback.from_user.id):
        await callback.answer("🚫 Доступ запрещён", show_alert=True)
        return

    await callback.answer()
    await state.set_state(BanStates.waiting_user_id)
    await state.update_data(action="unban")

    await callback.message.edit_text(
        "✅ *Разбан пользователя*\n\n"
        "Введите ID пользователя для разбана.",
        reply_markup=get_back_keyboard("admin:back"),
        parse_mode="Markdown"
    )


@router.message(BanStates.waiting_user_id, F.text)
async def process_ban_user_id(message: Message, state: FSMContext):
    """Process user ID for ban/unban."""
    if not is_admin(message.from_user.id):
        return

    try:
        user_id = int(message.text.strip())
    except ValueError:
        await message.answer(
            "⚠️ Неверный формат ID!\n\n"
            "ID должен быть числом.",
            reply_markup=get_back_keyboard("admin:back")
        )
        return

    data = await state.get_data()
    action = data.get("action", "ban")

    if action == "ban":
        if user_id == ADMIN_ID:
            await message.answer(
                "⚠️ Нельзя забанить самого себя!",
                reply_markup=get_back_keyboard("admin:back")
            )
            await state.clear()
            return

        success = await db_service.set_user_banned(user_id, True)

        if success:
            await message.answer(
                f"✅ Пользователь <code>{user_id}</code> заблокирован!",
                reply_markup=get_back_keyboard("admin:back"),
                parse_mode="HTML"
            )
            logger.info(f"Admin banned user {user_id}")
        else:
            await message.answer(
                f"⚠️ Пользователь <code>{user_id}</code> не найден в базе.",
                reply_markup=get_back_keyboard("admin:back"),
                parse_mode="HTML"
            )
    else:
        success = await db_service.set_user_banned(user_id, False)

        if success:
            await message.answer(
                f"✅ Пользователь <code>{user_id}</code> разблокирован!",
                reply_markup=get_back_keyboard("admin:back"),
                parse_mode="HTML"
            )
            logger.info(f"Admin unbanned user {user_id}")
        else:
            await message.answer(
                f"⚠️ Пользователь <code>{user_id}</code> не найден в базе.",
                reply_markup=get_back_keyboard("admin:back"),
                parse_mode="HTML"
            )

    await state.clear()
