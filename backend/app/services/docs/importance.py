"""File importance ranking per spec section 8.3:

importance = 0.45 * normalised_inbound_reference_count
           + 0.25 * normalised_exported_symbol_count
           + 0.20 * entry_point_bonus
           + 0.10 * normalised_churn_over_last_100_commits

Churn is supplied by the caller (GitHub commits API, cached in
repo_files.churn_count); a missing value simply drops that term.
"""

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Chunk, RepoFile, Symbol, SymbolReference

ENTRY_POINT_NAMES = {"main", "app", "index", "__init__", "server", "cli", "manage"}

ENTRY_POINT_SUFFIXES = ("main.py", "app.py", "main.ts", "main.go", "index.ts", "mod.rs")

WEIGHT_INBOUND = 0.45
WEIGHT_EXPORTED = 0.25
WEIGHT_ENTRY = 0.20
WEIGHT_CHURN = 0.10
CHURN_WINDOW = 100


@dataclass(slots=True)
class FileScore:
    path: str
    score: float
    exported_symbols: int
    is_entry_point: bool
    inbound_references: int = 0
    churn: int | None = None


def compute_scores(
    entries: list[FileScore], churn_map: dict[str, int] | None = None
) -> None:
    """Pure scoring pass so the weights are unit-testable without a database."""
    churn_map = churn_map or {}
    max_exported = max((e.exported_symbols for e in entries), default=0) or 1
    max_inbound = max((e.inbound_references for e in entries), default=0) or 1

    for entry in entries:
        entry.churn = churn_map.get(entry.path)
        churn_component = (
            WEIGHT_CHURN * (min(entry.churn, CHURN_WINDOW) / CHURN_WINDOW)
            if entry.churn is not None
            else 0.0
        )
        entry.score = (
            WEIGHT_INBOUND * (entry.inbound_references / max_inbound)
            + WEIGHT_EXPORTED * (entry.exported_symbols / max_exported)
            + WEIGHT_ENTRY * (1.0 if entry.is_entry_point else 0.0)
            + churn_component
        )

    entries.sort(key=lambda e: (-e.score, e.path))


async def rank_files(
    db: AsyncSession,
    repo_id,
    limit: int = 30,
    churn_map: dict[str, int] | None = None,
) -> list[FileScore]:
    exported_rows = (
        await db.execute(
            select(Symbol.file_path, func.count(Symbol.id))
            .where(
                Symbol.repo_id == repo_id,
                Symbol.is_exported.is_(True),
            )
            .group_by(Symbol.file_path)
        )
    ).all()
    inbound_rows = (
        await db.execute(
            select(Symbol.file_path, func.count(SymbolReference.id))
            .join(SymbolReference, SymbolReference.symbol_id == Symbol.id)
            .where(Symbol.repo_id == repo_id)
            .group_by(Symbol.file_path)
        )
    ).all()

    # Fallback for repos whose grammars produced no symbols (docs-only etc.):
    # approximate exported counts from chunk symbol paths.
    if not exported_rows:
        exported_rows = (
            await db.execute(
                select(
                    Chunk.file_path,
                    func.count(Chunk.id).label("exported"),
                )
                .where(
                    Chunk.repo_id == repo_id,
                    Chunk.retired_at_snapshot.is_(None),
                    Chunk.symbol_path.is_not(None),
                    ~Chunk.symbol_path.like("%#__module__%"),
                    Chunk.chunk_type.in_(("function", "class", "method", "constant")),
                )
                .group_by(Chunk.file_path)
            )
        ).all()

    inbound_by_file = {path: count for path, count in inbound_rows}

    entries: dict[str, FileScore] = {}
    for file_path, exported in exported_rows:
        parts = file_path.split("/")
        stem = parts[-1].rsplit(".", 1)[0].lower()
        is_entry = stem in ENTRY_POINT_NAMES or file_path.endswith(ENTRY_POINT_SUFFIXES)
        entries[file_path] = FileScore(
            path=file_path,
            score=0.0,
            exported_symbols=exported,
            is_entry_point=is_entry,
            inbound_references=inbound_by_file.get(file_path, 0),
        )
    for path, count in inbound_by_file.items():
        if path not in entries:
            parts = path.split("/")
            stem = parts[-1].rsplit(".", 1)[0].lower()
            entries[path] = FileScore(
                path=path,
                score=0.0,
                exported_symbols=0,
                is_entry_point=stem in ENTRY_POINT_NAMES
                or path.endswith(ENTRY_POINT_SUFFIXES),
                inbound_references=count,
            )

    if not entries:
        return []

    ranked = list(entries.values())
    compute_scores(ranked, churn_map)
    return ranked[:limit]


async def cached_churn(db: AsyncSession, repo_id) -> dict[str, int]:
    rows = (
        await db.execute(
            select(RepoFile.path, RepoFile.churn_count).where(
                RepoFile.repo_id == repo_id, RepoFile.churn_count > 0
            )
        )
    ).all()
    return {path: count for path, count in rows}
