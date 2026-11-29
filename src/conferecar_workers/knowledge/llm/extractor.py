from __future__ import annotations

from typing import Protocol
import httpx

from conferecar_workers.knowledge.domain.schemas import ExtractedKnowledgeBatch


class KnowledgeExtractor(Protocol):
    """Port for extracting structured vehicle knowledge and vector embeddings."""

    def extract_structured(self, vehicle_label: str, clean_text: str) -> ExtractedKnowledgeBatch:
        ...

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        ...


class OpenAiKnowledgeExtractor:
    """OpenAI-compatible structured output + embedding client using httpx."""

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.openai.com/v1",
        llm_model: str = "gpt-4o-mini",
        embedding_model: str = "text-embedding-3-small",
        timeout_seconds: float = 45.0,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._llm_model = llm_model
        self._embedding_model = embedding_model
        self._timeout = timeout_seconds

    def extract_structured(self, vehicle_label: str, clean_text: str) -> ExtractedKnowledgeBatch:
        schema = ExtractedKnowledgeBatch.model_json_schema()
        system_prompt = (
            "Você é um engenheiro mecânico especialista em carros usados no Brasil. "
            "Extraia apenas fatos objetivos mencionados no texto sobre o modelo indicado, "
            "sem inventar defeitos ou custos."
        )
        user_prompt = f"Veículo: {vehicle_label}\n\nRelato/transcrição:\n{clean_text[:12000]}"

        payload = {
            "model": self._llm_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "extracted_knowledge_batch",
                    "strict": False,
                    "schema": schema,
                },
            },
            "temperature": 0.1,
        }
        headers = {"Authorization": f"Bearer {self._api_key}"}

        with httpx.Client(timeout=self._timeout) as client:
            response = client.post(
                f"{self._base_url}/chat/completions",
                json=payload,
                headers=headers,
            )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]

        return ExtractedKnowledgeBatch.model_validate_json(content)

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        headers = {"Authorization": f"Bearer {self._api_key}"}
        payload = {"model": self._embedding_model, "input": texts}

        with httpx.Client(timeout=self._timeout) as client:
            response = client.post(
                f"{self._base_url}/embeddings",
                json=payload,
                headers=headers,
            )
            response.raise_for_status()
            data = response.json()["data"]

        data_sorted = sorted(data, key=lambda item: item["index"])
        return [item["embedding"] for item in data_sorted]
