"""Churn counts for section 8.3: commits touching a file within the last
~100 repo commits, fetched from the GitHub API and cached in
repo_files.churn_count. Best-effort — failures leave the cached value
(or zero) and the churn term drops out of the score."""

import asyncio

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import RepoFile

MAX_FILES_PROBED = 40
PER_PAGE = 100


async def refresh_churn(
    db: AsyncSession,
    repo_id,
    full_name: str,
    branch: str,
    candidate_paths: list[str],
    client: httpx.AsyncClient | None = None,
) -> dict[str, int]:
    """Fetch commit counts for the top candidates concurrently and persist.
    Returns {path: count} for every path probed (0 when unknown)."""
    targets = candidate_paths[:MAX_FILES_PROBED]
    owned = client is None
    http = client or httpx.AsyncClient(timeout=15)

    async def count_for(path: str) -> tuple[str, int]:
        try:
            response = await http.get(
                f"https://api.github.com/repos/{full_name}/commits",
                params={"path": path, "sha": branch, "per_page": PER_PAGE},
                headers={"Accept": "application/vnd.github+json"},
            )
            if response.status_code != 200:
                return path, 0
            return path, len(response.json())
        except Exception:
            return path, 0

    try:
        results = await asyncio.gather(*(count_for(p) for p in targets))
    finally:
        if owned:
            await http.aclose()

    counts = dict(results)

    rows = (
        await db.execute(
            select(RepoFile).where(RepoFile.repo_id == repo_id, RepoFile.path.in_(targets))
        )
    ).scalars()
    for row in rows:
        row.churn_count = counts.get(row.path, 0)
    await db.commit()

    return counts
