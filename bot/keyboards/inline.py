"""Inline keyboards for settings and other menus."""
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder


def get_settings_keyboard() -> InlineKeyboardMarkup:
    """Get settings menu keyboard."""
    builder = InlineKeyboardBuilder()

    builder.button(text="🌡 Температура", callback_data="settings:temperature")
    builder.button(text="🤖 Текущая модель", callback_data="settings:current_model")
    builder.button(text="📊 Статистика", callback_data="settings:stats")
    builder.button(text="🗑 Очистить историю", callback_data="settings:clear_history")
    builder.button(text="❌ Закрыть", callback_data="close_menu")

    builder.adjust(2, 2, 1)
    return builder.as_markup()


def get_temperature_keyboard(current_temp: float = 0.7) -> InlineKeyboardMarkup:
    """Get temperature selection keyboard."""
    builder = InlineKeyboardBuilder()

    temperatures = [
        ("🧊 0.1", 0.1),
        ("❄️ 0.3", 0.3),
        ("🌤 0.5", 0.5),
        ("☀️ 0.7", 0.7),
        ("🔥 0.9", 0.9),
        ("🌋 1.0", 1.0),
    ]

    for label, temp in temperatures:
        # Mark current temperature
        display_label = f"✓ {label}" if abs(temp - current_temp) < 0.05 else label
        builder.button(
            text=display_label,
            callback_data=f"set_temp:{temp}"
        )

    builder.adjust(3, 3)
    builder.row(InlineKeyboardButton(text="◀️ Назад", callback_data="settings:back"))

    return builder.as_markup()


def get_back_keyboard(callback_data: str = "settings:back") -> InlineKeyboardMarkup:
    """Get simple back button keyboard."""
    builder = InlineKeyboardBuilder()
    builder.button(text="◀️ Назад", callback_data=callback_data)
    return builder.as_markup()


def get_confirm_keyboard(
    confirm_callback: str,
    cancel_callback: str = "close_menu"
) -> InlineKeyboardMarkup:
    """Get confirmation keyboard."""
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Подтвердить", callback_data=confirm_callback)
    builder.button(text="❌ Отмена", callback_data=cancel_callback)
    builder.adjust(2)
    return builder.as_markup()
