"""Model-specific keyboards."""
from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.models.ai_models import AI_MODELS, MODEL_CATEGORIES, get_models_by_category


def get_filtered_models_keyboard(
    category: str = "all",
    page: int = 0,
    items_per_page: int = 4
) -> InlineKeyboardMarkup:
    """Get model selection keyboard filtered by category."""
    builder = InlineKeyboardBuilder()

    filtered_models = get_models_by_category(category)
    models_list = list(filtered_models.items())

    if not models_list:
        builder.button(text="Нет моделей в этой категории", callback_data="noop")
        builder.button(text="◀️ Назад", callback_data="show_categories")
        builder.adjust(1)
        return builder.as_markup()

    total_pages = (len(models_list) + items_per_page - 1) // items_per_page

    start_idx = page * items_per_page
    end_idx = start_idx + items_per_page
    page_models = models_list[start_idx:end_idx]

    # Model buttons
    for model_id, model_info in page_models:
        builder.button(
            text=f"{model_info['emoji']} {model_info['short_name']}",
            callback_data=f"model_info:{model_id}"
        )

    builder.adjust(2)

    # Navigation
    nav_row = []
    if page > 0:
        nav_row.append(builder.button(
            text="◀️",
            callback_data=f"cat_page:{category}:{page - 1}"
        ))

    if total_pages > 1:
        nav_row.append(builder.button(
            text=f"{page + 1}/{total_pages}",
            callback_data="noop"
        ))

    if page < total_pages - 1:
        nav_row.append(builder.button(
            text="▶️",
            callback_data=f"cat_page:{category}:{page + 1}"
        ))

    if nav_row:
        builder.adjust(2, len(nav_row))

    # Back to categories
    builder.button(text="📋 Категории", callback_data="show_categories")
    builder.button(text="❌ Закрыть", callback_data="close_menu")
    builder.adjust(2, len(nav_row) if nav_row else 2, 2)

    return builder.as_markup()
