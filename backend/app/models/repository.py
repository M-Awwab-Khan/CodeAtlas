import uuid

from sqlalchemy import BigInteger, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class Repository(TimestampMixin, Base):
    __tablename__ = "repositories"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(Text(), nullable=False, default="github")
    full_name: Mapped[str | None] = mapped_column(Text())
    default_branch: Mapped[str] = mapped_column(Text(), nullable=False, default="main")
    installation_id: Mapped[int | None] = mapped_column(BigInteger())
    webhook_secret: Mapped[str | None] = mapped_column(Text())
    indexed_commit_sha: Mapped[str | None] = mapped_column(Text())
    sync_state: Mapped[str] = mapped_column(Text(), nullable=False, default="idle")
    sync_error: Mapped[str | None] = mapped_column(Text())
    visibility: Mapped[str] = mapped_column(Text(), nullable=False, default="private")
    tier: Mapped[str] = mapped_column(Text(), nullable=False, default="free")
    pause_reason: Mapped[str | None] = mapped_column(Text())

    def __repr__(self) -> str:
        return f"<Repository {self.full_name} ({self.sync_state})>"
