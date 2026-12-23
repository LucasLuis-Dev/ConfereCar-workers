import json
from unittest.mock import MagicMock, patch

from conferecar_workers.knowledge.llm.extractor import GeminiKnowledgeExtractor


def test_gemini_extract_structured_parses_json_and_strips_fences() -> None:
    sample_output = {
        "pros": ["Espaço interno generoso"],
        "cons": ["Acabamento simples"],
        "real_consumption": {"urban_km_l": 9.8, "highway_km_l": 13.4, "fuel_type": "FLEX"},
        "defects": [
            {
                "title": "Vazamento tampa de válvulas",
                "description": "Junta resseca com o tempo",
                "severity": "MEDIUM",
                "estimated_repair_cost_brl": 380.0,
            }
        ],
        "checklist_items": [
            {
                "category": "MOTOR_VAZAMENTOS",
                "title": "Checar tampa de válvulas",
                "inspection_instruction": "Observar manchas de óleo",
                "priority": "ESSENTIAL",
            }
        ],
    }

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.raise_for_status = MagicMock()
    mock_response.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [{"text": f"```json\n{json.dumps(sample_output)}\n```"}]
                }
            }
        ]
    }

    extractor = GeminiKnowledgeExtractor(api_key="test-key")
    with patch("httpx.Client") as mock_client_cls:
        mock_client_cls.return_value.__enter__.return_value.post.return_value = mock_response
        batch = extractor.extract_structured("Sandero 1.0", "Texto limpo")

    assert batch.pros == ["Espaço interno generoso"]
    assert batch.defects[0].title == "Vazamento tampa de válvulas"
    assert batch.real_consumption is not None
    assert batch.real_consumption.urban_km_l == 9.8


def test_gemini_embed_texts_returns_requested_vectors() -> None:
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.raise_for_status = MagicMock()
    mock_response.json.return_value = {
        "embeddings": [
            {"values": [0.1] * 4},
            {"values": [0.2] * 4},
        ]
    }

    extractor = GeminiKnowledgeExtractor(api_key="test-key", embedding_dimensions=4)
    with patch("httpx.Client") as mock_client_cls:
        mock_client_cls.return_value.__enter__.return_value.post.return_value = mock_response
        vectors = extractor.embed_texts(["a", "b"])

    assert len(vectors) == 2
    assert vectors[0] == [0.1] * 4
    assert vectors[1] == [0.2] * 4
