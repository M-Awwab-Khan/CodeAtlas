"""widen embedding column to 1536 dims (destructive: existing vectors cleared)

Revision ID: 0006
Revises: 0005
Create Date: 2026-08-23

"""

from collections.abc import Sequence

from alembic import op

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("drop index if exists chunks_hnsw")
    # Vectors from the old width are unusable at the new one; clearing them
    # keeps lexical retrieval alive until each repository force-rebuilds.
    op.execute("update chunks set embedding = null where embedding is not null")
    op.execute("alter table chunks alter column embedding type vector(1536)")
    op.execute(
        "create index chunks_hnsw on chunks using hnsw (embedding vector_cosine_ops)"
        " with (m = 16, ef_construction = 64)"
    )


def downgrade() -> None:
    op.execute("drop index if exists chunks_hnsw")
    op.execute("update chunks set embedding = null where embedding is not null")
    op.execute("alter table chunks alter column embedding type vector(768)")
    op.execute(
        "create index chunks_hnsw on chunks using hnsw (embedding vector_cosine_ops)"
        " with (m = 16, ef_construction = 64)"
    )
