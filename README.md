# Telegram AI Bot с OpenRouter

Telegram бот с интеграцией бесплатных AI моделей через OpenRouter API.

## Возможности

- Доступ к различным бесплатным AI моделям (Kimi K2, Llama 3.2, Qwen3, Gemma и др.)
- Выбор модели через удобное меню с описаниями
- Сохранение истории диалогов
- Настройка температуры генерации
- Антифлуд защита
- Статистика использования

## Установка

1. Клонируйте репозиторий:
```bash
git clone <repository-url>
cd telegram_ai_bot
```

2. Создайте виртуальное окружение:
```bash
python -m venv venv
source venv/bin/activate  # Linux/Mac
# или
venv\Scripts\activate  # Windows
```

3. Установите зависимости:
```bash
pip install -r requirements.txt
```

4. Создайте файл `.env` на основе `.env.example`:
```bash
cp .env.example .env
```

5. Заполните `.env`:
```env
BOT_TOKEN=ваш_токен_бота
OPENROUTER_API_KEY=ваш_ключ_openrouter
ADMIN_IDS=ваш_telegram_id
```

## Запуск

```bash
python run.py
```

## Команды бота

| Команда | Описание |
|---------|----------|
| `/start` | Запустить бота |
| `/help` | Справка |
| `/model` | Выбрать модель |
| `/current` | Текущая модель |
| `/clear` | Очистить историю |
| `/stats` | Статистика |
| `/settings` | Настройки |

## Доступные модели

| Модель | Провайдер | Контекст | Описание |
|--------|-----------|----------|----------|
| Kimi K2 | MoonshotAI | 33K | MoE модель для рассуждений и кодинга |
| Llama 3.2 3B | Meta | 131K | Универсальная мультиязычная модель |
| Qwen3 4B | Qwen | 41K | Двухрежимная модель (thinking/fast) |
| Gemma 3 12B | Google | 33K | Мощная мультимодальная модель |
| Gemma 3 4B | Google | 33K | Компактная версия Gemma |
| Gemma 3n 2B | Google | 8K | Эффективная модель |
| Gemma 3n 4B | Google | 8K | Мобильная оптимизация |
| Llama Guard 4 | Meta | 262K | Модерация контента |

## Структура проекта

```
telegram_ai_bot/
├── bot/
│   ├── __init__.py
│   ├── main.py          # Точка входа
│   ├── config.py        # Конфигурация
│   ├── loader.py        # Инициализация
│   ├── handlers/        # Обработчики команд
│   ├── keyboards/       # Клавиатуры
│   ├── services/        # Сервисы (DB, API)
│   ├── models/          # Модели данных
│   ├── middlewares/     # Middleware
│   └── utils/           # Утилиты
├── .env.example
├── .gitignore
├── requirements.txt
├── README.md
└── run.py
```

## Технологии

- Python 3.11+
- aiogram 3.x
- aiohttp
- aiosqlite
- loguru
- pydantic-settings

## Лицензия

MIT
