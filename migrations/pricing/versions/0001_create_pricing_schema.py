"""Create pricing_db tables

Revision ID: 0001_pricing
Revises:
Create Date: 2026-11-28
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_pricing"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "part_catalog_queries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("brand_slug", sa.String(120), nullable=False),
        sa.Column("generation_slug", sa.String(180), nullable=False),
        sa.Column("part_category", sa.String(40), nullable=False),
        sa.Column("part_name", sa.String(200), nullable=False),
        sa.Column("search_query", sa.String(255), nullable=False),
        sa.Column("trusted_brands", postgresql.JSONB(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        schema="pricing_db",
    )
    op.create_index(
        "ix_pricing_queries_generation_slug",
        "part_catalog_queries",
        ["generation_slug"],
        schema="pricing_db",
    )

    op.create_table(
        "part_price_samples",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "query_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("pricing_db.part_catalog_queries.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("external_item_id", sa.String(80), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("matched_brand", sa.String(80), nullable=False),
        sa.Column("price_brl", sa.Numeric(12, 2), nullable=False),
        sa.Column("is_outlier", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("moderation_status", sa.String(32), nullable=False, server_default="VALID"),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        schema="pricing_db",
    )
    op.create_index(
        "ix_pricing_samples_query_id",
        "part_price_samples",
        ["query_id"],
        schema="pricing_db",
    )

    op.create_table(
        "maintenance_basket_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("brand_slug", sa.String(120), nullable=False),
        sa.Column("generation_slug", sa.String(180), nullable=False),
        sa.Column("total_median_brl", sa.Numeric(12, 2), nullable=False),
        sa.Column("maintenance_tier", sa.String(16), nullable=False),
        sa.Column("items_json", postgresql.JSONB(), nullable=False),
        sa.Column("published", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        schema="pricing_db",
    )
    op.create_index(
        "ix_pricing_basket_runs_generation_slug",
        "maintenance_basket_runs",
        ["generation_slug"],
        schema="pricing_db",
    )

    op.create_table(
        "fipe_price_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("brand_slug", sa.String(120), nullable=False),
        sa.Column("generation_slug", sa.String(180), nullable=False),
        sa.Column("fipe_code", sa.String(32), nullable=False),
        sa.Column("reference_month", sa.String(16), nullable=False),
        sa.Column("reference_year", sa.Integer(), nullable=False),
        sa.Column("fipe_price_brl", sa.Numeric(12, 2), nullable=False),
        sa.Column("recommended_cash_min_brl", sa.Numeric(12, 2), nullable=False),
        sa.Column("recommended_cash_max_brl", sa.Numeric(12, 2), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        schema="pricing_db",
    )
    op.create_index(
        "ix_pricing_fipe_generation_slug",
        "fipe_price_history",
        ["generation_slug"],
        schema="pricing_db",
    )


def downgrade() -> None:
    op.drop_table("fipe_price_history", schema="pricing_db")
    op.drop_table("maintenance_basket_runs", schema="pricing_db")
    op.drop_table("part_price_samples", schema="pricing_db")
    op.drop_table("part_catalog_queries", schema="pricing_db")
