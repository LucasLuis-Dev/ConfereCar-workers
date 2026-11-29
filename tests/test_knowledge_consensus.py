from conferecar_workers.knowledge.domain.consensus import (
    ClaimCandidate,
    cluster_claims,
    promote_consensus_clusters,
)


def test_cluster_claims_groups_similar_embeddings_and_promotes_consensus() -> None:
    claims = [
        ClaimCandidate(
            claim_id="1",
            title="Vazamento tampa de válvulas",
            description="Junta resseca após 80 mil km",
            severity="MEDIUM",
            source_url="https://youtube.com/watch?v=aaa",
            embedding=[1.0, 0.0, 0.0],
        ),
        ClaimCandidate(
            claim_id="2",
            title="Óleo na tampa de válvulas",
            description="Crônico no motor D4D",
            severity="HIGH",
            source_url="https://reddit.com/r/carros/123",
            embedding=[0.98, 0.05, 0.0],
        ),
        ClaimCandidate(
            claim_id="3",
            title="Ruído no rolamento traseiro",
            description="Relato isolado de um dono",
            severity="LOW",
            source_url="https://youtube.com/watch?v=bbb",
            embedding=[0.0, 1.0, 0.0],
        ),
    ]

    clusters = cluster_claims(claims, similarity_threshold=0.82)
    assert len(clusters) == 2

    promoted = promote_consensus_clusters(clusters, total_sources=3, min_support=2)
    assert len(promoted) == 1
    top_cluster, score = promoted[0]
    assert top_cluster.support_count == 2
    assert top_cluster.severity == "HIGH"
    assert score == round(2 / 3, 4)
