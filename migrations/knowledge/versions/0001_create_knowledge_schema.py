"""Create knowledge_db tables with pgvector

Revision ID: 0001_knowledge
Revises:
Create Date: 2026-11-28
"""
from typing import Sequence, Union

from alembic import op
from pgvector.sqlalchemy import Vector
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_knowledge"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "raw_sources",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("brand_slug", sa.String(120), nullable=False),
        sa.Column("generation_slug", sa.String(180), nullable=False),
        sa.Column("source_type", sa.String(32), nullable=False),
        sa.Column("external_id", sa.String(160), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("clean_text", sa.Text(), nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        schema="knowledge_db",
    )
    op.create_index(
        "ix_knowledge_raw_sources_generation_slug",
        "raw_sources",
        ["generation_slug"],
        schema="knowledge_db",
    )

    op.create_table(
        "knowledge_drafts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("brand_slug", sa.String(120), nullable=False),
        sa.Column("generation_slug", sa.String(180), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="PENDING_REVIEW"),
        sa.Column("draft_payload_json", postgresql.JSONB(), nullable=False),
        sa.Column("source_urls", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("reviewed_by", sa.String(160), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        schema="knowledge_db",
    )
    op.create_index(
        "ix_knowledge_drafts_generation_slug",
        "knowledge_drafts",
        ["generation_slug"],
        schema="knowledge_db",
    )
    op.create_index(
        "ix_knowledge_drafts_status",
        "knowledge_drafts",
        ["status"],
        schema="knowledge_db",
    )

    op.create_table(
        "consensus_clusters",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "draft_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("knowledge_db.knowledge_drafts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("generation_slug", sa.String(180), nullable=False),
        sa.Column("canonical_title", sa.String(200), nullable=False),
        sa.Column("canonical_description", sa.Text(), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("support_count", sa.Integer(), nullable=False),
        sa.Column("consensus_score", sa.Float(), nullable=False),
        sa.Column("centroid_embedding", Vector(1536), nullable=False),
        schema="knowledge_db",
    )
    op.create_index(
        "ix_knowledge_clusters_generation_slug",
        "consensus_clusters",
        ["generation_slug"],
        schema="knowledge_db",
    )

    op.create_table(
        "extracted_claims",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "raw_source_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("knowledge_db.raw_sources.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "cluster_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("knowledge_db.consensus_clusters.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("generation_slug", sa.String(180), nullable=False),
        sa.Column("claim_type", sa.String(32), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("embedding", Vector(1536), nullable=False),
        schema="knowledge_db",
    )
    op.create_index(
        "ix_knowledge_claims_generation_slug",
        "extracted_claims",
        ["generation_slug"],
        schema="knowledge_db",
    )
    op.execute(
        "CREATE INDEX ix_knowledge_claims_embedding_hnsw "
        "ON knowledge_db.extracted_claims USING hnsw (embedding public.vector_cosine_ops)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS knowledge_db.ix_knowledge_claims_embedding_hnsw")
    op.drop_table("extracted_claims", schema="knowledge_db")
    op.drop_table("consensus_clusters", schema="knowledge_db")
    op.drop_table("knowledge_drafts", schema="knowledge_db")
    op.drop_table("raw_sources", schema="knowledge_db")
