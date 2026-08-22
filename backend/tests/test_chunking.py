import hashlib

import pytest

from app.services.chunking.engine import (
    ChunkAssembler,
    compute_chunk_key,
    content_hash,
    normalize_text,
)
from app.services.ingestion.walker import FileSelector

REPO_ID = "11111111-1111-1111-1111-111111111111"


SAMPLE_PY = '''import os
from typing import Any


CONSTANT = "top"


def small() -> str:
    value = "tiny"
    return value


class Greeter:
    """Docstring for greeter."""

    prefix = "hello"

    def greet(self, name: str) -> str:
        rendered = f"{self.prefix}, {name}!"
        return rendered
    def shout(self, name: str) -> str:
        loud = self.greet(name).upper()
        return loud
'''


def _assemble(path: str, text: str) -> list:
    return ChunkAssembler(REPO_ID, "acme/api").assemble(path, text)


def test_normalize_strips_trailing_whitespace_and_unifies_endings():
    assert normalize_text("a  \r\nb\t\r\nc") == "a\nb\nc"


def test_content_hash_is_sha256_of_normalized_text():
    assert content_hash("x\ny") == hashlib.sha256(b"x\ny").hexdigest()


def test_chunk_key_binds_repo_path_symbol_type():
    a = compute_chunk_key(REPO_ID, "src/a.ts", "foo", "function")
    b = compute_chunk_key("22222222-2222-2222-2222-222222222222", "src/a.ts", "foo", "function")
    c = compute_chunk_key(REPO_ID, "src/b.ts", "foo", "function")
    d = compute_chunk_key(REPO_ID, "src/a.ts", "bar", "function")
    e = compute_chunk_key(REPO_ID, "src/a.ts", "foo", "module")
    assert len({a, b, c, d, e}) == 5


def test_python_definitions_extracted_with_dotted_paths():
    chunks = {c.symbol_path: c for c in _assemble("pkg/mod.py", SAMPLE_PY)}
    assert "small" in chunks
    assert "Greeter.greet" in chunks
    assert "Greeter.shout" in chunks
    assert any(k.startswith("__module__#") for k in chunks)

    greet = chunks["Greeter.greet"]
    assert greet.chunk_type == "method"
    assert "rendered" in greet.content


def test_class_chunk_does_not_overlap_method_chunks():
    chunks = _assemble("pkg/mod.py", SAMPLE_PY)
    spans = sorted((c.start_line, c.end_line) for c in chunks if c.symbol_path != "__module__#0")
    for (_, prev_end), (next_start, _) in zip(spans, spans[1:], strict=False):
        assert next_start > prev_end


def test_identity_pure_across_runs():
    first = [(c.chunk_key, c.content_hash) for c in _assemble("pkg/mod.py", SAMPLE_PY)]
    second = [(c.chunk_key, c.content_hash) for c in _assemble("pkg/mod.py", SAMPLE_PY)]
    assert first == second


def test_body_change_keeps_key_but_changes_hash():
    original = [c for c in _assemble("pkg/mod.py", SAMPLE_PY) if c.symbol_path == "Greeter.greet"]
    mutated_source = SAMPLE_PY.replace('f"{self.prefix}, {name}!"', 'f"{self.prefix} {name}."')
    mutated = [
        c for c in _assemble("pkg/mod.py", mutated_source) if c.symbol_path == "Greeter.greet"
    ]
    assert original and mutated
    assert original[0].chunk_key == mutated[0].chunk_key
    assert original[0].content_hash != mutated[0].content_hash

def test_oversized_function_splits_with_signature_header():
    filler = "\n".join(
        f"    x{i} = {i}  # padding line to blow the token budget" for i in range(400)
    )
    source = f"def big():\n{filler}\n"
    chunks = [c for c in _assemble("pkg/big.py", source) if c.chunk_type == "function"]
    assert len(chunks) >= 2
    assert all(c.content.startswith("def big():") for c in chunks)
    keys = [c.chunk_key for c in chunks]
    assert len(set(keys)) == len(keys)


def test_syntax_error_degrades_to_single_module_chunk():
    broken = "def oops(:\n    pass\n"
    chunks = _assemble("pkg/broken.py", broken)
    assert len(chunks) == 1
    assert chunks[0].chunk_type == "module"
    assert "oops" in chunks[0].content


def test_unknown_language_whole_file_module():
    text = "# config\nsetting = true\nother = 2\n\n"
    chunks = _assemble("config/settings.toml", text)
    assert len(chunks) == 1
    assert chunks[0].chunk_type == "module"
    assert chunks[0].language == "text"


def test_embed_text_carries_context_header():
    chunks = _assemble("pkg/mod.py", SAMPLE_PY)
    greet = next(c for c in chunks if c.symbol_path == "Greeter.greet")
    header, _, body = greet.embed_text.partition("\n---\n")
    assert "repo: acme/api" in header
    assert "file: pkg/mod.py" in header
    assert "lang: python" in header
    assert "symbol: Greeter.greet" in header
    assert body.startswith(greet.content[:20])


def test_walker_selection_deterministic_and_filtered(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "src" / "app.py").write_text("print('hi')\nprint('there')\n")
    (tmp_path / "src" / "keep.txt").write_text("keep me\n")
    (tmp_path / "node_modules" / "lib.js").write_text("var x=1;\n" * 50)
    (tmp_path / "poetry.lock").write_text("[[package]]\n")
    (tmp_path / "big.bin").write_bytes(bytes(range(256)) * 2000)
    (tmp_path / ".gitignore").write_text("secret*\n")
    (tmp_path / "secret_key.txt").write_text("do not index\n")

    selector = FileSelector(max_file_bytes=400 * 1024)
    files_arg = [
        str(p.relative_to(tmp_path)).replace("\\", "/")
        for p in tmp_path.rglob("*")
        if p.is_file()
    ]
    first = selector.select(str(tmp_path), sorted(files_arg))
    second = selector.select(str(tmp_path), sorted(files_arg))

    paths = [f.path for f in first]
    assert paths == [f.path for f in second]
    assert "src/app.py" in paths
    assert "src/keep.txt" in paths
    assert "node_modules/lib.js" not in paths
    assert "poetry.lock" not in paths
    assert "secret_key.txt" not in paths
    assert "big.bin" not in paths
    assert True


@pytest.mark.parametrize(
    ("raw", "expected_binary"),
    [
        (b"plain text", False),
        (b"\x00\x01\x02binary", True),
        ("\u00e9\u00e8 caf\u00e9".encode(), False),
    ],
)
def test_binary_detection(raw: bytes, expected_binary: bool):
    from app.services.ingestion.walker import _is_binary

    assert _is_binary(raw) is expected_binary
