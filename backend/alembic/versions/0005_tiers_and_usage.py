"""cost tiering: repository tier, pause reason, monthly usage counters

Revision ID: 0005
Revises: 0004
Create Date: 2026-08-23

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "repositories",
        sa.Column("tier", sa.Text(), nullable=False, server_default="free"),
    )
    op.add_column("repositories", sa.Column("pause_reason", sa.Text(), nullable=True))

    op.create_table(
        "repo_usage",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "repo_id",
            UUID(as_uuid=True),
            sa.ForeignKey("repositories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("period", sa.Text(), nullable=False),
        sa.Column("embed_batches", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("doc_sections", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("repo_id", "period", name="uq_repo_usage_repo_period"),
    )


def downgrade() -> None:
    op.drop_table("repo_usage")
    op.drop_column("repositories", "pause_reason")
    op.drop_column("repositories", "tier")
