from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import uuid

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class PricingBase(DeclarativeBase):
    pass


class PartCatalogQuery(PricingBase):
    """Configured Mercado Livre search query for a vehicle generation and part category."""

    __tablename__ = "part_catalog_queries"
    __table_args__ = {"schema": "pricing_db"}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    brand_slug: Mapped[str] = mapped_column(String(120), nullable=False)
    generation_slug: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    part_category: Mapped[str] = mapped_column(String(40), nullable=False)
    part_name: Mapped[str] = mapped_column(String(200), nullable=False)
    search_query: Mapped[str] = mapped_column(String(255), nullable=False)
    trusted_brands: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    samples: Mapped[list[PartPriceSample]] = relationship(
        back_populates="query", cascade="all, delete-orphan"
    )


class PartPriceSample(PricingBase):
    """Individual listing collected from Mercado Livre with outlier/moderation state."""

    __tablename__ = "part_price_samples"
    __table_args__ = {"schema": "pricing_db"}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    query_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("pricing_db.part_catalog_queries.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    external_item_id: Mapped[str] = mapped_column(String(80), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    matched_brand: Mapped[str] = mapped_column(String(80), nullable=False)
    price_brl: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    is_outlier: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    moderation_status: Mapped[str] = mapped_column(String(32), nullable=False, default="VALID")
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    query: Mapped[PartCatalogQuery] = relationship(back_populates="samples")


class MaintenanceBasketRun(PricingBase):
    """Consolidated maintenance basket median calculation ready for publication."""

    __tablename__ = "maintenance_basket_runs"
    __table_args__ = {"schema": "pricing_db"}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    brand_slug: Mapped[str] = mapped_column(String(120), nullable=False)
    generation_slug: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    total_median_brl: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    maintenance_tier: Mapped[str] = mapped_column(String(16), nullable=False)
    items_json: Mapped[list[dict]] = mapped_column(JSONB, nullable=False)
    published: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class FipePriceHistory(PricingBase):
    """Monthly FIPE price reference and recommended cash negotiation range."""

    __tablename__ = "fipe_price_history"
    __table_args__ = {"schema": "pricing_db"}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    brand_slug: Mapped[str] = mapped_column(String(120), nullable=False)
    generation_slug: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    fipe_code: Mapped[str] = mapped_column(String(32), nullable=False)
    reference_month: Mapped[str] = mapped_column(String(16), nullable=False)
    reference_year: Mapped[int] = mapped_column(Integer, nullable=False)
    fipe_price_brl: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    recommended_cash_min_brl: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    recommended_cash_max_brl: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
