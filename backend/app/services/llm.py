"""Provider-agnostic chat model access via LangChain (spec: model agnosticism)."""

from functools import lru_cache

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

from app.core.config import settings


@lru_cache
def get_chat_model() -> BaseChatModel:
    if settings.llm_provider == "nvidia":
        return init_chat_model(
            settings.nvidia_model,
            model_provider="openai",
            base_url=settings.nvidia_base_url,
            api_key=settings.nvidia_api_key,
        )
    return init_chat_model(
        settings.gemini_chat_model,
        model_provider="google_genai",
        api_key=settings.gemini_api_key,
    )


def chunk_text(chunk) -> str:
    content = chunk.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(part.get("text", "") for part in content if isinstance(part, dict))
    return ""
