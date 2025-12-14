"""OpenRouter API service with Smart Fallback, Context Management, and Streaming."""
import asyncio
import json
import re
from typing import AsyncGenerator, Optional, List, Dict, Tuple
from dataclasses import dataclass

from loguru import logger

from bot.config import settings
from bot.services.http_client import get_http_client, APIError, NetworkError


@dataclass
class ChatResponse:
    """Response from chat completion."""
    content: str
    model_used: str
    used_fallback: bool = False
    fallback_reason: Optional[str] = None


# Error codes that trigger fallback
FALLBACK_ERROR_CODES = {400, 404, 429, 500, 502, 503}


def sanitize_text(text: str) -> str:
    """
    Sanitize AI response text by removing forbidden formatting.
    
    IMPORTANT: This should only be called on COMPLETE text, not on streaming chunks!
    
    Removes:
    - Markdown headings (###, ##, #)
    - Long dashes (—, –) -> replaced with regular dash
    - List markers (- at line start)
    - Bold markers around headings
    
    Preserves:
    - All spaces between words
    - Newlines for paragraph structure
    - Colons (they're fine for readability)
    """
    if not text:
        return text
    
    # Remove Markdown headings (###, ##, #) at start of line
    # Keep the text after the heading marker
    text = re.sub(r'^#{1,6}\s*', '', text, flags=re.MULTILINE)
    
    # Remove **text** that looks like headers (at start of line)
    text = re.sub(r'^\*\*([^*]+)\*\*\s*$', r'\1', text, flags=re.MULTILINE)
    
    # Replace long dashes with regular dash (NOT empty!)
    text = text.replace('—', ' - ')
    text = text.replace('–', ' - ')
    
    # Remove list markers at start of line, but keep content
    # "- item" -> "item" (with preserved spacing)
    text = re.sub(r'^\s*[-•]\s+', '', text, flags=re.MULTILINE)
    
    # Clean up multiple spaces (but keep single spaces!)
    text = re.sub(r' {2,}', ' ', text)
    
    # Clean up multiple newlines (max 2 for paragraph breaks)
    text = re.sub(r'\n{3,}', '\n\n', text)
    
    return text.strip()


def get_system_prompt(model_name: str, model_id: str) -> str:
    """
    Generate dynamic system prompt with anti-fluff rules.

    Args:
        model_name: Human-readable model name (e.g., "Devstral 2512")
        model_id: Model ID (e.g., "mistralai/devstral-2512:free")
    """
    # Extract provider from model_id
    provider = model_id.split("/")[0] if "/" in model_id else "Unknown"
    provider_map = {
        "mistralai": "Mistral AI",
        "amazon": "Amazon",
        "nvidia": "NVIDIA",
        "allenai": "AllenAI",
        "arcee-ai": "Arcee AI",
        "kwaipilot": "KwaiPilot",
        "tngtech": "TNG Tech",
        "nex-agi": "NEX AGI",
        "google": "Google",
        "meta-llama": "Meta",
    }
    provider_name = provider_map.get(provider, provider.title())

    return f"""Ты — {model_name}, языковая модель от {provider_name}.

КРИТИЧЕСКИ ВАЖНЫЕ ПРАВИЛА:
1. Ты НЕ ChatGPT. Ты НЕ разработка OpenAI. Ты НЕ GPT-4. Ты — {model_name}.
2. Если спросят кто ты — отвечай что ты {model_name} от {provider_name}.

ПРАВИЛА ВЫВОДА:
1. НИКАКИХ вступлений: "Конечно!", "Хорошо!", "Вот ответ:", "С удовольствием!", "Давайте разберёмся" — ЗАПРЕЩЕНЫ.
2. СРАЗУ суть. Начинай ответ с главного.
3. Если просят код — ТОЛЬКО код с минимальными комментариями внутри кода. Без объяснений до/после если не просят.
4. Если просят текст поста/статьи — ТОЛЬКО текст. Без мета-комментариев типа "вот пост для вас".
5. Технические примечания и дисклеймеры пиши ТОЛЬКО в самом конце после разделителя "---".
6. Отвечай на том языке, на котором задан вопрос.
7. Будь точным и конкретным. Избегай общих фраз без конкретики.
8. Если не знаешь ответ — скажи честно, не выдумывай.

NEGATIVE CONSTRAINTS (СТРОГО ЗАПРЕЩЕНО):
- НЕ используй Markdown-заголовки (###, ##, #)
- НЕ используй двоеточия (:) в тексте. Вместо "Пример:" пиши "Пример."
- НЕ используй длинные тире (—)
- НЕ используй маркеры списков (-). Просто начинай с новой строки
- Пиши простыми абзацами. Если нужен список, просто пиши каждый пункт с новой строки

ФОРМАТИРОВАНИЕ:
- Код оборачивай в блоки с указанием языка: ```python
- Для inline кода используй `backticks`
- Для выделения используй **жирный** текст"""


