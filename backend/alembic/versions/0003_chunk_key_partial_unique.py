"""replace global chunk-key uniqueness with partial uniqueness over active rows

Revision ID: 0003
Revises: 0002
Create Date: 2026-08-22

"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("uq_chunks_repo_key", "chunks", type_="unique")
    op.execute(
        "create unique index uq_chunks_active_key on chunks (repo_id, chunk_key)"
        " where retired_at_snapshot is null"
    )


def downgrade() -> None:
    op.execute("drop index if exists uq_chunks_active_key")
    op.create_unique_constraint("uq_chunks_repo_key", "chunks", ["repo_id", "chunk_key"])
