import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Snapshot(Base):
    __tablename__ = "snapshots"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    repo_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False
    )
    commit_sha: Mapped[str] = mapped_column(Text(), nullable=False)
    parent_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(Text(), nullable=False, default="building")
    trigger: Mapped[str] = mapped_column(Text(), nullable=False)
    files_added: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    files_modified: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    files_deleted: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    chunks_embedded: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    chunks_reused: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    sections_regenerated: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
