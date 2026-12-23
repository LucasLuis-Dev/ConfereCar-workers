from __future__ import annotations

from datetime import datetime, timezone
import uuid
from sqlalchemy import select
from sqlalchemy.orm import Session

from conferecar_workers.common.events import (
    ChecklistItemEvent,
    ChronicDefectEvent,
    EventEnvelope,
    KnowledgeApprovedPayload,
    RealConsumptionEvent,
)
from conferecar_workers.common.logging import get_logger
from conferecar_workers.common.messaging import EventPublisher
from conferecar_workers.knowledge.collectors.youtube import CollectedSource
from conferecar_workers.knowledge.db.models import (
    ConsensusCluster,
    ExtractedClaim,
    KnowledgeDraft,
    RawSource,
)
from conferecar_workers.knowledge.domain.consensus import (
    ClaimCandidate,
    cluster_claims,
    promote_consensus_clusters,
)
from conferecar_workers.knowledge.domain.schemas import (
    ApprovedKnowledgeDraftPayload,
    DraftDefectItem,
    ExtractedChecklistSchema,
    ExtractedConsumptionSchema,
)
from conferecar_workers.knowledge.llm.extractor import KnowledgeExtractor

logger = get_logger(__name__)


class KnowledgePipelineService:
    """Runs ETL + LLM extraction + pgvector consensus clustering + HITL publishing."""

    def __init__(
        self,
        session: Session,
        extractor: KnowledgeExtractor | None,
        publisher: EventPublisher,
    ) -> None:
        self._session = session
        self._extractor = extractor
        self._publisher = publisher

    def run_pipeline(
        self,
        brand_slug: str,
        generation_slug: str,
        vehicle_label: str,
        sources: list[CollectedSource],
        min_support: int = 2,
    ) -> KnowledgeDraft | None:
        if self._extractor is None:
            raise RuntimeError("GEMINI_API_KEY or OPENAI_API_KEY is required to run the LLM extraction pipeline.")
        if not sources:
            return None

        all_pros: list[str] = []
        all_cons: list[str] = []
        all_checklist: list[ExtractedChecklistSchema] = []
        consumption_sample: ExtractedConsumptionSchema | None = None
        candidates: list[ClaimCandidate] = []
        source_records: dict[str, RawSource] = {}

        for src in sources:
            raw_row = RawSource(
                brand_slug=brand_slug,
                generation_slug=generation_slug,
                source_type=src.source_type,
                external_id=src.external_id,
                source_url=src.source_url,
                clean_text=src.clean_text,
            )
            self._session.add(raw_row)
            self._session.flush()
            source_records[str(raw_row.id)] = raw_row

            batch = self._extractor.extract_structured(vehicle_label, src.clean_text)
            all_pros.extend(batch.pros)
            all_cons.extend(batch.cons)
            all_checklist.extend(batch.checklist_items)
            if consumption_sample is None and batch.real_consumption is not None:
                consumption_sample = batch.real_consumption

            if batch.defects:
                defect_texts = [f"{d.title}: {d.description}" for d in batch.defects]
                embeddings = self._extractor.embed_texts(defect_texts)
                for defect, emb in zip(batch.defects, embeddings):
                    claim_id = str(uuid.uuid4())
                    self._session.add(
                        ExtractedClaim(
                            id=uuid.UUID(claim_id),
                            raw_source_id=raw_row.id,
                            generation_slug=generation_slug,
                            claim_type="DEFECT",
                            title=defect.title[:200],
                            summary=defect.description,
                            severity=defect.severity,
                            embedding=emb,
                        )
                    )
                    candidates.append(
                        ClaimCandidate(
                            claim_id=claim_id,
                            title=defect.title,
                            description=defect.description,
                            severity=defect.severity,
                            source_url=src.source_url,
                            embedding=emb,
                        )
                    )

        clusters = cluster_claims(candidates)
        promoted = promote_consensus_clusters(clusters, total_sources=len(sources), min_support=min_support)

        draft_defects = [
            DraftDefectItem(
                title=cluster.canonical_title,
                description=cluster.canonical_description,
                severity=cluster.severity,  # type: ignore[arg-type]
                recurrence_score=score,
                source_count=cluster.support_count,
                source_urls=cluster.source_urls,
            )
            for cluster, score in promoted
        ]

        draft_payload = ApprovedKnowledgeDraftPayload(
            pros=list(dict.fromkeys(all_pros))[:6],
            cons=list(dict.fromkeys(all_cons))[:6],
            real_consumption=consumption_sample,
            chronic_defects=draft_defects,
            checklist_items=all_checklist[:10],
        )

        draft = KnowledgeDraft(
            brand_slug=brand_slug,
            generation_slug=generation_slug,
            status="PENDING_REVIEW",
            draft_payload_json=draft_payload.model_dump(mode="json"),
            source_urls=sorted({s.source_url for s in sources}),
        )
        self._session.add(draft)
        self._session.flush()

        for cluster, score in promoted:
            cluster_row = ConsensusCluster(
                draft_id=draft.id,
                generation_slug=generation_slug,
                canonical_title=cluster.canonical_title[:200],
                canonical_description=cluster.canonical_description,
                severity=cluster.severity,
                support_count=cluster.support_count,
                consensus_score=score,
                centroid_embedding=cluster.centroid,
            )
            self._session.add(cluster_row)

        self._session.commit()
        logger.info("Created PENDING_REVIEW draft id=%s for %s/%s", draft.id, brand_slug, generation_slug)
        return draft

    def publish_approved_drafts(self) -> int:
        approved_drafts = self._session.scalars(
            select(KnowledgeDraft).where(KnowledgeDraft.status == "APPROVED")
        ).all()

        for draft in approved_drafts:
            parsed = ApprovedKnowledgeDraftPayload.model_validate(draft.draft_payload_json)
            approved_at = draft.reviewed_at or datetime.now(timezone.utc)

            consumption_event = (
                RealConsumptionEvent(
                    urban_km_l=parsed.real_consumption.urban_km_l,
                    highway_km_l=parsed.real_consumption.highway_km_l,
                    fuel_type=parsed.real_consumption.fuel_type,
                )
                if parsed.real_consumption is not None
                else None
            )

            event = EventEnvelope(
                event_type="KnowledgeApproved",
                payload=KnowledgeApprovedPayload(
                    generation_slug=draft.generation_slug,
                    brand_slug=draft.brand_slug,
                    draft_id=draft.id,
                    approved_by=draft.reviewed_by or "curadoria@conferecar.com.br",
                    approved_at=approved_at,
                    pros=parsed.pros,
                    cons=parsed.cons,
                    real_consumption=consumption_event,
                    chronic_defects=[
                        ChronicDefectEvent(
                            title=d.title,
                            description=d.description,
                            severity=d.severity,
                            recurrence_score=d.recurrence_score,
                            estimated_repair_cost_brl=d.estimated_repair_cost_brl,
                            source_count=d.source_count,
                            source_urls=d.source_urls,
                        )
                        for d in parsed.chronic_defects
                    ],
                    checklist_items=[
                        ChecklistItemEvent(
                            category=c.category,
                            title=c.title,
                            inspection_instruction=c.inspection_instruction,
                            priority=c.priority,
                        )
                        for c in parsed.checklist_items
                    ],
                ),
            )
            self._publisher.publish("knowledge.approved", event)
            draft.status = "PUBLISHED"

        self._session.commit()
        return len(approved_drafts)
