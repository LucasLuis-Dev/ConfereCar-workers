from datetime import datetime, timezone
from decimal import Decimal
import json
from uuid import uuid4

from conferecar_workers.common.events import (
    ChecklistItemEvent,
    ChronicDefectEvent,
    EventEnvelope,
    FipePriceUpdatedPayload,
    KnowledgeApprovedPayload,
    MaintenanceBasketItemEvent,
    MaintenanceBasketUpdatedPayload,
    RealConsumptionEvent,
)


def test_maintenance_basket_event_serializes_to_asyncapi_camel_case() -> None:
    now = datetime.now(timezone.utc)
    event = EventEnvelope(
        event_type="MaintenanceBasketUpdated",
        payload=MaintenanceBasketUpdatedPayload(
            generation_slug="sandero-1-0-16v-2012",
            brand_slug="renault",
            total_median_brl=Decimal("2480.50"),
            maintenance_tier="LOW",
            collected_at=now,
            items=[
                MaintenanceBasketItemEvent(
                    part_category="FILTROS",
                    part_name="Kit filtros",
                    median_price_brl=Decimal("165.00"),
                    sample_size=12,
                    trusted_brands=["Mann", "Mahle"],
                )
            ],
        ),
    )

    raw = json.loads(event.model_dump_json(by_alias=True))
    assert "eventId" in raw
    assert raw["eventType"] == "MaintenanceBasketUpdated"
    assert raw["payload"]["generationSlug"] == "sandero-1-0-16v-2012"
    assert raw["payload"]["totalMedianBrl"] == "2480.50"
    assert raw["payload"]["items"][0]["partCategory"] == "FILTROS"


def test_knowledge_and_fipe_events_serialize_with_required_fields() -> None:
    now = datetime.now(timezone.utc)
    fipe = EventEnvelope(
        event_type="FipePriceUpdated",
        payload=FipePriceUpdatedPayload(
            generation_slug="sandero-1-0-16v-2012",
            brand_slug="renault",
            fipe_code="025142-9",
            reference_month="2026-11",
            reference_year=2012,
            fipe_price_brl=Decimal("28950.00"),
            recommended_cash_min_brl=Decimal("25500.00"),
            recommended_cash_max_brl=Decimal("27800.00"),
            updated_at=now,
        ),
    )
    fipe_json = json.loads(fipe.model_dump_json(by_alias=True))
    assert fipe_json["payload"]["fipeCode"] == "025142-9"

    knowledge = EventEnvelope(
        event_type="KnowledgeApproved",
        payload=KnowledgeApprovedPayload(
            generation_slug="sandero-1-0-16v-2012",
            brand_slug="renault",
            draft_id=uuid4(),
            approved_by="admin@conferecar.com.br",
            approved_at=now,
            pros=["Bom espaço interno"],
            cons=["Acabamento simples"],
            real_consumption=RealConsumptionEvent(urban_km_l=9.8, highway_km_l=13.4, fuel_type="FLEX"),
            chronic_defects=[
                ChronicDefectEvent(
                    title="Vazamento tampa de válvulas",
                    description="Junta resseca",
                    severity="HIGH",
                    recurrence_score=0.82,
                    source_count=5,
                    source_urls=["https://youtube.com/watch?v=aaa"],
                )
            ],
            checklist_items=[
                ChecklistItemEvent(
                    category="MOTOR_VAZAMENTOS",
                    title="Olhar tampa de válvulas",
                    inspection_instruction="Verificar marcas de óleo",
                    priority="ESSENTIAL",
                )
            ],
        ),
    )
    k_json = json.loads(knowledge.model_dump_json(by_alias=True))
    assert k_json["payload"]["realConsumption"]["urbanKmL"] == 9.8
    assert k_json["payload"]["chronicDefects"][0]["recurrenceScore"] == 0.82
