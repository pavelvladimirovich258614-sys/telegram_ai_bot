from pydantic_settings import BaseSettings
from typing import List
import os
from dotenv import load_dotenv

load_dotenv()


class Settings(BaseSettings):
    # Telegram
    BOT_TOKEN: str
    ADMIN_IDS: List[int] = []

    # OpenRouter
    OPENROUTER_API_KEY: str
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"

    # Database
    DATABASE_PATH: str = "bot.db"

    # Bot settings
    DEFAULT_MODEL: str = "amazon/nova-2-lite-v1:free"
    MAX_HISTORY_MESSAGES: int = 10
    MAX_MESSAGE_LENGTH: int = 4000
    REQUEST_TIMEOUT: int = 120

    # Rate limiting
    RATE_LIMIT_MESSAGES: int = 20
    RATE_LIMIT_PERIOD: int = 60  # seconds

    # Context management
    MAX_CONTEXT_TOKENS: int = 8000  # Safe limit for free models
    CONTEXT_RESERVE_TOKENS: int = 2000  # Reserve for response

    # Streaming settings
    STREAM_UPDATE_INTERVAL: float = 1.5  # Seconds between message updates
    MIN_STREAM_CHUNK_SIZE: int = 50  # Min chars before updating message

    # Fallback models (in priority order)
    FALLBACK_MODELS: List[str] = [
        "mistralai/devstral-2512:free",
        "amazon/nova-2-lite-v1:free",
        "arcee-ai/trinity-mini:free",
    ]

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"

    @classmethod
    def parse_admin_ids(cls, v):
        if isinstance(v, str):
            return [int(x.strip()) for x in v.split(",") if x.strip()]
        return v


def get_settings() -> Settings:
    """Get settings instance with proper ADMIN_IDS parsing."""
    admin_ids_str = os.getenv("ADMIN_IDS", "")
    admin_ids = [int(x.strip()) for x in admin_ids_str.split(",") if x.strip()]

    return Settings(
        BOT_TOKEN=os.getenv("BOT_TOKEN", ""),
        OPENROUTER_API_KEY=os.getenv("OPENROUTER_API_KEY", ""),
        ADMIN_IDS=admin_ids
    )


settings = get_settings()
