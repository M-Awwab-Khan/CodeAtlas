import asyncio
import secrets
import uuid

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DBSession
from app.models import Repository, Snapshot
from app.schemas.repository import (
    RepositoryCreate,
    RepositoryStatus,
    SnapshotRead,
)
from app.services.indexer import index_repository

router = APIRouter(prefix="/repositories", tags=["repositories"])


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def connect_repository(
    payload: RepositoryCreate,
    current_user: CurrentUser,
    db: DBSession,
) -> RepositoryStatus:
    existing = await db.scalar(
        select(Repository).where(
            Repository.owner_user_id == current_user.id,
            Repository.provider == "github",
            Repository.full_name == payload.full_name,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Repository already connected",
        )

    repo = Repository(
        owner_user_id=current_user.id,
        provider="github",
        full_name=payload.full_name,
        default_branch=payload.default_branch,
        webhook_secret=secrets.token_hex(32),
        sync_state="queued",
    )
    db.add(repo)
    await db.commit()
    await db.refresh(repo)

    asyncio.create_task(index_repository(repo.id, "initial"))
    return _to_status(repo)


def _ownership_error() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")


async def _get_owned_repo(repo_id: uuid.UUID, current_user, db) -> Repository:
    repo = await db.get(Repository, repo_id)
    if repo is None or repo.owner_user_id != current_user.id:
        raise _ownership_error()
    return repo


def _to_status(repo: Repository) -> RepositoryStatus:
    return RepositoryStatus.model_validate(repo)


@router.get("")
async def list_repositories(current_user: CurrentUser, db: DBSession) -> list[RepositoryStatus]:
    result = await db.scalars(
        select(Repository)
        .where(Repository.owner_user_id == current_user.id)
        .order_by(Repository.created_at.desc())
    )
    return [_to_status(r) for r in result]


@router.get("/{repo_id}")
async def get_repository(repo_id: uuid.UUID, current_user: CurrentUser, db: DBSession):
    from app.schemas.repository import CurrentSyncProgress

    repo = await _get_owned_repo(repo_id, current_user, db)

    building = await db.scalar(
        select(Snapshot).where(Snapshot.repo_id == repo.id, Snapshot.status == "building")
    )
    status_response = _to_status(repo)
    if building is not None:
        status_response.current_sync = CurrentSyncProgress(
            stage="indexing",
            chunks_embedded=building.chunks_embedded,
            chunks_reused=building.chunks_reused,
        )
    return status_response


@router.delete("/{repo_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_repository(repo_id: uuid.UUID, current_user: CurrentUser, db: DBSession):
    repo = await _get_owned_repo(repo_id, current_user, db)
    await db.delete(repo)
    await db.commit()


@router.post("/{repo_id}/sync", status_code=status.HTTP_202_ACCEPTED)
async def trigger_sync(
    repo_id: uuid.UUID,
    current_user: CurrentUser,
    db: DBSession,
    force: bool = False,
):
    repo = await _get_owned_repo(repo_id, current_user, db)
    if repo.sync_state in ("queued", "syncing"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A sync is already in flight for this repository",
        )

    repo.sync_state = "queued"
    await db.commit()
    trigger = "repair" if force else "manual"
    asyncio.create_task(index_repository(repo.id, trigger))
    return {"state": "queued"}


@router.get("/{repo_id}/snapshots")
async def list_snapshots(
    repo_id: uuid.UUID,
    current_user: CurrentUser,
    db: DBSession,
) -> list[SnapshotRead]:
    await _get_owned_repo(repo_id, current_user, db)
    result = await db.scalars(
        select(Snapshot)
        .where(Snapshot.repo_id == repo_id)
        .order_by(Snapshot.started_at.desc())
        .limit(50)
    )
    return [SnapshotRead.model_validate(s) for s in result]
