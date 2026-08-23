"""Benchmark support: deterministic fake embeddings and a local GitHub
transport so the retrieval harness runs offline and reproducibly (spec
sections 10.4, 13.2)."""

import hashlib
import math
import re
import tarfile

TOKEN_RE = re.compile(r"[a-z0-9]+")


def _token_vector(token: str, dims: int) -> list[float]:
    vector = [0.0] * dims
    digest = hashlib.sha256(token.encode()).digest()
    bucket = int.from_bytes(digest[:4], "big") % dims
    sign = 1.0 if digest[4] % 2 == 0 else -1.0
    vector[bucket] = sign
    # second hash softens collisions
    bucket2 = int.from_bytes(digest[5:9], "big") % dims
    sign2 = 1.0 if digest[9] % 2 == 0 else -1.0
    vector[bucket2] += sign2 * 0.5
    return vector


def text_to_vector(text: str, dims: int) -> list[float]:
    vector = [0.0] * dims
    tokens = TOKEN_RE.findall(text.lower())
    if not tokens:
        return vector
    for token in tokens:
        tv = _token_vector(token, dims)
        for i, value in enumerate(tv):
            vector[i] += value
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / norm for v in vector]


class FakeEmbeddingClient:
    """Drop-in for EmbeddingClient with deterministic hash-based vectors.
    Shared vocabulary between a question and a file's identifiers produces
    genuine cosine signal, exercising the dense path without network."""

    def __init__(self) -> None:
        from app.core.config import settings

        self.dims = settings.embedding_dimensions

    async def embed_query(self, text: str) -> list[float]:
        return text_to_vector(text, self.dims)

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [text_to_vector(t, self.dims) for t in texts]


def tree_sha(root: str) -> str:
    """Deterministic commit-sha stand-in: hash over sorted file contents."""
    import os

    hasher = hashlib.sha256()
    for current, _dirs, files in sorted(os.walk(root)):
        for name in sorted(files):
            full = os.path.join(current, name)
            rel = os.path.relpath(full, root)
            with open(full, "rb") as handle:
                hasher.update(rel.encode())
                hasher.update(handle.read())
    return hasher.hexdigest()


def make_tarball(source_dir: str, output_path: str) -> None:
    with tarfile.open(output_path, "w:gz") as tar:
        tar.add(source_dir, arcname=".")


class FakeGitHubRepo:
    """Serves fetch_head_sha / download_tarball from a mutable local copy,
    simulating commits as the test mutates files."""

    def __init__(self, source_dir: str, work_dir: str) -> None:
        import shutil

        self.dir = work_dir
        shutil.copytree(source_dir, work_dir)
        self.sha = tree_sha(work_dir)

    def commit(self) -> str:
        self.sha = tree_sha(self.dir)
        return self.sha

    def write_file(self, rel_path: str, content: str) -> None:
        import os

        full = os.path.join(self.dir, rel_path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as handle:
            handle.write(content)
        self.commit()

    def delete_file(self, rel_path: str) -> None:
        import os

        os.remove(os.path.join(self.dir, rel_path))
        self.commit()

    def rename_file(self, old: str, new: str, content: str | None = None) -> None:
        import os
        import shutil

        src = os.path.join(self.dir, old)
        dst = os.path.join(self.dir, new)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.move(src, dst)
        if content is not None:
            with open(dst, "w") as handle:
                handle.write(content)
        self.commit()


def install_fake_github(monkeypatch, repo: FakeGitHubRepo) -> None:
    import app.services.indexer as indexer_module

    async def fake_head(client, full_name: str, branch: str) -> str:
        return repo.sha

    async def fake_tarball(client, full_name: str, branch: str, tarball_path) -> None:
        make_tarball(repo.dir, str(tarball_path))

    monkeypatch.setattr(indexer_module, "fetch_head_sha", fake_head)
    monkeypatch.setattr(indexer_module, "download_tarball", fake_tarball)
