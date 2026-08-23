import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class RepositoryCreate(BaseModel):
    full_name: str = Field(pattern=r"^[\w.-]+/[\w.-]+$")
    default_branch: str = "main"


class CurrentSyncProgress(BaseModel):
    stage: str
    chunks_embedded: int
    chunks_reused: int


class RepositoryStatus(BaseModel):
    id: uuid.UUID
    full_name: str | None
    provider: str
    default_branch: str
    sync_state: str
    sync_error: str | None = None
    indexed_commit_sha: str | None
    head_commit_sha: str | None = None
    current_sync: CurrentSyncProgress | None = None
    last_sync_at: datetime | None = None
    webhook_secret: str | None = None
    tier: str = "free"
    pause_reason: str | None = None

    model_config = {"from_attributes": True}


class SnapshotRead(BaseModel):
    id: uuid.UUID
    commit_sha: str
    status: str
    trigger: str
    files_added: int
    files_modified: int
    files_deleted: int
    chunks_embedded: int
    chunks_reused: int
    sections_regenerated: int
    started_at: datetime
    completed_at: datetime | None

    model_config = {"from_attributes": True}


class FileContent(BaseModel):
    path: str
    content: str
    line_count: int
