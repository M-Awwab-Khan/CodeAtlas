"""Chapter planning per spec section 8.2: repo shape in, chapter plan out."""

import json
import re
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Chunk, RepoFile, Symbol, SymbolReference
from app.services.docs.churn import refresh_churn
from app.services.docs.importance import rank_files
from app.services.llm import get_chat_model

FRAMEWORK_HINTS = {
    "fastapi": "FastAPI",
    "flask": "Flask",
    "django": "Django",
    "sqlalchemy": "SQLAlchemy",
    "celery": "Celery",
    "react": "React",
    "vue": "Vue",
    "next": "Next.js",
    "svelte": "Svelte",
    "express": "Express",
    "tailwindcss": "Tailwind CSS",
    "vite": "Vite",
}

MAX_FEATURE_CHAPTERS = 10


@dataclass(slots=True)
class PlannedSection:
    slug: str
    title: str
    query: str | None = None
    anchors: list[str] = field(default_factory=list)


@dataclass(slots=True)
class PlannedChapter:
    slug: str
    title: str
    kind: str
    ordering: int
    sections: list[PlannedSection] = field(default_factory=list)


def _slugify(text_value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text_value.lower()).strip("-")
    return slug[:60] or "section"


async def collect_repo_shape(
    db: AsyncSession,
    repo_id,
    full_name: str,
    branch: str = "main",
    tier: str = "free",
) -> dict:
    from app.services.usage import docs_file_cap_for

    file_cap = docs_file_cap_for(tier)
    file_rows = (
        await db.execute(select(RepoFile.path).where(RepoFile.repo_id == repo_id))
    ).scalars()
    paths = sorted(file_rows)

    tree: dict[str, int] = {}
    for path in paths:
        parts = path.split("/")
        top = parts[0] if len(parts) > 1 else "(root)"
        tree[top] = tree.get(top, 0) + 1

    lang_rows = (
        await db.execute(
            select(Chunk.language, func.count(Chunk.id))
            .where(Chunk.repo_id == repo_id, Chunk.retired_at_snapshot.is_(None))
            .group_by(Chunk.language)
            .order_by(func.count(Chunk.id).desc())
        )
    ).all()

    frameworks: set[str] = set()
    manifest_rows = (
        await db.execute(
            select(RepoFile.content, RepoFile.path).where(
                RepoFile.repo_id == repo_id,
                RepoFile.path.in_(("package.json", "pyproject.toml", "go.mod", "Cargo.toml")),
            )
        )
    ).all()
    for content, _path in manifest_rows:
        lowered = content.lower()
        for key, label in FRAMEWORK_HINTS.items():
            if f'"{key}"' in lowered or f'"{key}' in lowered or re.search(rf"\b{key}\b", lowered):
                frameworks.add(label)

    preliminary = await rank_files(db, repo_id, limit=40)
    churn_map = await refresh_churn(db, repo_id, full_name, branch, [f.path for f in preliminary])
    ranked = await rank_files(db, repo_id, limit=file_cap, churn_map=churn_map)
    top_files = [f.path for f in ranked]

    symbol_rows = (
        await db.execute(
            select(Symbol.name, func.count(SymbolReference.id))
            .join(SymbolReference, SymbolReference.symbol_id == Symbol.id)
            .where(Symbol.repo_id == repo_id)
            .group_by(Symbol.name)
            .order_by(func.count(SymbolReference.id).desc())
            .limit(12)
        )
    ).all()

    return {
        "repo": full_name,
        "languages": {lang: count for lang, count in lang_rows},
        "frameworks": sorted(frameworks),
        "tree_top_level": dict(sorted(tree.items(), key=lambda kv: -kv[1])),
        "file_count": len(paths),
        "entry_point_candidates": [
            p
            for p in paths
            if p.split("/")[-1].rsplit(".", 1)[0].lower() in {"main", "app", "index"}
        ][:8],
        "important_files": top_files,
        "top_symbols": [{"name": name, "references": count} for name, count in symbol_rows],
    }


