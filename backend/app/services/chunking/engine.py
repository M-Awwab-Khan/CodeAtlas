"""Chunk assembly: stable identity (spec section 3.2), boundary rules (section 6.2),
and embed text construction (section 6.3). Pure functions of file bytes."""

import hashlib
from dataclasses import dataclass

from app.services.chunking.grammars import SPECS, detect_language
from app.services.chunking.regions import (
    Region,
    RegionExtractor,
    child_statement_spans,
    module_imports,
)

CHARS_PER_TOKEN = 4
DEFAULT_MAX_TOKENS = 1200
MIN_LINES = 3
SOFT_TYPES = {"constant"}

MODULE_PREFIX = "__module__#"


def normalize_text(text: str) -> str:
    return "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").split("\n")).rstrip("\n")


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // CHARS_PER_TOKEN)


def content_hash(normalized: str) -> str:
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def compute_chunk_key(
    repo_id: str, file_path: str, symbol_path: str | None, chunk_type: str
) -> str:
    raw = f"{repo_id}\x1f{file_path}\x1f{symbol_path or ''}\x1f{chunk_type}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def build_embed_header(
    full_name: str,
    file_path: str,
    language: str,
    chunk_type: str,
    symbol_path: str | None,
    exports: list[str],
    imports: list[str],
) -> str:
    return "\n".join(
        [
            f"repo: {full_name}",
            f"file: {file_path}",
            f"lang: {language}",
            f"kind: {chunk_type}",
            f"symbol: {symbol_path or ''}",
            f"exports: {', '.join(exports)}",
            f"imports: {', '.join(imports)}",
        ]
    )


@dataclass(slots=True)
class ChunkDraft:
    chunk_key: str
    content_hash: str
    file_path: str
    language: str
    chunk_type: str
    symbol_path: str | None
    start_line: int
    end_line: int
    content: str
    embed_text: str


