"""Helper functions for the bot."""
import re
from typing import List

from bot.config import settings


def escape_markdown(text: str) -> str:
    """
    Escape special Markdown characters.
    For MarkdownV2 format.
    """
    escape_chars = r'_*[]()~`>#+-=|{}.!'
    return re.sub(f'([{re.escape(escape_chars)}])', r'\\\1', text)


def escape_markdown_v1(text: str) -> str:
    """
    Escape special Markdown characters for v1.
    """
    escape_chars = r'_*`['
    return re.sub(f'([{re.escape(escape_chars)}])', r'\\\1', text)


def truncate_text(text: str, max_length: int = 100, suffix: str = "...") -> str:
    """
    Truncate text to specified length.
    """
    if len(text) <= max_length:
        return text
    return text[:max_length - len(suffix)] + suffix


def format_model_name(model_id: str) -> str:
    """
    Format model ID to human-readable name.
    Example: 'google/gemma-3-12b-it:free' -> 'Gemma 3 12B'
    """
    # Extract model name from ID
    name = model_id.split("/")[-1]  # Remove provider
    name = name.split(":")[0]  # Remove :free suffix

    # Clean up common patterns
    name = name.replace("-it", "")
    name = name.replace("-instruct", "")
    name = name.replace("-", " ")

    # Capitalize
    return name.title()


def split_message(text: str, max_length: int = None) -> List[str]:
    """
    Split long message into chunks.
    Tries to split at sentence boundaries when possible.
    """
    max_length = max_length or settings.MAX_MESSAGE_LENGTH

    if len(text) <= max_length:
        return [text]

    chunks = []
    current_chunk = ""

    # Try to split by paragraphs first
    paragraphs = text.split("\n\n")

    for paragraph in paragraphs:
        if len(current_chunk) + len(paragraph) + 2 <= max_length:
            if current_chunk:
                current_chunk += "\n\n"
            current_chunk += paragraph
        else:
            if current_chunk:
                chunks.append(current_chunk)
            # If paragraph itself is too long, split by sentences
            if len(paragraph) > max_length:
                sentences = re.split(r'(?<=[.!?])\s+', paragraph)
                current_chunk = ""
                for sentence in sentences:
                    if len(current_chunk) + len(sentence) + 1 <= max_length:
                        if current_chunk:
                            current_chunk += " "
                        current_chunk += sentence
                    else:
                        if current_chunk:
                            chunks.append(current_chunk)
                        # If sentence is still too long, just split by length
                        if len(sentence) > max_length:
                            for i in range(0, len(sentence), max_length):
                                chunks.append(sentence[i:i + max_length])
                            current_chunk = ""
                        else:
                            current_chunk = sentence
            else:
                current_chunk = paragraph

    if current_chunk:
        chunks.append(current_chunk)

    return chunks


def format_number(num: int) -> str:
    """
    Format large numbers with K, M suffixes.
    """
    if num >= 1_000_000:
        return f"{num / 1_000_000:.1f}M"
    elif num >= 1_000:
        return f"{num / 1_000:.1f}K"
    return str(num)


def calculate_tokens_estimate(text: str) -> int:
    """
    Rough estimate of tokens in text.
    Approximately 4 characters per token for English,
    2-3 for Russian/Cyrillic.
    """
    # Count Cyrillic characters
    cyrillic_count = len(re.findall(r'[\u0400-\u04FF]', text))
    other_count = len(text) - cyrillic_count

    # Estimate tokens
    cyrillic_tokens = cyrillic_count / 2.5
    other_tokens = other_count / 4

    return int(cyrillic_tokens + other_tokens)
