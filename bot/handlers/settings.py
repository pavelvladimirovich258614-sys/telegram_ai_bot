"""Settings handlers."""
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from loguru import logger

from bot.keyboards.inline import get_settings_keyboard, get_temperature_keyboard
from bot.keyboards.main_menu import get_clear_history_keyboard
from bot.services.database import db_service
from bot.services.model_manager import model_manager
from bot.config import settings

router = Router()


@router.message(F.text == "⚙️ Настройки")
async def show_settings(message: Message):
    """Show settings menu."""
    user_id = message.from_user.id

    current_model_id = await db_service.get_user_model(user_id)
    if not current_model_id:
        current_model_id = await model_manager.get_default_model()

    temperature = await db_service.get_user_temperature(user_id)
    model_info = await model_manager.get_model(current_model_id)

    if model_info:
        model_display = f"{model_info.emoji} {model_info.short_name}"
    else:
        model_display = "🤖 Не выбрана"

    text = (
        "⚙️ *Настройки*\n\n"
        f"🤖 Модель. {model_display}\n"
        f"🌡 Температура. {temperature}\n\n"
        "_Выберите параметр для изменения._"
    )

    await message.answer(
        text,
        reply_markup=get_settings_keyboard(),
        parse_mode="Markdown"
    )


@router.callback_query(F.data == "settings:temperature")
async def show_temperature_settings(callback: CallbackQuery):
    """Show temperature settings."""
    await callback.answer()  # Instant UI response

    user_id = callback.from_user.id
    current_temp = await db_service.get_user_temperature(user_id)

    text = (
        "🌡 *Настройка температуры*\n\n"
        "Температура влияет на креативность ответов:\n\n"
        "• 🧊 *0.1-0.3* — точные, предсказуемые ответы\n"
        "• 🌤 *0.5* — сбалансированные ответы\n"
        "• ☀️ *0.7* — стандартная настройка\n"
        "• 🔥 *0.9-1.0* — творческие, разнообразные ответы\n\n"
        f"_Текущая температура: {current_temp}_"
    )

    await callback.message.edit_text(
        text,
        reply_markup=get_temperature_keyboard(current_temp),
        parse_mode="Markdown"
    )


@router.callback_query(F.data.startswith("set_temp:"))
async def set_temperature(callback: CallbackQuery):
    """Set temperature value."""
    temperature = float(callback.data.split(":")[1])
    await callback.answer(f"Температура: {temperature}")  # Instant feedback with text

    user_id = callback.from_user.id
    await db_service.set_user_temperature(user_id, temperature)

    logger.info(f"User {user_id} set temperature to {temperature}")

    await callback.message.edit_text(
        f"✅ *Температура установлена: {temperature}*\n\n"
        f"Новые ответы будут генерироваться с этим значением.",
        parse_mode="Markdown"
    )


@router.callback_query(F.data == "settings:current_model")
async def show_current_model_settings(callback: CallbackQuery):
    """Show current model in settings."""
    await callback.answer()  # Instant UI response

    user_id = callback.from_user.id

    current_model_id = await db_service.get_user_model(user_id)
    if not current_model_id:
        current_model_id = await model_manager.get_default_model()

    model_info = await model_manager.get_model(current_model_id)

    if model_info:
        priority_badge = "⭐ Рекомендуемая\n\n" if model_info.is_priority else ""
        text = (
            f"🤖 *Текущая модель*\n\n"
            f"{model_info.emoji} *{model_info.name}*\n\n"
            f"{priority_badge}"
            f"👤 Провайдер. {model_info.provider}\n"
            f"📊 Контекст. {model_info.context} токенов\n\n"
            f"_Используйте меню «🤖 Выбрать модель» для смены_"
        )
    else:
        text = "⚠️ Модель не найдена. Используйте меню для выбора."

    from bot.keyboards.inline import get_back_keyboard
    await callback.message.edit_text(
        text,
        reply_markup=get_back_keyboard("settings:back"),
        parse_mode="Markdown"
    )


@router.callback_query(F.data == "settings:stats")
async def show_stats_settings(callback: CallbackQuery):
    """Show user statistics in settings."""
    await callback.answer()  # Instant UI response

    user_id = callback.from_user.id
    stats = await db_service.get_user_stats(user_id)

    text = (
        "📊 *Ваша статистика*\n\n"
        f"💬 Сообщений в истории: {stats['total_messages']}\n"
        f"🔄 Всего запросов к AI: {stats['total_requests']}\n"
    )

    if stats['model_usage']:
        text += "\n*Использование моделей.*\n"
        for model_id, count in list(stats['model_usage'].items())[:5]:
            model_name = model_id.split('/')[-1].split(':')[0].replace('-', ' ').title()[:20]
            text += f"• {model_name}. {count} запросов\n"

    from bot.keyboards.inline import get_back_keyboard
    await callback.message.edit_text(
        text,
        reply_markup=get_back_keyboard("settings:back"),
        parse_mode="Markdown"
    )


@router.callback_query(F.data == "settings:clear_history")
async def show_clear_history_settings(callback: CallbackQuery):
    """Show clear history confirmation in settings."""
    await callback.answer()  # Instant UI response

    await callback.message.edit_text(
        "🗑 *Очистка истории*\n\n"
        "Вы уверены, что хотите очистить историю диалога?\n"
        "Это действие нельзя отменить.",
        reply_markup=get_clear_history_keyboard(),
        parse_mode="Markdown"
    )


@router.callback_query(F.data == "settings:back")
async def back_to_settings(callback: CallbackQuery):
    """Go back to settings menu."""
    await callback.answer()  # Instant UI response

    user_id = callback.from_user.id

    current_model_id = await db_service.get_user_model(user_id)
    if not current_model_id:
        current_model_id = await model_manager.get_default_model()

    temperature = await db_service.get_user_temperature(user_id)
    model_info = await model_manager.get_model(current_model_id)

    if model_info:
        model_display = f"{model_info.emoji} {model_info.short_name}"
    else:
        model_display = "🤖 Не выбрана"

    text = (
        "⚙️ *Настройки*\n\n"
        f"🤖 Модель. {model_display}\n"
        f"🌡 Температура. {temperature}\n\n"
        "_Выберите параметр для изменения._"
    )

    await callback.message.edit_text(
        text,
        reply_markup=get_settings_keyboard(),
        parse_mode="Markdown"
    )