class ChunkAssembler:
    def __init__(self, repo_id: str, full_name: str, max_tokens: int = DEFAULT_MAX_TOKENS) -> None:
        self.repo_id = repo_id
        self.full_name = full_name
        self.max_tokens = max_tokens

    def assemble(self, path: str, content: str) -> list[ChunkDraft]:
        language = detect_language(path)
        normalized = normalize_text(content)
        if not normalized.strip():
            return []

        if language is None or language not in SPECS:
            return self._module_parts(path, language or "text", normalized.split("\n"))

        try:
            parse_failed = RegionExtractor.has_parse_errors(language, content.encode("utf-8"))
            if not parse_failed:
                regions = RegionExtractor().extract(language, content.encode("utf-8"))
        except Exception:
            parse_failed = True
            regions = []

        if parse_failed or not [r for r in regions if r.kind != "method"]:
            return self._module_parts(path, language, normalized.split("\n"))

        lines = normalized.split("\n")
        prepared = self._prepare_regions(regions, lines)

        drafts: list[ChunkDraft] = []
        module_ordinal = 0
        first_start = prepared[0].start_line if prepared else len(lines) + 1
        if first_start > 1:
            head_end = min(first_start - 1, len(lines))
            head = self._one_module(path, language, lines, 1, head_end, module_ordinal)
            if head:
                drafts.append(head)
                module_ordinal += 1

        for region in prepared:
            drafts.extend(
                self._region_drafts(path, language, lines, region, content.encode("utf-8"))
            )

        if prepared and prepared[-1].end_line < len(lines):
            tail = self._one_module(
                path, language, lines, prepared[-1].end_line + 1, len(lines), 99
            )
            if tail:
                drafts.append(tail)

        return [
            d
            for d in drafts
            if (d.end_line - d.start_line + 1) >= MIN_LINES or d.chunk_type in SOFT_TYPES
        ]

    def _prepare_regions(self, regions: list[Region], lines: list[str]) -> list[Region]:
        comment_prefixes = None
        prepared: list[Region] = []
        occupied_until = 0
        for region in sorted(regions, key=lambda r: r.start_line):
            start, end = region.start_line, region.end_line
            if comment_prefixes is None:
                spec = next(iter(SPECS.values()))
                comment_prefixes = spec.line_comment_prefixes

            if region.kind != "method":
                start = self._attach_leading_comments(comment_prefixes, lines, start)

            if region.kind == "class":
                first_child = min(
                    (
                        r.start_line
                        for r in regions
                        if r is not region
                        and r.symbol_path.startswith(region.symbol_path + ".")
                        and r.start_line > region.start_line
                    ),
                    default=end + 1,
                )
                end = min(end, first_child - 1)

            if start <= occupied_until or end < start or end > len(lines):
                continue
            occupied_until = end
            prepared.append(
                Region(
                    kind=region.kind,
                    name=region.name,
                    symbol_path=region.symbol_path,
                    start_line=start,
                    end_line=end,
                    exported=region.exported,
                    signature_end_line=min(region.signature_end_line, end),
                )
            )
        return prepared

    def _attach_leading_comments(
        self, prefixes: tuple[str, ...], lines: list[str], start_line: int
    ) -> int:
        idx = start_line - 2
        attached: list[int] = []
        while idx >= 0:
            stripped = lines[idx].strip()
            if stripped.startswith(prefixes) or (
                stripped.endswith("*/") or stripped.startswith("/*")
            ):
                attached.append(idx)
                idx -= 1
            else:
                break
        return (min(attached) + 1) if attached else start_line

    def _region_drafts(
        self,
        path: str,
        language: str,
        lines: list[str],
        region: Region,
        source_bytes: bytes,
    ) -> list[ChunkDraft]:
        chunk_type = "constant" if region.kind == "constant" else region.kind
        body = "\n".join(lines[region.start_line - 1 : region.end_line])
        imports = module_imports(lines, language)

        if estimate_tokens(body) <= self.max_tokens:
            draft = self._draft(
                path=path,
                language=language,
                chunk_type=chunk_type,
                symbol_path=region.symbol_path,
                start_line=region.start_line,
                end_line=min(region.end_line, len(lines)),
                normalized="\n".join(lines[region.start_line - 1 : region.end_line]),
                imports=imports,
            )
            return [draft] if draft else []

        sig_end = min(region.signature_end_line, region.end_line)
        header = "\n".join(lines[region.start_line - 1 : sig_end])
        budget_chars = max(400, self.max_tokens * CHARS_PER_TOKEN - len(header) - 16)

        parts = self._split_on_ast_boundaries(language, source_bytes, lines, region, budget_chars)
        if parts is None:
            parts = _pack_line_windows(lines[sig_end : region.end_line], budget_chars, sig_end + 1)

        drafts: list[ChunkDraft] = []
        cursor = region.start_line
        for index, (part_start, part_end) in enumerate(parts, start=1):
            part_lines = lines[part_start - 1 : part_end]
            merged = normalize_text(f"{header}\n{chr(10).join(part_lines)}")
            if not merged.strip():
                continue
            symbol_path = f"{region.symbol_path}#{index}" if len(parts) > 1 else region.symbol_path
            draft = self._draft(
                path=path,
                language=language,
                chunk_type=chunk_type,
                symbol_path=symbol_path,
                start_line=cursor,
                end_line=cursor + len(part_lines) - 1,
                normalized=merged,
                imports=imports,
            )
            if draft:
                drafts.append(draft)
            cursor += len(part_lines)
        return drafts

    def _split_on_ast_boundaries(
        self,
        language: str,
        source_bytes: bytes,
        lines: list[str],
        region: Region,
        budget_chars: int,
    ) -> list[tuple[int, int]] | None:
        try:
            spans = child_statement_spans(
                language, source_bytes, region.signature_end_line + 1, region.end_line
            )
        except Exception:
            return None
        spans = [(s, e) for s, e in spans if e <= len(lines)]
        if len(spans) < 2:
            return None

        groups: list[tuple[int, int]] = []
        current_start = spans[0][0]
        current_size = 0
        prev_end = spans[0][0] - 1

        for span_start, span_end in spans:
            span_chars = sum(len(lines[i - 1]) + 1 for i in range(span_start, span_end + 1))
            if span_chars > budget_chars:
                if current_size:
                    groups.append((current_start, prev_end))
                    current_start, current_size = span_start, 0
                for inner_start, inner_end in _pack_line_windows(
                    lines[span_start - 1 : span_end], budget_chars, span_start
                )[:-1]:
                    groups.append((inner_start, inner_end))
                current_start, prev_end = _pack_line_windows(
                    lines[span_start - 1 : span_end], budget_chars, span_start
                )[-1]
                current_size = sum(
                    len(lines[i - 1]) + 1 for i in range(current_start, prev_end + 1)
                )
                continue
            if current_size and current_size + span_chars > budget_chars:
                groups.append((current_start, prev_end))
                current_start, current_size = span_start, 0
            current_size += span_chars
            prev_end = span_end
        groups.append((current_start, prev_end))
        return groups

    def _one_module(
        self,
        path: str,
        language: str,
        lines: list[str],
        start: int,
        end: int,
        ordinal: int,
    ) -> ChunkDraft | None:
        end = min(end, len(lines))
        if end < start:
            return None
        window = "\n".join(lines[start - 1 : end])
        if not window.strip():
            return None
        return self._draft(
            path=path,
            language=language,
            chunk_type="module",
            symbol_path=f"{MODULE_PREFIX}{ordinal}",
            start_line=start,
            end_line=end,
            normalized=window,
            imports=module_imports(lines, language),
        )

    def _module_parts(self, path: str, language: str, lines: list[str]) -> list[ChunkDraft]:
        draft = self._draft(
            path=path,
            language=language,
            chunk_type="module",
            symbol_path=f"{MODULE_PREFIX}0",
            start_line=1,
            end_line=len(lines),
            normalized="\n".join(lines),
            imports=[],
        )
        return [draft] if draft else []

    def _draft(
        self,
        path: str,
        language: str,
        chunk_type: str,
        symbol_path: str | None,
        start_line: int,
        end_line: int,
        normalized: str,
        imports: list[str],
    ) -> ChunkDraft | None:
        normalized = normalize_text(normalized)
        if not normalized.strip() or end_line < start_line:
            return None
        header = build_embed_header(
            full_name=self.full_name,
            file_path=path,
            language=language,
            chunk_type=chunk_type,
            symbol_path=symbol_path,
            exports=[],
            imports=imports,
        )
        budget = self.max_tokens * CHARS_PER_TOKEN
        embed_content = (
            normalized if len(header) + len(normalized) <= budget else normalized[:budget]
        )
        return ChunkDraft(
            chunk_key=compute_chunk_key(self.repo_id, path, symbol_path, chunk_type),
            content_hash=content_hash(normalized),
            file_path=path,
            language=language,
            chunk_type=chunk_type,
            symbol_path=symbol_path,
            start_line=start_line,
            end_line=end_line,
            content=normalized,
            embed_text=f"{header}\n---\n{embed_content}",
        )


def _pack_line_windows(
    lines: list[str], budget_chars: int, first_line_number: int = 1
) -> list[tuple[int, int]]:
    """Contiguous line windows within budget. Returns absolute 1-based (start, end) spans."""
    windows: list[tuple[int, int]] = []
    current_start = first_line_number
    current_size = 0
    for offset, line in enumerate(lines, start=first_line_number):
        line_len = len(line) + 1
        if current_size and current_size + line_len > budget_chars:
            windows.append((current_start, offset - 1))
            current_start = offset
            current_size = 0
        current_size += line_len
    if lines:
        windows.append((current_start, first_line_number + len(lines) - 1))
    return windows
