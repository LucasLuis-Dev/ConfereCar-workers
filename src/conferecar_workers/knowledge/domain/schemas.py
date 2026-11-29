from __future__ import annotations

from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, Field


class ExtractedDefectSchema(BaseModel):
    """Chronic defect extracted by LLM from a single source."""

    title: str
    description: str
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    estimated_repair_cost_brl: Decimal | None = None


class ExtractedChecklistSchema(BaseModel):
    """Pre-purchase inspection point suggested from source analysis."""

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


class ExtractedConsumptionSchema(BaseModel):
    urban_km_l: float
    highway_km_l: float
    fuel_type: Literal["FLEX", "GASOLINE", "ETHANOL", "DIESEL"] = "FLEX"


class ExtractedKnowledgeBatch(BaseModel):
    """Structured output returned by LLM for a single cleaned source text."""

    pros: list[str] = Field(default_factory=list)
    cons: list[str] = Field(default_factory=list)
    real_consumption: ExtractedConsumptionSchema | None = None
    defects: list[ExtractedDefectSchema] = Field(default_factory=list)
    checklist_items: list[ExtractedChecklistSchema] = Field(default_factory=list)


class DraftDefectItem(BaseModel):
    title: str
    description: str
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    recurrence_score: float
    estimated_repair_cost_brl: Decimal | None = None
    source_count: int
    source_urls: list[str] = Field(default_factory=list)


class ApprovedKnowledgeDraftPayload(BaseModel):
    """JSON payload stored in knowledge_drafts.draft_payload_json and reviewed in Directus."""

    pros: list[str] = Field(default_factory=list)
    cons: list[str] = Field(default_factory=list)
    real_consumption: ExtractedConsumptionSchema | None = None
    chronic_defects: list[DraftDefectItem] = Field(default_factory=list)
    checklist_items: list[ExtractedChecklistSchema] = Field(default_factory=list)
