"""Tree-sitter parser access per language."""

from dataclasses import dataclass

from tree_sitter import Language, Parser
from tree_sitter_language_pack import get_parser

LANGUAGE_BY_SUFFIX = {
    ".py": "python",
    ".pyi": "python",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".mts": "typescript",
    ".cts": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".go": "go",
}

PARSERS: dict[str, Parser] = {}


@dataclass(frozen=True, slots=True)
class LanguageSpec:
    name: str
    line_comment_prefixes: tuple[str, ...]
    block_open: str | None


SPECS: dict[str, LanguageSpec] = {
    "python": LanguageSpec("python", ("#",), None),
    "typescript": LanguageSpec("typescript", ("//",), "/*"),
    "tsx": LanguageSpec("tsx", ("//",), "/*"),
    "javascript": LanguageSpec("javascript", ("//",), "/*"),
    "go": LanguageSpec("go", ("//",), "/*"),
}


def detect_language(path: str) -> str | None:
    dot = path.rfind(".")
    if dot == -1:
        return None
    suffix = path[dot:].lower()
    return LANGUAGE_BY_SUFFIX.get(suffix)


def get_language(name: str) -> LanguageSpec:
    return SPECS[name]


def get_ts_language(name: str) -> Language:
    return get_parser(name).language


def parser_for(language: str) -> Parser:
    if language not in PARSERS:
        PARSERS[language] = get_parser(language)
    return PARSERS[language]
