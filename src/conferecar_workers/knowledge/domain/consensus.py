from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Sequence


@dataclass(frozen=True)
class ClaimCandidate:
    """Single extracted defect/claim with its embedding vector and provenance."""

    claim_id: str
    title: str
    description: str
    severity: str
    source_url: str
    embedding: list[float]


@dataclass
class SemanticCluster:
    """Group of semantically equivalent claims aggregated by consensus."""

    canonical_title: str
    canonical_description: str
    severity: str
    claims: list[ClaimCandidate] = field(default_factory=list)
    centroid: list[float] = field(default_factory=list)

    @property
    def support_count(self) -> int:
        return len({c.source_url for c in self.claims})

    @property
    def source_urls(self) -> list[str]:
        return sorted({c.source_url for c in self.claims})


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    """Compute cosine similarity between two equal-length vectors."""
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _mean_vector(vectors: list[list[float]]) -> list[float]:
    dim = len(vectors[0])
    count = len(vectors)
    return [sum(v[i] for v in vectors) / count for i in range(dim)]


_SEVERITY_RANK = {"LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}


def cluster_claims(
    claims: Sequence[ClaimCandidate],
    similarity_threshold: float = 0.82,
) -> list[SemanticCluster]:
    """Group claims whose embeddings exceed similarity_threshold against a cluster centroid."""
    clusters: list[SemanticCluster] = []

    for claim in claims:
        best_cluster: SemanticCluster | None = None
        best_sim = -1.0

        for cluster in clusters:
            sim = cosine_similarity(claim.embedding, cluster.centroid)
            if sim >= similarity_threshold and sim > best_sim:
                best_sim = sim
                best_cluster = cluster

        if best_cluster is None:
            clusters.append(
                SemanticCluster(
                    canonical_title=claim.title,
                    canonical_description=claim.description,
                    severity=claim.severity,
                    claims=[claim],
                    centroid=list(claim.embedding),
                )
            )
        else:
            best_cluster.claims.append(claim)
            best_cluster.centroid = _mean_vector([c.embedding for c in best_cluster.claims])
            if _SEVERITY_RANK.get(claim.severity, 0) > _SEVERITY_RANK.get(best_cluster.severity, 0):
                best_cluster.severity = claim.severity

    return clusters


def promote_consensus_clusters(
    clusters: Sequence[SemanticCluster],
    total_sources: int,
    min_support: int = 2,
) -> list[tuple[SemanticCluster, float]]:
    """
    Filter clusters meeting minimum distinct-source support and compute normalized consensus score.

    Returns list of (cluster, recurrence_score) ordered by support_count descending.
    """
    if total_sources <= 0:
        return []

    promoted: list[tuple[SemanticCluster, float]] = []
    for cluster in clusters:
        support = cluster.support_count
        if support >= min_support:
            score = round(min(1.0, support / total_sources), 4)
            promoted.append((cluster, score))

    promoted.sort(key=lambda item: (item[0].support_count, item[1]), reverse=True)
    return promoted
