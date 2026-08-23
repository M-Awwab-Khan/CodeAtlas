import uuid

from sqlalchemy import ForeignKey, Integer, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class RepoUsage(Base):
    """Monthly per-repository usage counters for cost tiering (spec 13.2)."""

    __tablename__ = "repo_usage"
    __table_args__ = (UniqueConstraint("repo_id", "period", name="uq_repo_usage_repo_period"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    repo_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False
    )
    period: Mapped[str] = mapped_column(Text(), nullable=False)
    embed_batches: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    doc_sections: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
