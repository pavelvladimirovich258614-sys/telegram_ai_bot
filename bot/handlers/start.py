"""Start command handler."""
from aiogram import Router, F
from aiogram.types import Message
from aiogram.filters import CommandStart, Command
from loguru import logger

from bot.keyboards.main_menu import get_main_menu
from bot.services.database import db_service
from bot.services.model_manager import model_manager
from bot.config import settings

router = Router()


@router.message(CommandStart())
async def cmd_start(message: Message):
    """Handle /start command."""
    user_id = message.from_user.id
    username = message.from_user.username

    # Register user in database
    await db_service.get_or_create_user(user_id, username)

    logger.info(f"User {user_id} ({username}) started the bot")

    welcome_text = (
        f"👋 *Привет, {message.from_user.first_name}!*\n\n"
        "Я — AI-ассистент с доступом к различным бесплатным языковым моделям "
        "через OpenRouter.\n\n"
        "*Что я умею:*\n"
        "• 💬 Отвечать на вопросы\n"
        "• 📝 Помогать с текстами\n"
        "• 💻 Писать и объяснять код\n"
        "• 🧠 Решать логические задачи\n"
        "• 🌍 Переводить тексты\n\n"
        "*Как начать:*\n"
        "1. Выберите AI модель кнопкой «🤖 Выбрать модель»\n"
        "2. Просто напишите мне сообщение!\n\n"
        f"_Выберите модель из списка рекомендуемых!_"
    )

    await message.answer(
        welcome_text,
        reply_markup=get_main_menu(),
        parse_mode="Markdown"
    )


@router.message(Command("model"))
async def cmd_model(message: Message):
    """Quick model selection command."""
    from bot.handlers.model_selection import _get_models_keyboard
    
    await model_manager.fetch_models()
    keyboard = await _get_models_keyboard(page=0)

    await message.answer(
        "🤖 *Выберите AI модель*\n\n"
        "⭐ — рекомендуемые модели\n"
        "Нажмите на модель, чтобы увидеть описание.",
        reply_markup=keyboard,
        parse_mode="Markdown"
    )


@router.message(Command("current"))
async def cmd_current(message: Message):
    """Show current model command."""
    user_id = message.from_user.id

    current_model_id = await db_service.get_user_model(user_id)
    if not current_model_id:
        current_model_id = await model_manager.get_default_model()

    model_info = await model_manager.get_model(current_model_id)

    if model_info:
        priority_badge = "⭐ " if model_info.is_priority else ""
        await message.answer(
            f"🤖 *Текущая модель.*\n\n"
            f"{priority_badge}{model_info.emoji} *{model_info.name}*\n"
            f"👤 Провайдер. {model_info.provider}\n"
            f"📊 Контекст. {model_info.context} токенов\n\n"
            f"_Используйте /model для смены модели_",
            parse_mode="Markdown"
        )
    else:
        await message.answer(
            "⚠️ Модель не найдена. Используйте /model для выбора.",
            parse_mode="Markdown"
        )


@router.message(Command("clear"))
async def cmd_clear(message: Message):
    """Clear history command."""
    from bot.keyboards.main_menu import get_clear_history_keyboard

    await message.answer(
        "🗑 *Очистка истории*\n\n"
        "Вы уверены, что хотите очистить историю диалога?\n"
        "Это действие нельзя отменить.",
        reply_markup=get_clear_history_keyboard(),
        parse_mode="Markdown"
    )


@router.message(Command("stats"))
async def cmd_stats(message: Message):
    """Show user statistics."""
    user_id = message.from_user.id

    stats = await db_service.get_user_stats(user_id)

    stats_text = (
        "📊 *Ваша статистика*\n\n"
        f"💬 Сообщений в истории: {stats['total_messages']}\n"
        f"🔄 Всего запросов к AI: {stats['total_requests']}\n"
    )

    if stats['model_usage']:
        stats_text += "\n*Использование моделей.*\n"
        for model_id, count in list(stats['model_usage'].items())[:5]:
            model_name = model_id.split('/')[-1].split(':')[0].replace('-', ' ').title()[:20]
            stats_text += f"• {model_name}. {count} запросов\n"

    # Admin global stats
    if user_id in settings.ADMIN_IDS:
        global_stats = await db_service.get_global_stats()
        stats_text += (
            "\n\n👑 *Глобальная статистика (админ):*\n"
            f"👥 Всего пользователей: {global_stats['total_users']}\n"
            f"💬 Всего сообщений: {global_stats['total_messages']}\n"
        )

    await message.answer(stats_text, parse_mode="Markdown")
