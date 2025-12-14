"""Main entry point for the bot."""
import asyncio
import sys
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from aiogram import Bot, Dispatcher
from aiogram.enums import ParseMode
from aiogram.client.default import DefaultBotProperties
from loguru import logger

from bot.config import settings
from bot.services.database import db_service
from bot.handlers import start, help, model_selection, chat, settings as settings_handler, admin
from bot.handlers.errors import router as errors_router
from bot.middlewares.throttling import ThrottlingMiddleware
from bot.middlewares.ban_check import BanCheckMiddleware
from bot.middlewares.callback_answer import CallbackAnswerMiddleware


def setup_logging():
    """Configure logging with loguru."""
    logger.remove()  # Remove default handler

    # Console output
    logger.add(
        sys.stdout,
        colorize=True,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
               "<level>{level: <8}</level> | "
               "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
               "<level>{message}</level>",
        level="INFO"
    )

    # File output
    logger.add(
        "logs/bot_{time:YYYY-MM-DD}.log",
        rotation="1 day",
        retention="7 days",
        compression="zip",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} | {message}",
        level="DEBUG"
    )


async def on_startup(bot: Bot):
    """Actions on bot startup."""
    logger.info("Bot is starting...")

    # Initialize database
    await db_service.init_db()
    logger.info("Database initialized")

    # Get bot info
    bot_info = await bot.get_me()
    logger.info(f"Bot started: @{bot_info.username} (ID: {bot_info.id})")

    # Notify admins
    for admin_id in settings.ADMIN_IDS:
        try:
            # Escape underscores in username for Markdown
            safe_username = bot_info.username.replace("_", "\\_")
            await bot.send_message(
                admin_id,
                f"🤖 *Бот запущен!*\n\n"
                f"Имя: @{safe_username}\n"
                f"ID: `{bot_info.id}`",
                parse_mode="Markdown"
            )
        except Exception as e:
            logger.warning(f"Could not notify admin {admin_id}: {e}")


async def on_shutdown(bot: Bot):
    """Actions on bot shutdown."""
    logger.info("Bot is shutting down...")

    # Notify admins
    for admin_id in settings.ADMIN_IDS:
        try:
            await bot.send_message(
                admin_id,
                "🔴 *Бот остановлен*",
                parse_mode="Markdown"
            )
        except Exception:
            pass

    # Close HTTP client
    try:
        from bot.services.http_client import RobustHTTPClient
        if RobustHTTPClient._instance:
            await RobustHTTPClient._instance.close()
    except Exception as e:
        logger.warning(f"Error closing HTTP client: {e}")

    # Close bot session
    await bot.session.close()
    logger.info("Bot shutdown complete")


async def main():
    """Main function to run the bot."""
    setup_logging()

    # Create bot and dispatcher
    bot = Bot(
        token=settings.BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.MARKDOWN)
    )

    dp = Dispatcher()

    # Register startup/shutdown handlers
    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)

    # Register middlewares
    dp.message.middleware(BanCheckMiddleware())  # Check bans first
    dp.callback_query.middleware(BanCheckMiddleware())  # Also for callbacks
    dp.callback_query.middleware(CallbackAnswerMiddleware())  # Ensure callbacks always answered
    dp.message.middleware(ThrottlingMiddleware())

    # Register error handler FIRST (catches all unhandled exceptions)
    dp.include_router(errors_router)
    logger.info("Global error handler registered")

    # Register routers (order matters!)
    dp.include_router(admin.router)  # Admin panel - first priority
    dp.include_router(start.router)
    dp.include_router(help.router)
    dp.include_router(model_selection.router)
    dp.include_router(settings_handler.router)
    dp.include_router(chat.router)  # Must be last - catches all text messages

    logger.info("Routers registered")

    try:
        # Start polling
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Bot stopped by user")
    except Exception as e:
        logger.error(f"Bot crashed: {e}")
        raise
