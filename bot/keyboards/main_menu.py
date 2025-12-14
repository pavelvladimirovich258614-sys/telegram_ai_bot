"""Main menu and model selection keyboards."""
from typing import List, Tuple
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder


def get_main_menu() -> ReplyKeyboardMarkup:
    """Get main menu keyboard."""
    keyboard = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🤖 Выбрать модель")],
            [
                KeyboardButton(text="💬 Текущая модель"),
                KeyboardButton(text="🗑 Очистить историю")
            ],
            [
                KeyboardButton(text="⚙️ Настройки"),
                KeyboardButton(text="❓ Помощь")
            ]
        ],
        resize_keyboard=True,
        input_field_placeholder="Напишите сообщение или выберите действие..."
    )
    return keyboard


def build_models_keyboard(
    models: List[Tuple[str, str, str, bool]],  # (model_id, short_name, emoji, is_priority)
    page: int,
    total_pages: int,
    items_per_page: int = 6
) -> InlineKeyboardMarkup:
    """
    Build model selection keyboard with pagination.
    
    Args:
        models: List of (model_id, short_name, emoji, is_priority) tuples for current page
        page: Current page number (0-indexed)
        total_pages: Total number of pages
        items_per_page: Items per page
    """
    builder = InlineKeyboardBuilder()

    # Model buttons
    for model_id, short_name, emoji, is_priority in models:
        # Add star for priority models
        prefix = "⭐ " if is_priority else ""
        
        # Ensure callback_data doesn't exceed 64 bytes
        callback_data = f"model_info:{model_id}"
        if len(callback_data.encode('utf-8')) > 64:
            # Use shortened version
            import hashlib
            short_id = hashlib.md5(model_id.encode()).hexdigest()[:16]
            callback_data = f"model_info:{short_id}"
        
        builder.button(
            text=f"{prefix}{emoji} {short_name}",
            callback_data=callback_data
        )

    builder.adjust(2)  # 2 buttons per row

    # Navigation buttons
    nav_buttons = []
    if page > 0:
        nav_buttons.append(InlineKeyboardButton(
            text="◀️ Назад",
            callback_data=f"models_page:{page - 1}"
        ))

    nav_buttons.append(InlineKeyboardButton(
        text=f"📄 {page + 1}/{total_pages}",
        callback_data="noop"
    ))

    if page < total_pages - 1:
        nav_buttons.append(InlineKeyboardButton(
            text="Вперёд ▶️",
            callback_data=f"models_page:{page + 1}"
        ))

    builder.row(*nav_buttons)

    # Close button
    builder.row(InlineKeyboardButton(text="❌ Закрыть", callback_data="close_menu"))

    return builder.as_markup()


def get_model_confirm_keyboard(model_id: str) -> InlineKeyboardMarkup:
    """Get model confirmation keyboard."""
    import hashlib
    
    builder = InlineKeyboardBuilder()

    # Ensure callback_data doesn't exceed 64 bytes
    callback_data = f"select_model:{model_id}"
    if len(callback_data.encode('utf-8')) > 64:
        short_id = hashlib.md5(model_id.encode()).hexdigest()[:16]
        callback_data = f"select_model:{short_id}"

    builder.button(text="✅ Выбрать эту модель", callback_data=callback_data)
    builder.button(text="◀️ Назад к списку", callback_data="models_page:0")
    builder.button(text="❌ Отмена", callback_data="close_menu")

    builder.adjust(1)
    return builder.as_markup()


def get_clear_history_keyboard() -> InlineKeyboardMarkup:
    """Get history clear confirmation keyboard."""
    builder = InlineKeyboardBuilder()

    builder.button(text="✅ Да, очистить", callback_data="confirm_clear_history")
    builder.button(text="❌ Отмена", callback_data="close_menu")

    builder.adjust(2)
    return builder.as_markup()


def get_categories_keyboard() -> InlineKeyboardMarkup:
    """Get model categories keyboard."""
    builder = InlineKeyboardBuilder()

    for category_id, category_name in MODEL_CATEGORIES.items():
        builder.button(
            text=category_name,
            callback_data=f"category:{category_id}"
        )

    builder.adjust(2)
    builder.row(InlineKeyboardButton(text="❌ Закрыть", callback_data="close_menu"))

    return builder.as_markup()
