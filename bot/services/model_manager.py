"""Dynamic Model Manager with VIP prioritization and caching."""
import asyncio
import hashlib
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, field

from loguru import logger

from bot.services.http_client import get_http_client
from bot.config import settings


# ============== CATEGORY LOCALIZATION ==============

CATEGORY_INFO = {
    "powerful": {
        "ru": "Мощные",
        "desc": "для сложных задач"
    },
    "reasoning": {
        "ru": "Мыслители",
        "desc": "думают перед ответом"
    },
    "coding": {
        "ru": "Кодинг",
        "desc": "для программирования"
    },
    "chat": {
        "ru": "Общение",
        "desc": "быстрые и лёгкие"
    },
    "vision": {
        "ru": "Зрение",
        "desc": "понимают изображения"
    },
    "general": {
        "ru": "Универсальные",
        "desc": "базовые задачи"
    },
    "roleplay": {
        "ru": "Ролевые",
        "desc": "для RP и историй"
    },
    "creative": {
        "ru": "Творческие",
        "desc": "контент и тексты"
    },
}


def get_category_display(category: str) -> str:
    """
    Get localized category display string.
    
    Format: "English (Русский) — описание"
    Example: "Powerful (Мощные) — для сложных задач"
    """
    if not category:
        return "General (Универсальные)"
    
    cat_lower = category.lower()
    info = CATEGORY_INFO.get(cat_lower)
    
    if info:
        return f"{category.title()} ({info['ru']}) — {info['desc']}"
    else:
        # Fallback: just return the English name
        return category.title()


# ============== VIP PRIORITY MODELS ==============

PRIORITY_MODELS: List[Tuple[str, str]] = [
    ("meta-llama/llama-3.3-70b-instruct:free", "🦙"),
    ("nousresearch/hermes-3-llama-3.1-405b:free", "🧠"),
    ("google/gemini-2.0-flash-exp:free", "⚡"),
    ("google/gemma-3-27b-it:free", "💎"),
    ("mistralai/mistral-small-3.1-24b-instruct:free", "🌪"),
    ("qwen/qwen3-coder:free", "👨‍💻"),
    ("kwaipilot/kat-coder-pro:free", "🐱"),
    ("allenai/olmo-3-32b-think:free", "💭"),
]

# Default icons for different providers
PROVIDER_ICONS = {
    "meta-llama": "🦙",
    "google": "🔷",
    "mistralai": "🌪",
    "openai": "🤖",
    "anthropic": "🔮",
    "qwen": "🐉",
    "deepseek": "🌊",
    "nvidia": "💚",
    "amazon": "📦",
    "microsoft": "🪟",
    "nousresearch": "🧠",
    "allenai": "💭",
    "kwaipilot": "🐱",
    "arcee-ai": "🔺",
    "tngtech": "🔬",
    "nex-agi": "🌟",
    "cohere": "🔗",
}

# Backup local models if API fails
BACKUP_MODELS: Dict[str, dict] = {
    "meta-llama/llama-3.3-70b-instruct:free": {
        "name": "Llama 3.3 70B",
        "short_name": "Llama 70B",
        "provider": "Meta",
        "context": "128K",
        "emoji": "🦙",
        "category": "powerful"
    },
    "google/gemini-2.0-flash-exp:free": {
        "name": "Gemini 2.0 Flash",
        "short_name": "Gemini 2.0",
        "provider": "Google",
        "context": "1M",
        "emoji": "⚡",
        "category": "powerful"
    },
    "mistralai/mistral-small-3.1-24b-instruct:free": {
        "name": "Mistral Small 3.1",
        "short_name": "Mistral 3.1",
        "provider": "Mistral AI",
        "context": "96K",
        "emoji": "🌪",
        "category": "general"
    },
    "qwen/qwen3-coder:free": {
        "name": "Qwen3 Coder",
        "short_name": "Qwen Coder",
        "provider": "Qwen",
        "context": "128K",
        "emoji": "👨‍💻",
        "category": "coding"
    },
    "kwaipilot/kat-coder-pro:free": {
        "name": "KAT Coder Pro",
        "short_name": "KAT Coder",
        "provider": "KwaiPilot",
        "context": "32K",
        "emoji": "🐱",
        "category": "coding"
    },
    "allenai/olmo-3-32b-think:free": {
        "name": "OLMo 3 32B Think",
        "short_name": "OLMo Think",
        "provider": "AllenAI",
        "context": "32K",
        "emoji": "💭",
        "category": "reasoning"
    },
    "nousresearch/hermes-3-llama-3.1-405b:free": {
        "name": "Hermes 3 405B",
        "short_name": "Hermes 405B",
        "provider": "Nous Research",
        "context": "128K",
        "emoji": "🧠",
        "category": "powerful"
    },
    "google/gemma-3-27b-it:free": {
        "name": "Gemma 3 27B",
        "short_name": "Gemma 3",
        "provider": "Google",
        "context": "96K",
        "emoji": "💎",
        "category": "general"
    },
}


