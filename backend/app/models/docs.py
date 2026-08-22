import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class DocChapter(Base):
    __tablename__ = "doc_chapters"
    __table_args__ = (UniqueConstraint("repo_id", "slug", name="uq_doc_chapters_repo_slug"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    repo_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False
    )
    slug: Mapped[str] = mapped_column(Text(), nullable=False)
    title: Mapped[str] = mapped_column(Text(), nullable=False)
    kind: Mapped[str] = mapped_column(Text(), nullable=False)
    ordering: Mapped[int] = mapped_column(Integer(), nullable=False)


class DocSection(Base):
    __tablename__ = "doc_sections"
    __table_args__ = (
        UniqueConstraint("repo_id", "chapter_id", "slug", name="uq_doc_sections_scope_slug"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    repo_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False
    )
    chapter_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("doc_chapters.id", ondelete="CASCADE"), nullable=False
    )
    slug: Mapped[str] = mapped_column(Text(), nullable=False)
    title: Mapped[str] = mapped_column(Text(), nullable=False)
    content_md: Mapped[str] = mapped_column(Text(), nullable=False)
    state: Mapped[str] = mapped_column(Text(), nullable=False, default="fresh")
    generated_at_commit: Mapped[str] = mapped_column(Text(), nullable=False)
    generator: Mapped[str] = mapped_column(Text(), nullable=False)
    input_digest: Mapped[str] = mapped_column(Text(), nullable=False)
    low_confidence: Mapped[bool] = mapped_column(Boolean(), nullable=False, default=False)
    ordering: Mapped[int] = mapped_column(Integer(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class SectionProvenance(Base):
    __tablename__ = "section_provenance"
    __table_args__ = (Index("provenance_by_chunk", "chunk_key"),)

    section_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("doc_sections.id", ondelete="CASCADE"),
        nullable=False,
        primary_key=True,
    )
    chunk_key: Mapped[str] = mapped_column(Text(), nullable=False, primary_key=True)
    weight: Mapped[float] = mapped_column(Float(), nullable=False, default=1.0)


class Citation(Base):
    __tablename__ = "citations"
    __table_args__ = (
        CheckConstraint(
            "section_id is not null or message_id is not null", name="ck_citations_target"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    section_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("doc_sections.id", ondelete="CASCADE")
    )
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("chat_messages.id", ondelete="CASCADE")
    )
    file_path: Mapped[str] = mapped_column(Text(), nullable=False)
    start_line: Mapped[int] = mapped_column(Integer(), nullable=False)
    end_line: Mapped[int] = mapped_column(Integer(), nullable=False)
    commit_sha: Mapped[str] = mapped_column(Text(), nullable=False)
    verified: Mapped[bool] = mapped_column(Boolean(), nullable=False)
