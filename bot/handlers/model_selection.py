"""Model selection handlers with dynamic model loading."""
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from loguru import logger

from bot.keyboards.main_menu import build_models_keyboard, get_model_confirm_keyboard
from bot.services.model_manager import model_manager, get_category_display
from bot.services.database import db_service
from bot.config import settings

router = Router()

# Items per page for pagination
MODELS_PER_PAGE = 6


async def _get_models_keyboard(page: int):
    """Build models keyboard with dynamic model list."""
    models_page, total_pages = await model_manager.get_models_page(page, MODELS_PER_PAGE)
    
    # Convert to tuples for keyboard builder
    models_data = [
        (m.id, m.short_name, m.emoji, m.is_priority)
        for m in models_page
    ]
    
    return build_models_keyboard(models_data, page, total_pages, MODELS_PER_PAGE)


@router.message(F.text == "🤖 Выбрать модель")
async def show_models_menu(message: Message):
    """Show model selection menu."""
    # Fetch models if needed (will use cache if available)
    await model_manager.fetch_models()
    
    keyboard = await _get_models_keyboard(page=0)
    
    await message.answer(
        "🤖 *Выберите AI модель*\n\n"
        "⭐ — рекомендуемые модели\n"
        "Нажмите на модель, чтобы увидеть описание.",
        reply_markup=keyboard,
        parse_mode="Markdown"
    )


@router.message(F.text == "💬 Текущая модель")
async def show_current_model(message: Message):
    """Show current model info."""
    user_id = message.from_user.id

    current_model_id = await db_service.get_user_model(user_id)
    if not current_model_id:
        current_model_id = await model_manager.get_default_model()

    model_info = await model_manager.get_model(current_model_id)

    if model_info:
        priority_badge = "⭐ " if model_info.is_priority else ""
        category_display = get_category_display(model_info.category)
        text = (
            f"🤖 *Ваша текущая модель*\n\n"
            f"{priority_badge}{model_info.emoji} *{model_info.name}*\n\n"
            f"👤 Провайдер: {model_info.provider}\n"
            f"📊 Контекст: {model_info.context} токенов\n"
            f"🏷 Категория: {category_display}\n\n"
            f"_Нажмите «🤖 Выбрать модель» для смены_"
        )
    else:
        # Model no longer available - reset to default
        default_model = await model_manager.get_default_model()
        await db_service.set_user_model(user_id, default_model)
        default_info = await model_manager.get_model(default_model)
        
        text = (
            "⚠️ *Ваша модель устарела*\n\n"
            f"Модель `{current_model_id}` больше недоступна.\n"
            f"Автоматически выбрана. {default_info.emoji if default_info else '🤖'} *{default_info.name if default_info else 'Default'}*\n\n"
            "_Нажмите «🤖 Выбрать модель» чтобы выбрать другую_"
        )

    await message.answer(text, parse_mode="Markdown")


@router.callback_query(F.data.startswith("models_page:"))
async def handle_models_pagination(callback: CallbackQuery):
    """Handle model list pagination."""
    await callback.answer()  # Instant UI response

    page = int(callback.data.split(":")[1])
    keyboard = await _get_models_keyboard(page)

    await callback.message.edit_text(
        "🤖 *Выберите AI модель*\n\n"
        "⭐ — рекомендуемые модели\n"
        "Нажмите на модель, чтобы увидеть описание.",
        reply_markup=keyboard,
        parse_mode="Markdown"
    )


@router.callback_query(F.data.startswith("model_info:"))
async def show_model_info(callback: CallbackQuery):
    """Show model information before selection."""
    callback_id = callback.data.split(":", 1)[1]
    
    # Resolve callback ID to full model ID
    model_id = await model_manager.resolve_callback_id(callback_id)
    
    if not model_id:
        await callback.answer("Модель не найдена", show_alert=True)
        return
    
    model_info = await model_manager.get_model(model_id)

    if not model_info:
        await callback.answer("Модель не найдена", show_alert=True)
        return

    await callback.answer()  # Instant UI response

    priority_badge = "⭐ Рекомендуемая\n\n" if model_info.is_priority else ""
    
    category_display = get_category_display(model_info.category)
    
    info_text = (
        f"{model_info.emoji} *{model_info.name}*\n\n"
        f"{priority_badge}"
        f"👤 Провайдер: {model_info.provider}\n"
        f"📊 Контекст: {model_info.context} токенов\n"
        f"🏷 Категория: {category_display}\n\n"
        f"_Бесплатная модель_"
    )

    await callback.message.edit_text(
        info_text,
        reply_markup=get_model_confirm_keyboard(model_id),
        parse_mode="Markdown"
    )


@router.callback_query(F.data.startswith("select_model:"))
async def select_model(callback: CallbackQuery):
    """Select and save model."""
    callback_id = callback.data.split(":", 1)[1]
    
    # Resolve callback ID to full model ID
    model_id = await model_manager.resolve_callback_id(callback_id)
    
    if not model_id:
        # Try direct match (for short IDs)
        model_id = callback_id
    
    model_info = await model_manager.get_model(model_id)

    if not model_info:
        await callback.answer("Модель не найдена или устарела", show_alert=True)
        return

    await callback.answer(f"✅ {model_info.short_name}")  # Instant feedback

    # Save selection to database
    await db_service.set_user_model(callback.from_user.id, model_id)

    logger.info(f"User {callback.from_user.id} selected model: {model_id}")

    priority_badge = "⭐ " if model_info.is_priority else ""
    
    await callback.message.edit_text(
        f"✅ *Модель выбрана!*\n\n"
        f"{priority_badge}{model_info.emoji} *{model_info.name}*\n\n"
        f"Теперь просто отправьте мне сообщение, и я отвечу с помощью этой модели.",
        parse_mode="Markdown"
    )


@router.callback_query(F.data == "close_menu")
async def close_menu(callback: CallbackQuery):
    """Close menu."""
    await callback.message.delete()
    await callback.answer()


@router.callback_query(F.data == "noop")
async def noop_handler(callback: CallbackQuery):
    """Empty handler for inactive buttons."""
    await callback.answer()
