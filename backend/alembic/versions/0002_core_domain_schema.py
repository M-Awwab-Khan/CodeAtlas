"""core domain schema per spec section 4

Revision ID: 0002
Revises: 0001
Create Date: 2026-08-22

"""

from collections.abc import Sequence

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("create extension if not exists vector")

    op.create_table(
        "repositories",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "owner_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider", sa.Text(), nullable=False, server_default="github"),
        sa.Column("full_name", sa.Text()),
        sa.Column("default_branch", sa.Text(), nullable=False, server_default="main"),
        sa.Column("installation_id", postgresql.BIGINT()),
        sa.Column("webhook_secret", sa.Text()),
        sa.Column("indexed_commit_sha", sa.Text()),
        sa.Column("sync_state", sa.Text(), nullable=False, server_default="idle"),
        sa.Column("sync_error", sa.Text()),
        sa.Column("visibility", sa.Text(), nullable=False, server_default="private"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint(
            "owner_user_id", "provider", "full_name", name="uq_repositories_owner_provider_fullname"
        ),
    )

    op.create_table(
        "snapshots",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "repo_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("repositories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("commit_sha", sa.Text(), nullable=False),
        sa.Column("parent_snapshot_id", postgresql.UUID(as_uuid=True)),
        sa.Column("status", sa.Text(), nullable=False, server_default="building"),
        sa.Column("trigger", sa.Text(), nullable=False),
        sa.Column("files_added", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("files_modified", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("files_deleted", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("chunks_embedded", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("chunks_reused", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sections_regenerated", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("repo_id", "commit_sha", name="uq_snapshots_repo_commit"),
    )
    op.create_foreign_key(
        "fk_snapshots_parent", "snapshots", "snapshots", ["parent_snapshot_id"], ["id"]
    )
    op.execute(
        "create unique index one_active_snapshot_per_repo on snapshots (repo_id)"
        " where status = 'active'"
    )
    op.execute("create index ix_snapshots_repo on snapshots (repo_id, started_at desc)")

    op.create_table(
        "repo_files",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "repo_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("repositories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("content_sha256", sa.Text(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("line_count", sa.Integer(), nullable=False),
        sa.UniqueConstraint("repo_id", "path", name="uq_repo_files_repo_path"),
    )
    op.create_index("ix_repo_files_repo", "repo_files", ["repo_id"])

    op.create_table(
        "chunks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "repo_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("repositories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("chunk_key", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.Text(), nullable=False),
        sa.Column("file_path", sa.Text(), nullable=False),
        sa.Column("language", sa.Text(), nullable=False),
        sa.Column("chunk_type", sa.Text(), nullable=False),
        sa.Column("symbol_path", sa.Text()),
        sa.Column("start_line", sa.Integer(), nullable=False),
        sa.Column("end_line", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embed_text", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(768), nullable=True),
        sa.Column(
            "first_seen_snapshot",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("snapshots.id"),
            nullable=False,
        ),
        sa.Column(
            "last_seen_snapshot",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("snapshots.id"),
            nullable=False,
        ),
        sa.Column("retired_at_snapshot", postgresql.UUID(as_uuid=True)),
        sa.ForeignKeyConstraint(["retired_at_snapshot"], ["snapshots.id"]),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("repo_id", "chunk_key", name="uq_chunks_repo_key"),
    )
    op.execute(
        "alter table chunks add column fts tsvector generated always as "
        "(to_tsvector('english', coalesce(symbol_path,'') || ' ' || content)) stored"
    )
    op.execute(
        "create index chunks_active_lookup on chunks (repo_id, chunk_key)"
        " where retired_at_snapshot is null"
    )
    op.execute("create index chunks_content_hash on chunks (repo_id, content_hash)")
    op.execute(
        "create index chunks_hnsw on chunks using hnsw (embedding vector_cosine_ops)"
        " with (m = 16, ef_construction = 64)"
    )
    op.execute("create index chunks_fts on chunks using gin (fts)")
    op.execute(
        "create index chunks_file on chunks (repo_id, file_path) where retired_at_snapshot is null"
    )

    op.create_table(
        "symbols",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "repo_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("repositories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("symbol_path", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("file_path", sa.Text(), nullable=False),
        sa.Column("start_line", sa.Integer(), nullable=False),
        sa.Column("end_line", sa.Integer(), nullable=False),
        sa.Column("is_exported", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("defining_chunk_id", postgresql.UUID(as_uuid=True)),
        sa.ForeignKeyConstraint(["defining_chunk_id"], ["chunks.id"], ondelete="SET NULL"),
        sa.Column(
            "snapshot_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("snapshots.id"),
            nullable=False,
        ),
    )
    op.create_index("symbols_lookup", "symbols", ["repo_id", "name"])
    op.create_index("symbols_repo_path", "symbols", ["repo_id", "file_path"])

    op.create_table(
        "symbol_references",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "repo_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("repositories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "symbol_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("symbols.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("referencing_file", sa.Text(), nullable=False),
        sa.Column("referencing_chunk_id", postgresql.UUID(as_uuid=True)),
        sa.ForeignKeyConstraint(["referencing_chunk_id"], ["chunks.id"], ondelete="SET NULL"),
        sa.Column("line", sa.Integer(), nullable=False),
        sa.Column(
            "snapshot_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("snapshots.id"),
            nullable=False,
        ),
    )
    op.create_index("symbol_refs_by_symbol", "symbol_references", ["symbol_id"])

    op.create_table(
        "doc_chapters",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "repo_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("repositories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("slug", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("ordering", sa.Integer(), nullable=False),
        sa.UniqueConstraint("repo_id", "slug", name="uq_doc_chapters_repo_slug"),
    )

    op.create_table(
        "chat_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "repo_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("repositories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.Text()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_chat_sessions_user", "chat_sessions", ["user_id"])

    op.create_table(
        "chat_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("chat_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("retrieved_chunks", postgresql.ARRAY(postgresql.UUID(as_uuid=True))),
        sa.Column("answered_at_commit", sa.Text()),
        sa.Column("confidence", sa.Text()),
        sa.Column("latency_ms", sa.Integer()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_chat_messages_session", "chat_messages", ["session_id", "created_at"])

    op.create_table(
        "doc_sections",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "repo_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("repositories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "chapter_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("doc_chapters.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("slug", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("content_md", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False, server_default="fresh"),
        sa.Column("generated_at_commit", sa.Text(), nullable=False),
        sa.Column("generator", sa.Text(), nullable=False),
        sa.Column("input_digest", sa.Text(), nullable=False),
        sa.Column("low_confidence", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("ordering", sa.Integer(), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("repo_id", "chapter_id", "slug", name="uq_doc_sections_scope_slug"),
    )

    op.create_table(
        "section_provenance",
        sa.Column(
            "section_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("doc_sections.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("chunk_key", sa.Text(), nullable=False),
        sa.Column("weight", sa.Float(), nullable=False, server_default="1.0"),
        sa.PrimaryKeyConstraint("section_id", "chunk_key"),
    )
    op.create_index("provenance_by_chunk", "section_provenance", ["chunk_key"])

    op.create_table(
        "citations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("section_id", postgresql.UUID(as_uuid=True)),
        sa.Column("message_id", postgresql.UUID(as_uuid=True)),
        sa.ForeignKeyConstraint(["section_id"], ["doc_sections.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["message_id"], ["chat_messages.id"], ondelete="CASCADE"),
        sa.Column("file_path", sa.Text(), nullable=False),
        sa.Column("start_line", sa.Integer(), nullable=False),
        sa.Column("end_line", sa.Integer(), nullable=False),
        sa.Column("commit_sha", sa.Text(), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "section_id is not null or message_id is not null", name="ck_citations_target"
        ),
    )


def downgrade() -> None:
    op.drop_table("citations")
    op.drop_table("section_provenance")
    op.drop_table("doc_sections")
    op.drop_table("doc_chapters")
    op.drop_index("ix_chat_messages_session", table_name="chat_messages")
    op.drop_table("chat_messages")
    op.drop_index("ix_chat_sessions_user", table_name="chat_sessions")
    op.drop_table("chat_sessions")
    op.drop_index("symbol_refs_by_symbol", table_name="symbol_references")
    op.drop_table("symbol_references")
    op.drop_index("symbols_repo_path", table_name="symbols")
    op.drop_index("symbols_lookup", table_name="symbols")
    op.drop_table("symbols")
    op.execute("drop index if exists chunks_file")
    op.execute("drop index if exists chunks_fts")
    op.execute("drop index if exists chunks_hnsw")
    op.execute("drop index if exists chunks_content_hash")
    op.execute("drop index if exists chunks_active_lookup")
    op.drop_table("chunks")
    op.drop_table("repo_files")
    op.execute("drop index if exists ix_snapshots_repo")
    op.execute("drop index if exists one_active_snapshot_per_repo")
    op.drop_constraint("fk_snapshots_parent", "snapshots", type_="foreignkey")
    op.drop_table("snapshots")
    op.drop_table("repositories")
