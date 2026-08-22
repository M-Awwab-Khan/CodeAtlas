"""File importance ranking per spec section 8.3."""

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Chunk

ENTRY_POINT_NAMES = {"main", "app", "index", "__init__", "server", "cli", "manage"}

ENTRY_POINT_SUFFIXES = ("main.py", "app.py", "main.ts", "main.go", "index.ts", "mod.rs")

WEIGHT_INBOUND = 0.45
WEIGHT_EXPORTED = 0.25
WEIGHT_ENTRY = 0.20


@dataclass(slots=True)
class FileScore:
    path: str
    score: float
    exported_symbols: int
    is_entry_point: bool


async def rank_files(db: AsyncSession, repo_id, limit: int = 30) -> list[FileScore]:
    rows = (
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

    entries: list[FileScore] = []
    for file_path, exported in rows:
        parts = file_path.split("/")
        stem = parts[-1].rsplit(".", 1)[0].lower()
        is_entry = stem in ENTRY_POINT_NAMES or file_path.endswith(ENTRY_POINT_SUFFIXES)
        entries.append(
            FileScore(path=file_path, score=0.0, exported_symbols=exported, is_entry_point=is_entry)
        )

    if not entries:
        return []

    max_exported = max(e.exported_symbols for e in entries) or 1
    for e in entries:
        e.score = WEIGHT_EXPORTED * (e.exported_symbols / max_exported) + WEIGHT_ENTRY * (
            1.0 if e.is_entry_point else 0.0
        )

    entries.sort(key=lambda e: (-e.score, e.path))
    return entries[:limit]