@dataclass
class ModelInfo:
    """Model information container."""
    id: str
    name: str
    short_name: str
    provider: str
    context: str
    emoji: str
    category: str = "general"
    is_priority: bool = False
    
    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "short_name": self.short_name,
            "provider": self.provider,
            "context": self.context,
            "emoji": self.emoji,
            "category": self.category,
            "is_priority": self.is_priority,
        }


class ModelManager:
    """
    Dynamic model manager with:
    - API fetching from OpenRouter
    - VIP priority list
    - Caching (1 hour)
    - Backup fallback
    """
    
    CACHE_DURATION = timedelta(hours=1)
    API_URL = "https://openrouter.ai/api/v1/models"
    
    def __init__(self):
        self._models: Dict[str, ModelInfo] = {}
        self._models_list: List[ModelInfo] = []
        self._last_fetch: Optional[datetime] = None
        self._lock = asyncio.Lock()
        self._initialized = False
        
        # Build priority model ID set for fast lookup
        self._priority_ids = {model_id for model_id, _ in PRIORITY_MODELS}
        self._priority_icons = {model_id: icon for model_id, icon in PRIORITY_MODELS}
    
    def _get_short_id(self, model_id: str) -> str:
        """Generate short callback ID (max 64 bytes for Telegram)."""
        # If model_id is short enough, use it directly
        if len(f"model_info:{model_id}") <= 64:
            return model_id
        
        # Otherwise, hash it
        hash_obj = hashlib.md5(model_id.encode())
        return hash_obj.hexdigest()[:16]
    
    def _extract_model_info(self, raw_model: dict) -> Optional[ModelInfo]:
        """Extract ModelInfo from raw API response."""
        model_id = raw_model.get("id", "")
        
        if not model_id:
            return None
        
        # Extract provider from model_id
        provider = model_id.split("/")[0] if "/" in model_id else "Unknown"
        
        # Get display name
        name = raw_model.get("name", model_id.split("/")[-1])
        
        # Create short name (remove provider prefix, clean up)
        short_name = name
        if "/" in name:
            short_name = name.split("/")[-1]
        # Remove common suffixes
        for suffix in [":free", "-instruct", "-chat", "-it"]:
            if short_name.lower().endswith(suffix):
                short_name = short_name[:-len(suffix)]
        # Truncate if too long
        if len(short_name) > 20:
            short_name = short_name[:17] + "..."
        
        # Get context length
        context_length = raw_model.get("context_length", 0)
        if context_length >= 1000000:
            context = f"{context_length // 1000000}M"
        elif context_length >= 1000:
            context = f"{context_length // 1000}K"
        else:
            context = str(context_length)
        
        # Get emoji
        is_priority = model_id in self._priority_ids
        if is_priority:
            emoji = self._priority_icons.get(model_id, "🤖")
        else:
            emoji = PROVIDER_ICONS.get(provider, "🤖")
        
        # Determine category
        category = "general"
        name_lower = name.lower()
        if any(kw in name_lower for kw in ["coder", "code", "dev"]):
            category = "coding"
        elif any(kw in name_lower for kw in ["think", "reason", "math"]):
            category = "reasoning"
        elif any(kw in name_lower for kw in ["405b", "70b", "gemini-2", "gpt-4"]):
            category = "powerful"
        elif any(kw in name_lower for kw in ["mini", "lite", "small", "nano"]):
            category = "efficient"
        
        # Provider display name
        provider_map = {
            "meta-llama": "Meta",
            "google": "Google",
            "mistralai": "Mistral AI",
            "openai": "OpenAI",
            "anthropic": "Anthropic",
            "qwen": "Qwen",
            "deepseek": "DeepSeek",
            "nvidia": "NVIDIA",
            "amazon": "Amazon",
            "nousresearch": "Nous Research",
            "allenai": "AllenAI",
            "kwaipilot": "KwaiPilot",
            "arcee-ai": "Arcee AI",
            "tngtech": "TNG Tech",
            "nex-agi": "NEX AGI",
        }
        provider_display = provider_map.get(provider, provider.title())
        
        return ModelInfo(
            id=model_id,
            name=name,
            short_name=short_name,
            provider=provider_display,
            context=context,
            emoji=emoji,
            category=category,
            is_priority=is_priority
        )
    
    async def fetch_models(self, force: bool = False) -> bool:
        """
        Fetch models from OpenRouter API.
        
        Returns True if successful, False if using backup.
        """
        async with self._lock:
            # Check cache validity
            if not force and self._last_fetch:
                if datetime.now() - self._last_fetch < self.CACHE_DURATION:
                    return True
            
            try:
                http_client = await get_http_client()
                
                response = await http_client.get(
                    self.API_URL,
                    headers={
                        "Authorization": f"Bearer {settings.OPENROUTER_API_KEY}",
                        "Content-Type": "application/json"
                    }
                )
                
                if response.status != 200:
                    logger.warning(f"Failed to fetch models: HTTP {response.status}")
                    return await self._use_backup()
                
                data = await response.json()
                raw_models = data.get("data", [])
                
                if not raw_models:
                    logger.warning("No models received from API")
                    return await self._use_backup()
                
                # Filter free models
                free_models: List[ModelInfo] = []
                
                for raw in raw_models:
                    pricing = raw.get("pricing", {})
                    prompt_price = pricing.get("prompt", "1")
                    
                    # Check if free (price is "0" or 0)
                    try:
                        is_free = float(prompt_price) == 0
                    except (ValueError, TypeError):
                        is_free = str(prompt_price) == "0"
                    
                    if not is_free:
                        continue
                    
                    model_info = self._extract_model_info(raw)
                    if model_info:
                        free_models.append(model_info)
                
                if not free_models:
                    logger.warning("No free models found")
                    return await self._use_backup()
                
                # Sort: priority first (in order), then alphabetically
                priority_order = {model_id: idx for idx, (model_id, _) in enumerate(PRIORITY_MODELS)}
                
                def sort_key(m: ModelInfo) -> Tuple[int, int, str]:
                    if m.is_priority:
                        return (0, priority_order.get(m.id, 999), m.name.lower())
                    return (1, 0, m.name.lower())
                
                free_models.sort(key=sort_key)
                
                # Update cache
                self._models_list = free_models
                self._models = {m.id: m for m in free_models}
                self._last_fetch = datetime.now()
                self._initialized = True
                
                logger.info(f"Loaded {len(free_models)} free models ({sum(1 for m in free_models if m.is_priority)} priority)")
                return True
                
            except Exception as e:
                logger.error(f"Error fetching models: {e}")
                return await self._use_backup()
    
    async def _use_backup(self) -> bool:
        """Load backup models when API fails."""
        if self._initialized and self._models:
            logger.info("Using cached models (API unavailable)")
            return True
        
        logger.info("Using backup model list")
        
        backup_list: List[ModelInfo] = []
        
        for model_id, info in BACKUP_MODELS.items():
            is_priority = model_id in self._priority_ids
            backup_list.append(ModelInfo(
                id=model_id,
                name=info["name"],
                short_name=info["short_name"],
                provider=info["provider"],
                context=info["context"],
                emoji=info["emoji"],
                category=info.get("category", "general"),
                is_priority=is_priority
            ))
        
        # Sort by priority
        priority_order = {model_id: idx for idx, (model_id, _) in enumerate(PRIORITY_MODELS)}
        
        def sort_key(m: ModelInfo) -> Tuple[int, int, str]:
            if m.is_priority:
                return (0, priority_order.get(m.id, 999), m.name.lower())
            return (1, 0, m.name.lower())
        
        backup_list.sort(key=sort_key)
        
        self._models_list = backup_list
        self._models = {m.id: m for m in backup_list}
        self._initialized = True
        
        return False
    
    async def get_models(self) -> List[ModelInfo]:
        """Get all available models (fetches if needed)."""
        if not self._initialized:
            await self.fetch_models()
        return self._models_list
    
    async def get_model(self, model_id: str) -> Optional[ModelInfo]:
        """Get specific model by ID."""
        if not self._initialized:
            await self.fetch_models()
        return self._models.get(model_id)
    
    async def get_models_page(self, page: int, per_page: int = 6) -> Tuple[List[ModelInfo], int]:
        """
        Get paginated models.
        
        Returns: (models_on_page, total_pages)
        """
        models = await self.get_models()
        total_pages = (len(models) + per_page - 1) // per_page
        
        start = page * per_page
        end = start + per_page
        
        return models[start:end], total_pages
    
    async def is_valid_model(self, model_id: str) -> bool:
        """Check if model ID is valid."""
        if not self._initialized:
            await self.fetch_models()
        return model_id in self._models
    
    async def get_default_model(self) -> str:
        """Get default model ID."""
        # Prefer first priority model if available
        models = await self.get_models()
        for model in models:
            if model.is_priority:
                return model.id
        
        # Fallback to first available
        if models:
            return models[0].id
        
        # Ultimate fallback
        return settings.DEFAULT_MODEL
    
    def get_model_for_callback(self, model_id: str) -> str:
        """Get model ID suitable for callback_data (max 64 bytes)."""
        full_callback = f"model_info:{model_id}"
        if len(full_callback.encode('utf-8')) <= 64:
            return model_id
        
        # Use hash for long IDs
        return self._get_short_id(model_id)
    
    async def resolve_callback_id(self, callback_id: str) -> Optional[str]:
        """Resolve short callback ID back to full model ID."""
        # First try direct match
        if callback_id in self._models:
            return callback_id
        
        # Try to find by hash
        for model_id in self._models:
            if self._get_short_id(model_id) == callback_id:
                return model_id
        
        return None


# Global instance
model_manager = ModelManager()
