import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.api.deps import CurrentUser, DBSession
from app.core.config import settings
from app.core.security import decode_access_token
from app.schemas.repository import FileContent
from app.schemas.search import SearchHit, SearchResponse
from app.services.embeddings import EmbeddingClient
from app.services.retrieval import hybrid_search

router = APIRouter(prefix="/repositories", tags=["search"])


@router.get("/{repo_id}/search")
async def search_repository(
    repo_id: uuid.UUID,
    current_user: CurrentUser,
    db: DBSession,
    q: str = Query(min_length=1, max_length=512),
    limit: int = Query(default=10, ge=1, le=50),
) -> SearchResponse:
    from app.models import Repository

    repo = await db.get(Repository, repo_id)
    if repo is None or repo.owner_user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")

    client = EmbeddingClient()
    try:
        query_vector = await client.embed_query(q)
    except Exception:
        query_vector = [0.0] * settings.embedding_dimensions

    hits = await hybrid_search(db, repo_id, q, query_vector, limit=limit)
    return SearchResponse(
        query=q,
        hits=[
            SearchHit(
                chunk_key=h.chunk_key,
                file_path=h.file_path,
                symbol_path=h.symbol_path,
                start_line=h.start_line,
                end_line=h.end_line,
                content=h.content,
                score=round(h.score, 6),
                retrieval_source=h.retrieval_source,
            )
            for h in hits
        ],
    )


@router.get("/{repo_id}/files/{file_path:path}")
async def get_file_content(
    repo_id: uuid.UUID,
    file_path: str,
    current_user: CurrentUser,
    db: DBSession,
) -> FileContent:
    from sqlalchemy import select

    from app.models import RepoFile, Repository

    repo = await db.get(Repository, repo_id)
    if repo is None or repo.owner_user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")

    row = await db.scalar(
        select(RepoFile).where(RepoFile.repo_id == repo_id, RepoFile.path == file_path)
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")
    return FileContent(path=row.path, content=row.content, line_count=row.line_count)


def verify_token_payload(token: str) -> uuid.UUID | None:
    try:
        payload = decode_access_token(token)
        return uuid.UUID(payload["sub"])
    except Exception:
        return None