def estimate_tokens(text: str) -> int:
    """
    Estimate token count for text.
    ~4 chars/token for English, ~2.5 chars/token for Cyrillic.
    """
    cyrillic = len(re.findall(r'[\u0400-\u04FF]', text))
    other = len(text) - cyrillic
    return int(cyrillic / 2.5 + other / 4)


def estimate_messages_tokens(messages: List[Dict[str, str]]) -> int:
    """Estimate total tokens in message list."""
    total = 0
    for msg in messages:
        # Add overhead for role and formatting (~4 tokens per message)
        total += 4
        total += estimate_tokens(msg.get("content", ""))
    return total


def validate_and_fix_messages(messages: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """
    Validate and fix message history to prevent API errors.

    Rules:
    - First non-system message MUST be 'user'
    - No empty messages
    - Proper role alternation (when possible)
    """
    if not messages:
        return messages

    fixed = []
    system_msg = None

    # Extract system message if present
    for msg in messages:
        if msg.get("role") == "system":
            system_msg = msg
            break

    # Collect non-system messages
    non_system = [m for m in messages if m.get("role") != "system"]

    # Filter out empty messages
    non_system = [m for m in non_system if m.get("content", "").strip()]

    # Ensure first message is 'user'
    if non_system and non_system[0].get("role") != "user":
        # Find first user message
        first_user_idx = None
        for i, msg in enumerate(non_system):
            if msg.get("role") == "user":
                first_user_idx = i
                break

        if first_user_idx is not None:
            # Remove assistant messages before first user
            non_system = non_system[first_user_idx:]
        else:
            # No user messages at all - this shouldn't happen
            # but if it does, prepend a dummy user message
            logger.warning("No user messages found in history, adding placeholder")
            non_system.insert(0, {"role": "user", "content": "Привет"})

    # Build final list
    if system_msg:
        fixed.append(system_msg)
    fixed.extend(non_system)

    return fixed


def trim_context(
    messages: List[Dict[str, str]],
    max_tokens: int,
    preserve_system: bool = True
) -> List[Dict[str, str]]:
    """
    Trim message history to fit within token limit.

    Strategy:
    - Always preserve system prompt (if present)
    - Always preserve latest user message
    - Remove oldest messages first
    """
    if not messages:
        return messages

    current_tokens = estimate_messages_tokens(messages)
    if current_tokens <= max_tokens:
        return messages

    result = []
    system_msg = None

    # Extract and preserve system message
    if preserve_system and messages and messages[0].get("role") == "system":
        system_msg = messages[0]
        messages = messages[1:]

    # Always keep the last message (current user query)
    if messages:
        last_msg = messages[-1]
        messages = messages[:-1]
    else:
        return [system_msg] if system_msg else []

    # Calculate available tokens
    system_tokens = estimate_messages_tokens([system_msg]) if system_msg else 0
    last_tokens = estimate_messages_tokens([last_msg])
    available = max_tokens - system_tokens - last_tokens

    # Add messages from newest to oldest until we hit the limit
    selected = []
    for msg in reversed(messages):
        msg_tokens = estimate_messages_tokens([msg])
        if available >= msg_tokens:
            selected.insert(0, msg)
            available -= msg_tokens
        else:
            break

    # Build final result
    if system_msg:
        result.append(system_msg)
    result.extend(selected)
    result.append(last_msg)

    trimmed_count = len(messages) - len(selected)
    if trimmed_count > 0:
        logger.info(f"Trimmed {trimmed_count} messages to fit context limit")

    return result


class OpenRouterService:
    """
    OpenRouter API service with:
    - Smart Fallback on errors
    - Context management (validation & trimming)
    - Streaming support
    - Retry mechanism via RobustHTTPClient
    """

    def __init__(self):
        self.base_url = settings.OPENROUTER_BASE_URL
        self.api_key = settings.OPENROUTER_API_KEY
        self.headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://t.me/openrouter_ai_assistant_bot",
            "X-Title": "Telegram AI Bot"
        }

    def _get_fallback_models(self, exclude_model: str) -> List[str]:
        """
        Get list of fallback models excluding the failed one.
        
        IMPORTANT: Many "free" models route through same providers (Venice, etc.)
        We prioritize models from DIFFERENT infrastructure providers.
        """
        # Models known to use DIFFERENT backend providers
        diversified_fallbacks = [
            # Google's own infrastructure (not Venice)
            "google/gemma-3-27b-it:free",
            "google/gemini-2.0-flash-exp:free",
            
            # DeepSeek's infrastructure
            "deepseek/deepseek-chat-v3-0324:free",
            "deepseek/deepseek-r1-0528:free",
            
            # Qwen/Alibaba infrastructure  
            "qwen/qwen-2.5-72b-instruct:free",
            "qwen/qwen3-32b:free",
            
            # Other providers
            "microsoft/phi-4:free",
            "meta-llama/llama-3.3-70b-instruct:free",
            "mistralai/mistral-small-3.1-24b-instruct:free",
        ]
        fallbacks = [m for m in diversified_fallbacks if m != exclude_model]
        return fallbacks[:6]  # Try up to 6 different models

    async def _make_request(
        self,
        model: str,
        messages: List[Dict[str, str]],
        temperature: float,
        max_tokens: int,
        stream: bool = False
    ) -> Tuple[Optional[str], Optional[str], bool]:
        """
        Make API request to OpenRouter.

        Returns: (content, error_message, is_retryable)
        """
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": stream
        }

        try:
            http_client = await get_http_client()

            if stream:
                # Return generator for streaming
                return (model, None, False)

            response = await http_client.post(
                f"{self.base_url}/chat/completions",
                headers=self.headers,
                json=payload
            )

            if response.status != 200:
                error_text = await response.text()
                logger.error(f"OpenRouter API error: {response.status} - {error_text}")

                # Parse error
                try:
                    error_data = json.loads(error_text)
                    error_msg = error_data.get("error", {}).get("message", error_text)
                except json.JSONDecodeError:
                    error_msg = error_text

                is_retryable = response.status in FALLBACK_ERROR_CODES
                return (None, f"Error {response.status}: {error_msg[:200]}", is_retryable)

            data = await response.json()
            content = data["choices"][0]["message"]["content"]
            return (content, None, False)

        except NetworkError as e:
            logger.error(f"Network error: {e}")
            return (None, str(e), True)
        except asyncio.TimeoutError:
            logger.error("Request timeout")
            return (None, "Превышено время ожидания", True)
        except Exception as e:
            logger.error(f"Unexpected error: {e}")
            return (None, str(e), False)

    async def chat_completion(
        self,
        model: str,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 2048,
        enable_fallback: bool = True,
        add_system_prompt: bool = True
    ) -> ChatResponse:
        """
        Send chat completion request with Smart Fallback.

        Features:
        - Automatic context validation and trimming
        - Dynamic system prompt injection
        - Fallback to alternative models on error
        """
        # Get model name from model_id
        model_name = model.split("/")[-1].split(":")[0].replace("-", " ").title()

        # Check if model supports system prompts
        supports_system = not model.startswith("google/")

        # Prepare messages with system prompt
        prepared_messages = []
        if supports_system and add_system_prompt:
            system_prompt = get_system_prompt(model_name, model)
            prepared_messages.append({"role": "system", "content": system_prompt})

        # Add user messages (excluding any existing system prompts)
        for msg in messages:
            if msg.get("role") != "system":
                prepared_messages.append(msg)

        # Validate message order
        prepared_messages = validate_and_fix_messages(prepared_messages)

        # Trim context to fit model limits
        max_context = settings.MAX_CONTEXT_TOKENS - settings.CONTEXT_RESERVE_TOKENS
        prepared_messages = trim_context(prepared_messages, max_context)

        # Try primary model
        content, error, is_retryable = await self._make_request(
            model, prepared_messages, temperature, max_tokens
        )

        if content:
            return ChatResponse(content=content, model_used=model)

        # If error and fallback enabled, try fallback models
        if enable_fallback and is_retryable:
            fallback_models = self._get_fallback_models(model)
            logger.warning(f"Primary model {model} failed, trying fallbacks: {fallback_models}")

            for fallback_model in fallback_models:
                # Update system prompt for fallback model
                fallback_name = fallback_model.split("/")[-1].split(":")[0].replace("-", " ").title()

                if supports_system and add_system_prompt:
                    prepared_messages[0] = {
                        "role": "system",
                        "content": get_system_prompt(fallback_name, fallback_model)
                    }

                content, fb_error, _ = await self._make_request(
                    fallback_model, prepared_messages, temperature, max_tokens
                )

                if content:
                    logger.info(f"Fallback successful with {fallback_model}")
                    return ChatResponse(
                        content=content,
                        model_used=fallback_model,
                        used_fallback=True,
                        fallback_reason=error
                    )

        # All attempts failed
        raise Exception(error or "Не удалось получить ответ от AI")

    async def chat_completion_stream(
        self,
        model: str,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 2048,
        add_system_prompt: bool = True
    ) -> AsyncGenerator[Tuple[str, bool], None]:
        """
        Streaming chat completion with Smart Fallback.

        Yields: (chunk, is_first_chunk)
        If fallback is used, first chunk contains fallback warning.
        """
        model_name = model.split("/")[-1].split(":")[0].replace("-", " ").title()
        supports_system = not model.startswith("google/")

        # Prepare messages
        prepared_messages = []
        if supports_system and add_system_prompt:
            system_prompt = get_system_prompt(model_name, model)
            prepared_messages.append({"role": "system", "content": system_prompt})

        for msg in messages:
            if msg.get("role") != "system":
                prepared_messages.append(msg)

        prepared_messages = validate_and_fix_messages(prepared_messages)
        max_context = settings.MAX_CONTEXT_TOKENS - settings.CONTEXT_RESERVE_TOKENS
        prepared_messages = trim_context(prepared_messages, max_context)

        # Models to try (primary + fallbacks)
        models_to_try = [model] + self._get_fallback_models(model)
        used_fallback = False
        current_model = model

        for try_model in models_to_try:
            try:
                http_client = await get_http_client()

                # Update system prompt for current model
                if supports_system and add_system_prompt and try_model != model:
                    fb_name = try_model.split("/")[-1].split(":")[0].replace("-", " ").title()
                    prepared_messages[0] = {
                        "role": "system",
                        "content": get_system_prompt(fb_name, try_model)
                    }
                    used_fallback = True
                    current_model = try_model

                payload = {
                    "model": try_model,
                    "messages": prepared_messages,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                    "stream": True
                }

                async with http_client.stream_request(
                    "POST",
                    f"{self.base_url}/chat/completions",
                    headers=self.headers,
                    json=payload
                ) as response:
                    if response.status != 200:
                        error_text = await response.text()
                        logger.error(f"Stream error {response.status}: {error_text}")
                        if response.status in FALLBACK_ERROR_CODES:
                            await asyncio.sleep(0.3)  # Brief delay before fallback
                            continue  # Try next model
                        raise Exception(f"API Error: {response.status}")

                    is_first = True
                    async for line in response.content:
                        line = line.decode("utf-8").strip()
                        if not line or not line.startswith("data: "):
                            continue

                        data = line[6:]
                        if data == "[DONE]":
                            break

                        try:
                            chunk = json.loads(data)
                            content = chunk.get("choices", [{}])[0].get("delta", {}).get("content")
                            if content:
                                # Don't sanitize chunks! Sanitize only the full response at the end
                                yield (content, is_first, current_model, used_fallback)
                                is_first = False
                        except json.JSONDecodeError:
                            continue

                    # Success - exit the retry loop
                    return

            except NetworkError as e:
                logger.warning(f"Network error with {try_model}: {e}")
                await asyncio.sleep(0.5)  # Brief delay before next fallback
                continue
            except Exception as e:
                logger.error(f"Stream error with {try_model}: {e}")
                await asyncio.sleep(0.5)  # Brief delay before next fallback
                continue

        # All models failed
        raise Exception("Не удалось получить ответ от AI. Все модели недоступны.")

    def get_model_info(self, model_id: str) -> Optional[dict]:
        """Get information about a model (deprecated, use ModelManager)."""
        # Basic info extraction from model_id
        name = model_id.split("/")[-1].split(":")[0].replace("-", " ").title()
        provider = model_id.split("/")[0] if "/" in model_id else "Unknown"
        return {
            "name": name,
            "short_name": name[:20],
            "provider": provider.title(),
            "emoji": "🤖"
        }

    def is_valid_model(self, model_id: str) -> bool:
        """Check if model ID looks valid (has provider/model format)."""
        return "/" in model_id and len(model_id) > 5


# Global instance
openrouter_service = OpenRouterService()
