"""Cost tiering (spec section 13.2): monthly per-repository ceilings over
embedding batches and regenerated doc sections. When a ceiling is exceeded
the repository transitions to `paused` with a user-visible reason — syncs
MUST NOT silently stop. A new billing period automatically clears the pause."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import Repository, RepoUsage


def current_period() -> str:
    return datetime.now(UTC).strftime("%Y-%m")


def tier_limits(tier: str) -> dict[str, int]:
    if tier == "pro":
        return {
            "embed_batches": settings.pro_monthly_embed_batch_ceiling,
            "doc_sections": settings.pro_doc_section_ceiling,
            "docs_file_cap": settings.pro_docs_file_cap,
            "min_interval_seconds": 0,
        }
    return {
        "embed_batches": settings.free_monthly_embed_batch_ceiling,
        "doc_sections": settings.free_doc_section_ceiling,
        "docs_file_cap": settings.free_docs_file_cap,
        "min_interval_seconds": settings.free_sync_min_interval_seconds,
    }


async def get_or_create_usage(db: AsyncSession, repo_id, period: str | None = None) -> RepoUsage:
    period = period or current_period()
    usage = await db.scalar(
        select(RepoUsage).where(RepoUsage.repo_id == repo_id, RepoUsage.period == period)
    )
    if usage is None:
        usage = RepoUsage(repo_id=repo_id, period=period)
        db.add(usage)
        await db.flush()
    return usage


async def record_usage(db: AsyncSession, repo_id, kind: str, quantity: int = 1) -> None:
    if quantity <= 0:
        return
    usage = await get_or_create_usage(db, repo_id)
    if kind == "embed_batches":
        usage.embed_batches += quantity
    elif kind == "doc_sections":
        usage.doc_sections += quantity
    await db.flush()


def _over_limit_reason(usage: RepoUsage, tier: str) -> str | None:
    limits = tier_limits(tier)
    if usage.embed_batches >= limits["embed_batches"]:
        return (
            f"Monthly embedding budget reached ({usage.embed_batches}/"
            f"{limits['embed_batches']} batches for {usage.period}). "
            "Syncs paused until the next billing period."
        )
    if usage.doc_sections >= limits["doc_sections"]:
        return (
            f"Monthly documentation budget reached ({usage.doc_sections}/"
            f"{limits['doc_sections']} sections for {usage.period}). "
            "Syncs paused until the next billing period."
        )
    return None


async def enforce_budget(db: AsyncSession, repo: Repository) -> bool:
    """Pause the repository when its current-period ceiling is exceeded.
    Returns True if the repo is (or was left) paused."""
    if repo.sync_state == "paused":
        return True
    usage = await get_or_create_usage(db, repo.id)
    reason = _over_limit_reason(usage, repo.tier)
    if reason is not None:
        repo.sync_state = "paused"
        repo.pause_reason = reason
        await db.flush()
        return True
    return False


async def maybe_unpause(db: AsyncSession, repo: Repository) -> bool:
    """Clear a cost pause when the billing period rolled over or usage fell
    under the ceiling. Returns True if the repo is no longer paused."""
    if repo.sync_state != "paused":
        return True
    usage = await get_or_create_usage(db, repo.id)
    reason = _over_limit_reason(usage, repo.tier)
    if reason is None:
        repo.sync_state = "idle"
        repo.pause_reason = None
        await db.flush()
        return True
    repo.pause_reason = reason
    return False


def min_interval_for(repo: Repository) -> int:
    global_override = settings.sync_min_interval_seconds
    if global_override > 0:
        return global_override
    return tier_limits(repo.tier)["min_interval_seconds"]


def docs_file_cap_for(tier: str) -> int:
    return tier_limits(tier)["docs_file_cap"]
