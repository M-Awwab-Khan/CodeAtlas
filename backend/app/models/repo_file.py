import uuid

from sqlalchemy import ForeignKey, Index, Integer, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class RepoFile(Base):
    __tablename__ = "repo_files"
    __table_args__ = (
        UniqueConstraint("repo_id", "path", name="uq_repo_files_repo_path"),
        Index("ix_repo_files_repo", "repo_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    repo_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False
    )
    path: Mapped[str] = mapped_column(Text(), nullable=False)
    content_sha256: Mapped[str] = mapped_column(Text(), nullable=False)
    content: Mapped[str] = mapped_column(Text(), nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer(), nullable=False)
    line_count: Mapped[int] = mapped_column(Integer(), nullable=False)
    churn_count: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
