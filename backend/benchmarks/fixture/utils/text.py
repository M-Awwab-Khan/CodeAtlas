"""Text utilities shared across the bench app."""

import re

_MAX_SLUG_LEN = 60


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:_MAX_SLUG_LEN] or "item"


def truncate(text: str, limit: int = 120) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "\u2026"


def word_count(text: str) -> int:
    return len(re.findall(r"\S+", text))
