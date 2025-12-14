"""AI Models data and categories."""

AI_MODELS = {
    "mistralai/devstral-2512:free": {
        "name": "Devstral 2512",
        "short_name": "Devstral",
        "provider": "Mistral AI",
        "context": "128K",
        "tokens_available": "Free",
        "description": """*Devstral 2512* — специализированная модель для кодинга от Mistral AI.

*Параметры:*
• 123 миллиарда параметров
• Контекст до 128K токенов

*Специализация:*
• Написание и анализ кода
• Рефакторинг
• Отладка
• Объяснение кода

Одна из лучших моделей для задач программирования.""",
        "emoji": "🔷",
        "category": "coding"
    },

    "nex-agi/deepseek-v3.1-nex-n1:free": {
        "name": "DeepSeek V3.1 NEX",
        "short_name": "DeepSeek V3.1",
        "provider": "NEX AGI",
        "context": "64K",
        "tokens_available": "Free",
        "description": """*DeepSeek V3.1 NEX N1* — мощная модель для агентных задач.

*Особенности:*
• Оптимизирована для агентных workflow
• Поддержка сложных рассуждений
• Многошаговые задачи

*Применение:*
• Автоматизация задач
• Планирование
• Решение проблем

Отлично справляется с комплексными запросами.""",
        "emoji": "🌊",
        "category": "reasoning"
    },

    "amazon/nova-2-lite-v1:free": {
        "name": "Amazon Nova 2 Lite",
        "short_name": "Nova 2 Lite",
        "provider": "Amazon",
        "context": "32K",
        "tokens_available": "Free",
        "description": """*Amazon Nova 2 Lite* — быстрая мультимодальная модель от Amazon.

*Особенности:*
• Высокая скорость отклика
• Мультимодальные возможности
• Оптимизация под различные задачи

*Применение:*
• Общие чаты
• Быстрые ответы
• Повседневные задачи

Отличный выбор для быстрых ответов.""",
        "emoji": "📦",
        "category": "general"
    },

    "allenai/olmo-3-32b-think:free": {
        "name": "OLMo 3 32B Think",
        "short_name": "OLMo 3 Think",
        "provider": "AllenAI",
        "context": "32K",
        "tokens_available": "Free",
        "description": """*OLMo 3 32B Think* — модель с глубокими рассуждениями от AllenAI.

*Параметры:*
• 32 миллиарда параметров
• Режим размышлений (thinking)

*Особенности:*
• Открытая модель
• Глубокий анализ
• Логические рассуждения

*Применение:*
• Сложные вопросы
• Анализ
• Исследования

Отлично подходит для задач, требующих размышлений.""",
        "emoji": "🧠",
        "category": "reasoning"
    },

    "nvidia/nemotron-nano-12b-v2-vl:free": {
        "name": "Nemotron Nano 12B",
        "short_name": "Nemotron 12B",
        "provider": "NVIDIA",
        "context": "32K",
        "tokens_available": "Free",
        "description": """*Nemotron Nano 12B V2 VL* — мультимодальная модель от NVIDIA.

*Параметры:*
• 12 миллиардов параметров
• Мультимодальный вход

*Особенности:*
• Работа с изображениями и текстом
• Высокая эффективность
• Оптимизация от NVIDIA

*Применение:*
• Анализ изображений
• Генерация текста
• Мультимодальные задачи

Мощная модель для разнообразных задач.""",
        "emoji": "💚",
        "category": "powerful"
    },

    "kwaipilot/kat-coder-pro:free": {
        "name": "KAT Coder Pro",
        "short_name": "KAT Coder",
        "provider": "KwaiPilot",
        "context": "32K",
        "tokens_available": "Free",
        "description": """*KAT Coder Pro* — специализированный агент для кодинга.

*Особенности:*
• Оптимизирован для программирования
• Агентный подход
• Поддержка множества языков

*Применение:*
• Написание кода
• Рефакторинг
• Code review
• Отладка

Специализированная модель для разработчиков.""",
        "emoji": "🐱",
        "category": "coding"
    },

    "arcee-ai/trinity-mini:free": {
        "name": "Trinity Mini",
        "short_name": "Trinity Mini",
        "provider": "Arcee AI",
        "context": "32K",
        "tokens_available": "Free",
        "description": """*Trinity Mini* — компактная MoE модель от Arcee AI.

*Параметры:*
• 26 миллиардов параметров (sparse MoE)
• Эффективная архитектура

*Особенности:*
• Mixture of Experts
• Быстрая генерация
• Хорошее качество ответов

*Применение:*
• Общие чаты
• Быстрые задачи
• Повседневное использование

Эффективная модель для повседневных задач.""",
        "emoji": "🔺",
        "category": "efficient"
    },

    "tngtech/tng-r1t-chimera:free": {
        "name": "TNG R1T Chimera",
        "short_name": "Chimera R1T",
        "provider": "TNG Tech",
        "context": "32K",
        "tokens_available": "Free",
        "description": """*TNG R1T Chimera* — экспериментальная модель для рассуждений.

*Особенности:*
• Экспериментальная архитектура
• Фокус на рассуждениях
• Инновационный подход

*Применение:*
• Логические задачи
• Рассуждения
• Эксперименты

Интересная модель для экспериментов.""",
        "emoji": "🔬",
        "category": "reasoning"
    }
}

# Model categories for filtering
MODEL_CATEGORIES = {
    "all": "📋 Все модели",
    "reasoning": "🧠 Рассуждения",
    "general": "💬 Общего назначения",
    "efficient": "⚡ Эффективные",
    "powerful": "💪 Мощные",
    "coding": "💻 Кодинг"
}


def get_models_by_category(category: str) -> dict:
    """Get models filtered by category."""
    if category == "all":
        return AI_MODELS
    return {
        model_id: model_info
        for model_id, model_info in AI_MODELS.items()
        if model_info.get("category") == category
    }


def get_model_info(model_id: str) -> dict | None:
    """Get information about a specific model."""
    return AI_MODELS.get(model_id)
