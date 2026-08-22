"""Gemini embedding client: batching, retry with backoff (spec sections 7.4 stage 4, 13.2)."""

import asyncio

from google import genai
from google.genai import types

from app.core.config import settings


class EmbeddingClient:
    def __init__(self, api_key: str | None = None) -> None:
        self._api_key = api_key or settings.gemini_api_key
        self._model = settings.gemini_embedding_model
        self._dimensions = settings.embedding_dimensions
        self._batch_size = max(1, settings.embed_batch_size)
        self._max_retries = 5
        self._client: genai.Client | None = None

    def _get_client(self) -> genai.Client:
        if not self._api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured")
        if self._client is None:
            self._client = genai.Client(api_key=self._api_key)
        return self._client

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for offset in range(0, len(texts), self._batch_size):
            batch = texts[offset : offset + self._batch_size]
            vectors.extend(await self._embed(batch, "RETRIEVAL_DOCUMENT"))
        return vectors

    async def embed_query(self, text: str) -> list[float]:
        return (await self._embed([text], "RETRIEVAL_QUERY"))[0]

    async def _embed(self, batch: list[str], task_type: str) -> list[list[float]]:
        delay = 1.0
        last_error: Exception | None = None
        for attempt in range(1, self._max_retries + 1):
            try:
                response = await self._get_client().aio.models.embed_content(
                    model=self._model,
                    contents=batch,
                    config=types.EmbedContentConfig(
                        task_type=task_type,
                        output_dimensionality=self._dimensions,
                    ),
                )
                return [e.values for e in response.embeddings]
            except Exception as error:
                last_error = error
                message = str(error)
                if "RESOURCE_EXHAUSTED" in message or "429" in message:
                    raise QuotaExhaustedError(message[:300]) from error
                if attempt < self._max_retries:
                    await asyncio.sleep(delay)
                    delay *= 2
        raise RuntimeError(f"embedding failed after {self._max_retries} attempts") from last_error


class QuotaExhaustedError(RuntimeError):
    pass
