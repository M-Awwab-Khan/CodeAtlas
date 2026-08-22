"""File selection per spec section 5.2: deterministic, streaming-safe."""

import hashlib
import os
import posixpath
import tarfile
from dataclasses import dataclass
from pathlib import PurePosixPath

import pathspec

VENDORED_DIRS = {
    "node_modules",
    "vendor",
    ".git",
    "__pycache__",
    "dist",
    "build",
    ".next",
    "target",
    ".venv",
}

LOCKFILE_NAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "Pipfile.lock",
    "Cargo.lock",
    "composer.lock",
    "Gemfile.lock",
    "uv.lock",
}

MINIFIED_EXTENSIONS = {".min.js", ".min.css", ".bundle.js"}

GITIGNORE_NAME = ".gitignore"
CODEATLAS_IGNORE_NAME = ".codeatlasignore"


@dataclass(frozen=True, slots=True)
class SelectedFile:
    path: str
    content: str
    content_sha256: str
    byte_size: int
    line_count: int


def _is_binary(raw: bytes) -> bool:
    probe = raw[:8192]
    if b"\x00" in probe:
        return True
    try:
        probe.decode("utf-8")
    except UnicodeDecodeError:
        return True
    return False


def _is_minified(path: str, raw: bytes) -> bool:
    name = posixpath.basename(path).lower()
    if any(name.endswith(ext) for ext in MINIFIED_EXTENSIONS):
        return True
    lines = raw.splitlines()
    if len(lines) > 20 and lines:
        mean_line_length = sum(len(line) for line in lines) / len(lines)
        return mean_line_length > 300
    return False


class FileSelector:
    def __init__(self, max_file_bytes: int) -> None:
        self.max_file_bytes = max_file_bytes

    def select(self, root: str, files: list[str]) -> list[SelectedFile]:
        ignore_spec = self._build_ignore_spec(root, files)
        selected: list[SelectedFile] = []
        for rel_path in sorted(files):
            if not self._passes_path_rules(rel_path):
                continue
            if ignore_spec is not None and ignore_spec.match_file(rel_path):
                continue
            file_path = os.path.join(root, rel_path)
            with open(file_path, "rb") as fh:
                raw = fh.read()
            if len(raw) > self.max_file_bytes or _is_binary(raw) or _is_minified(rel_path, raw):
                continue
            text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
            digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
            line_count = text.count("\n") + (0 if text.endswith("\n") or not text else 1)
            if not text:
                line_count = 0
            elif text.endswith("\n"):
                line_count = text.count("\n")
            selected.append(
                SelectedFile(
                    path=rel_path,
                    content=text,
                    content_sha256=digest,
                    byte_size=len(raw),
                    line_count=line_count,
                )
            )
        return selected

    def _build_ignore_spec(self, root: str, files: list[str]) -> pathspec.PathSpec | None:
        patterns: list[str] = []
        for candidate in (CODEATLAS_IGNORE_NAME, GITIGNORE_NAME):
            rel_ignores = [f for f in files if PurePosixPath(f).name == candidate]
            for ignore_file in sorted(rel_ignores):
                base_dir = posixpath.dirname(ignore_file)
                with open(os.path.join(root, ignore_file), encoding="utf-8") as fh:
                    for line in fh:
                        stripped = line.rstrip("\n")
                        if not stripped or stripped.startswith("#"):
                            continue
                        negated = stripped.startswith("!")
                        pattern_body = stripped.lstrip("!")
                        if base_dir:
                            pattern_body = posixpath.join(base_dir, pattern_body)
                        patterns.append(("!" if negated else "") + pattern_body)
        if not patterns:
            return None
        return pathspec.GitIgnoreSpec.from_lines(patterns)

    def _passes_path_rules(self, rel_path: str) -> bool:
        parts = PurePosixPath(rel_path).parts
        if any(part in VENDORED_DIRS for part in parts):
            return False
        name = parts[-1]
        return name not in LOCKFILE_NAMES


def extract_tarball(tarball_path: str, destination: str) -> tuple[str, list[str]]:
    with tarfile.open(tarball_path, "r:gz") as tar:
        members = tar.getmembers()
        root_members = [m.name.split("/")[0] for m in members if m.name.strip("/")]
        prefix = os.path.commonprefix([p for p in root_members if p])
        tar.extractall(destination, filter="data")

    extracted_root = os.path.join(destination, prefix) if prefix else destination
    relative_files: list[str] = []
    for dirpath, dirnames, filenames in os.walk(extracted_root):
        dirnames[:] = [d for d in dirnames if d not in VENDORED_DIRS]
        for filename in filenames:
            full = os.path.join(dirpath, filename)
            rel = os.path.relpath(full, extracted_root).replace(os.sep, "/")
            relative_files.append(rel)
    return extracted_root, sorted(relative_files)
