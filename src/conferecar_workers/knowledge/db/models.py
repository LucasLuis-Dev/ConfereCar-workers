from __future__ import annotations

from datetime import datetime, timezone
import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class KnowledgeBase(DeclarativeBase):
    pass


class RawSource(KnowledgeBase):
    """Collected and noise-cleaned YouTube transcript/comment or forum thread."""

    __tablename__ = "raw_sources"
    __table_args__ = {"schema": "knowledge_db"}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    brand_slug: Mapped[str] = mapped_column(String(120), nullable=False)
    generation_slug: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    external_id: Mapped[str] = mapped_column(String(160), nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    clean_text: Mapped[str] = mapped_column(Text, nullable=False)
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    claims: Mapped[list[ExtractedClaim]] = relationship(
        back_populates="raw_source", cascade="all, delete-orphan"
    )


class KnowledgeDraft(KnowledgeBase):
    """Human-in-the-loop review queue operated via Directus (PENDING_REVIEW -> APPROVED -> PUBLISHED)."""

    __tablename__ = "knowledge_drafts"
    __table_args__ = {"schema": "knowledge_db"}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    brand_slug: Mapped[str] = mapped_column(String(120), nullable=False)
    generation_slug: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING_REVIEW", index=True)
    draft_payload_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    source_urls: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    reviewed_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    clusters: Mapped[list[ConsensusCluster]] = relationship(
        back_populates="draft", cascade="all, delete-orphan"
    )


class ConsensusCluster(KnowledgeBase):
    """Semantic consensus cluster grouping equivalent defect claims."""

    __tablename__ = "consensus_clusters"
    __table_args__ = {"schema": "knowledge_db"}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    draft_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("knowledge_db.knowledge_drafts.id", ondelete="SET NULL"),
        nullable=True,
    )
    generation_slug: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    canonical_title: Mapped[str] = mapped_column(String(200), nullable=False)
    canonical_description: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    support_count: Mapped[int] = mapped_column(Integer, nullable=False)
    consensus_score: Mapped[float] = mapped_column(Float, nullable=False)
    centroid_embedding: Mapped[list[float]] = mapped_column(Vector(1536), nullable=False)

    draft: Mapped[KnowledgeDraft | None] = relationship(back_populates="clusters")
    claims: Mapped[list[ExtractedClaim]] = relationship(back_populates="cluster")


class ExtractedClaim(KnowledgeBase):
    """Individual structured claim extracted by LLM with pgvector embedding."""

    __tablename__ = "extracted_claims"
    __table_args__ = {"schema": "knowledge_db"}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    raw_source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("knowledge_db.raw_sources.id", ondelete="CASCADE"),
        nullable=False,
    )
    cluster_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("knowledge_db.consensus_clusters.id", ondelete="SET NULL"),
        nullable=True,
    )
    generation_slug: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    claim_type: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    embedding: Mapped[list[float]] = mapped_column(Vector(1536), nullable=False)

    raw_source: Mapped[RawSource] = relationship(back_populates="claims")
    cluster: Mapped[ConsensusCluster | None] = relationship(back_populates="claims")
