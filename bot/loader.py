"""Bot and dispatcher initialization."""
from aiogram import Bot, Dispatcher
from aiogram.enums import ParseMode
from aiogram.client.default import DefaultBotProperties
from aiogram.fsm.storage.memory import MemoryStorage

from bot.config import settings


def create_bot() -> Bot:
    """Create and configure bot instance."""
    return Bot(
        token=settings.BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.MARKDOWN)
    )


def create_dispatcher() -> Dispatcher:
    """Create and configure dispatcher instance."""
    storage = MemoryStorage()
    return Dispatcher(storage=storage)


# Global instances (lazy initialization)
_bot: Bot = None
_dp: Dispatcher = None


def get_bot() -> Bot:
    """Get or create bot instance."""
    global _bot
    if _bot is None:
        _bot = create_bot()
    return _bot


def get_dispatcher() -> Dispatcher:
    """Get or create dispatcher instance."""
    global _dp
    if _dp is None:
        _dp = create_dispatcher()
    return _dp