def _default_plan(shape: dict) -> list[PlannedChapter]:
    chapters = [
        PlannedChapter(
            "overview",
            "Overview",
            "overview",
            0,
            [
                PlannedSection(
                    "summary", "Repository summary", query=f"{shape['repo']} purpose architecture"
                )
            ],
        ),
        PlannedChapter(
            "structure",
            "Project structure",
            "structure",
            1,
            [
                PlannedSection(
                    "layout",
                    "Directory layout and modules",
                    query="directory structure module organization",
                )
            ],
        ),
    ]
    for index, path in enumerate(shape["important_files"]):
        chapters.append(
            PlannedChapter(
                f"files-{index}",
                f"Key file: {path}",
                "file_reference",
                2 + index,
                [PlannedSection(_slugify(path), path, query=path, anchors=[path])],
            )
        )
    chapters.append(
        PlannedChapter(
            "onboarding",
            "Getting started",
            "onboarding",
            3 + len(chapters),
            [PlannedSection("reading-order", "Suggested reading order", query="entry point setup")],
        )
    )
    return chapters


PLANNER_PROMPT = """You are planning documentation chapters for a repository.

Repository shape:
{shape_json}

Return ONLY valid JSON (no markdown fences):
{{"chapters": [
  {{"slug": "...", "title": "...",
    "kind": "overview|structure|feature|file_reference|onboarding",
    "sections": [{{"slug": "...", "title": "...",
                  "query": "retrieval query", "anchors": ["path"]}}]}}
]}}

Rules:
- First chapter MUST be kind=overview titled Overview; second MUST be kind=structure.
- Last chapter MUST be kind=onboarding.
- At most {max_features} feature chapters; each needs concrete evidence from
  the shape (a directory, framework, or important files).
- Each section's query is what a code search engine should receive to find evidence.
- Section slugs lowercase-kebab, unique within their chapter."""


async def plan_chapters(
    db: AsyncSession, repo_id, full_name: str, branch: str = "main", tier: str = "free"
) -> list[PlannedChapter]:
    shape = await collect_repo_shape(db, repo_id, full_name, branch=branch, tier=tier)

    try:
        llm = get_chat_model().bind(temperature=0.2)
        response = await llm.ainvoke(
            PLANNER_PROMPT.format(
                shape_json=json.dumps(shape, indent=1),
                max_features=MAX_FEATURE_CHAPTERS,
            )
        )
        raw = (response.content or "").strip()
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
        parsed = json.loads(raw)
        chapters = _validate_plan(parsed["chapters"])
        if chapters:
            return chapters
    except Exception:
        pass

    return _default_plan(shape)


def _validate_plan(raw_chapters: list[dict]) -> list[PlannedChapter]:
    chapters: list[PlannedChapter] = []
    seen_slugs: set[str] = set()

    for ordering, raw in enumerate(raw_chapters):
        kind = raw.get("kind", "")
        if kind not in ("overview", "structure", "feature", "file_reference", "onboarding"):
            continue
        if (
            kind == "feature"
            and sum(1 for c in chapters if c.kind == "feature") >= MAX_FEATURE_CHAPTERS
        ):
            continue

        slug = _slugify(str(raw.get("slug", raw.get("title", kind))))
        while slug in seen_slugs:
            slug += "-x"
        seen_slugs.add(slug)

        planned_sections: list[PlannedSection] = []
        section_slugs: set[str] = set()
        for raw_section in raw.get("sections", []):
            s_slug = _slugify(str(raw_section.get("slug", raw_section.get("title", ""))))
            if not s_slug or s_slug in section_slugs:
                continue
            section_slugs.add(s_slug)
            anchors = [str(a) for a in raw_section.get("anchors", [])][:5]
            planned_sections.append(
                PlannedSection(
                    slug=s_slug,
                    title=str(raw_section.get("title", s_slug))[:120],
                    query=(str(raw_section.get("query")) or None)
                    if raw_section.get("query")
                    else None,
                    anchors=anchors,
                )
            )
        if not planned_sections:
            continue

        chapters.append(
            PlannedChapter(
                slug=slug,
                title=str(raw.get("title", slug))[:120],
                kind=kind,
                ordering=ordering,
                sections=planned_sections,
            )
        )

    has_overview = any(c.kind == "overview" for c in chapters)
    has_structure = any(c.kind == "structure" for c in chapters)
    if not (has_overview and has_structure):
        return []
    return chapters
