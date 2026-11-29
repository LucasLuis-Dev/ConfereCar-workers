from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Generic, Literal, TypeVar
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

T = TypeVar("T")


class CamelModel(BaseModel):
    """Base Pydantic model serializing fields as camelCase to match AsyncAPI contracts."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class EventEnvelope(CamelModel, Generic[T]):
    """Standard event envelope shared across RabbitMQ exchanges."""

    event_id: UUID = Field(default_factory=uuid4)
    event_type: Literal[
        "KnowledgeApproved",
        "MaintenanceBasketUpdated",
        "FipePriceUpdated",
        "VehicleCatalogUpdated",
    ]
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    schema_version: str = "1.0"
    correlation_id: UUID = Field(default_factory=uuid4)
    payload: T


class MaintenanceBasketItemEvent(CamelModel):
    part_category: str
    part_name: str
    median_price_brl: Decimal
    min_price_brl: Decimal | None = None
    max_price_brl: Decimal | None = None
    sample_size: int
    trusted_brands: list[str]


class MaintenanceBasketUpdatedPayload(CamelModel):
    generation_slug: str
    brand_slug: str
    total_median_brl: Decimal
    maintenance_tier: Literal["LOW", "MEDIUM", "HIGH"]
    collected_at: datetime
    items: list[MaintenanceBasketItemEvent]


class FipePriceUpdatedPayload(CamelModel):
    generation_slug: str
    brand_slug: str
    fipe_code: str
    reference_month: str
    reference_year: int
    fipe_price_brl: Decimal
    recommended_cash_min_brl: Decimal
    recommended_cash_max_brl: Decimal
    updated_at: datetime


class RealConsumptionEvent(CamelModel):
    urban_km_l: float = Field(alias="urbanKmL")
    highway_km_l: float = Field(alias="highwayKmL")
    fuel_type: Literal["FLEX", "GASOLINE", "ETHANOL", "DIESEL"] = "FLEX"


class ChronicDefectEvent(CamelModel):
    title: str
    description: str
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    recurrence_score: float
    estimated_repair_cost_brl: Decimal | None = None
    source_count: int
    source_urls: list[str] = Field(default_factory=list)


class ChecklistItemEvent(CamelModel):
    category: Literal[
        "MOTOR_VAZAMENTOS",
        "CAMBIO",
        "ELETRICA",
        "SUSPENSAO_FREIOS",
        "CARROCERIA_DOC",
    ]
    title: str
    inspection_instruction: str
    priority: Literal["ESSENTIAL", "RECOMMENDED"]


class KnowledgeApprovedPayload(CamelModel):
    generation_slug: str
    brand_slug: str
    draft_id: UUID
    approved_by: str
    approved_at: datetime
    pros: list[str] = Field(default_factory=list)
    cons: list[str] = Field(default_factory=list)
    real_consumption: RealConsumptionEvent | None = None
    chronic_defects: list[ChronicDefectEvent]
    checklist_items: list[ChecklistItemEvent]
