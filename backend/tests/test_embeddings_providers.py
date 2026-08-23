"""Unit tests for the embedding provider facade (no network)."""

import pytest

from app.services.embeddings import (
    EmbeddingClient,
    QuotaExhaustedError,
    _backend_for,
)


def test_unknown_provider_raises():
    with pytest.raises(RuntimeError, match="unknown EMBEDDING_PROVIDER"):
        _backend_for("ollama")


def test_azure_backend_requires_credentials(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "azure_openai_endpoint", "", raising=False)
    monkeypatch.setattr(settings, "azure_openai_api_key", "", raising=False)
    with pytest.raises(RuntimeError, match="AZURE_OPENAI_ENDPOINT"):
        _backend_for("azure")


class FlakyBackend:
    def __init__(self, failures: int = 2) -> None:
        self.failures = failures
        self.calls = 0

    async def embed_batch(self, texts: list[str], mode: str) -> list[list[float]]:
        self.calls += 1
        if self.calls <= self.failures:
            raise ConnectionError("transient network blip")
        return [[float(len(t))] for t in texts]


class QuotaBackend:
    async def embed_batch(self, texts: list[str], mode: str) -> list[list[float]]:
        raise RuntimeError("Error code: 429 - Rate limit reached")


async def _collect(client: EmbeddingClient, backend) -> list[list[float]]:
    client._backend = backend
    client._max_retries = 4
    return await client.embed_documents(["alpha", "beta"])


def test_transient_failures_are_retried(monkeypatch):
    monkeypatch.setattr(
        "app.services.embeddings.asyncio.sleep", _noop_sleep, raising=False
    )
    vectors = asyncio_run(_collect(EmbeddingClient("gemini"), FlakyBackend(failures=2)))
    assert vectors == [[5.0], [4.0]]


async def _noop_sleep(_seconds: float) -> None:
    return None


def test_quota_exhaustion_fails_fast(monkeypatch):
    monkeypatch.setattr(
        "app.services.embeddings.asyncio.sleep", _noop_sleep, raising=False
    )
    with pytest.raises(QuotaExhaustedError):
        asyncio_run(_collect(EmbeddingClient("gemini"), QuotaBackend()))


def asyncio_run(coro):
    import asyncio

    return asyncio.run(coro)
