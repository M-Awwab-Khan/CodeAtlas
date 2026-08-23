"""Embedding clients behind one facade (spec sections 7.4 stage 4, 13.2).

`EmbeddingClient` is the public interface every call site uses; the backend
is selected by `EMBEDDING_PROVIDER`:

- `gemini` — google-genai with retrieval task types
- `azure`  — LangChain `AzureOpenAIEmbeddings` against an Azure AI Foundry
             deployment of text-embedding-3-small

Both share batching, retry with exponential backoff, and quota fast-fail.
"""

import asyncio

from app.core.config import settings


class QuotaExhaustedError(RuntimeError):
    pass


class GeminiBackend:
    def __init__(self) -> None:
        from google import genai

        if not settings.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured")
        self._client = genai.Client(api_key=settings.gemini_api_key)
        self._model = settings.gemini_embedding_model

    async def embed_batch(self, texts: list[str], mode: str) -> list[list[float]]:
        from google.genai import types

        response = await self._client.aio.models.embed_content(
            model=self._model,
            contents=texts,
            config=types.EmbedContentConfig(
                task_type="RETRIEVAL_QUERY" if mode == "query" else "RETRIEVAL_DOCUMENT",
                output_dimensionality=settings.embedding_dimensions,
            ),
        )
        return [embedding.values for embedding in response.embeddings]


class AzureBackend:
    """Azure AI Foundry embedding deployment via the LangChain OpenAI
    integration. `dimensions` truncates text-embedding-3-small output so the
    pgvector column width stays whatever EMBEDDING_DIMENSIONS is."""

    def __init__(self) -> None:
        if not settings.azure_openai_endpoint or not settings.azure_openai_api_key:
            raise RuntimeError(
                "AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY are required "
                "when EMBEDDING_PROVIDER=azure"
            )
        self._client = None

    def _get_client(self):
        if self._client is None:
            from langchain_openai import AzureOpenAIEmbeddings

            self._client = AzureOpenAIEmbeddings(
                azure_endpoint=settings.azure_openai_endpoint,
                api_key=settings.azure_openai_api_key,
                api_version=settings.azure_openai_api_version,
                azure_deployment=settings.azure_embedding_deployment,
                dimensions=settings.embedding_dimensions,
                chunk_size=max(1, settings.embed_batch_size),
            )
        return self._client

    async def embed_batch(self, texts: list[str], mode: str) -> list[list[float]]:
        if mode == "query":
            return [await self._get_client().aembed_query(texts[0])]
        return await self._get_client().aembed_documents(texts)


def _backend_for(provider: str):
    lowered = provider.lower()
    if lowered == "azure":
        return AzureBackend()
    if lowered == "gemini":
        return GeminiBackend()
    raise RuntimeError(f"unknown EMBEDDING_PROVIDER: {provider}")


class EmbeddingClient:
    def __init__(self, provider: str | None = None) -> None:
        self._backend = _backend_for(provider or settings.embedding_provider)
        self._batch_size = max(1, settings.embed_batch_size)
        self._max_retries = 5

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for offset in range(0, len(texts), self._batch_size):
            batch = texts[offset : offset + self._batch_size]
            vectors.extend(await self._embed(batch, "document"))
        return vectors

    async def embed_query(self, text: str) -> list[float]:
        return (await self._embed([text], "query"))[0]

    async def _embed(self, batch: list[str], mode: str) -> list[list[float]]:
        delay = 1.0
        last_error: Exception | None = None
        for attempt in range(1, self._max_retries + 1):
            try:
                return await self._backend.embed_batch(batch, mode)
            except QuotaExhaustedError:
                raise
            except Exception as error:
                last_error = error
                message = str(error)
                lowered = message.lower()
                if (
                    "resource_exhausted" in lowered
                    or "ratelimiterror" in lowered
                    or "rate limit" in lowered
                    or "429" in message
                ):
                    raise QuotaExhaustedError(message[:300]) from error
                if attempt < self._max_retries:
                    await asyncio.sleep(delay)
                    delay *= 2
        raise RuntimeError(f"embedding failed after {self._max_retries} attempts") from last_error
