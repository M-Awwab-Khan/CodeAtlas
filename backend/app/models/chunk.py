import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Chunk(Base):
    __tablename__ = "chunks"
    __table_args__ = (
        Index(
            "uq_chunks_active_key",
            "repo_id",
            "chunk_key",
            unique=True,
            postgresql_where=text("retired_at_snapshot is null"),
        ),
        Index(
            "chunks_active_lookup",
            "repo_id",
            "chunk_key",
            postgresql_where=text("retired_at_snapshot is null"),
        ),
        Index("chunks_content_hash", "repo_id", "content_hash"),
        Index(
            "chunks_file",
            "repo_id",
            "file_path",
            postgresql_where=text("retired_at_snapshot is null"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    repo_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False
    )
    chunk_key: Mapped[str] = mapped_column(Text(), nullable=False)
    content_hash: Mapped[str] = mapped_column(Text(), nullable=False)
    file_path: Mapped[str] = mapped_column(Text(), nullable=False)
    language: Mapped[str] = mapped_column(Text(), nullable=False)
    chunk_type: Mapped[str] = mapped_column(Text(), nullable=False)
    symbol_path: Mapped[str | None] = mapped_column(Text())
    start_line: Mapped[int] = mapped_column(Integer(), nullable=False)
    end_line: Mapped[int] = mapped_column(Integer(), nullable=False)
    content: Mapped[str] = mapped_column(Text(), nullable=False)
    embed_text: Mapped[str] = mapped_column(Text(), nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(768))
    first_seen_snapshot: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("snapshots.id"), nullable=False
    )
    last_seen_snapshot: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("snapshots.id"), nullable=False
    )
    retired_at_snapshot: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("snapshots.id")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
