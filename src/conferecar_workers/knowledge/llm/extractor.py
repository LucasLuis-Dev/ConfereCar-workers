from __future__ import annotations

import json
import re
import time
from typing import Protocol
import httpx

from conferecar_workers.common.logging import get_logger
from conferecar_workers.knowledge.domain.schemas import ExtractedKnowledgeBatch

logger = get_logger(__name__)

_SYSTEM_PROMPT = (
    "Você é um engenheiro mecânico especialista em carros usados no Brasil. "
    "Extraia apenas fatos objetivos mencionados no texto sobre o modelo indicado, "
    "sem inventar defeitos ou custos."
)

_JSON_FORMAT_HINT = """
Responda SOMENTE com um objeto JSON válido seguindo exatamente esta estrutura:
{
  "pros": ["string"],
  "cons": ["string"],
  "real_consumption": {
    "urban_km_l": 10.0,
    "highway_km_l": 13.5,
    "fuel_type": "FLEX"
  },
  "defects": [
    {
      "title": "string",
      "description": "string",
      "severity": "LOW | MEDIUM | HIGH | CRITICAL",
      "estimated_repair_cost_brl": 500.0
    }
  ],
  "checklist_items": [
    {
      "category": "MOTOR_VAZAMENTOS | CAMBIO | ELETRICA | SUSPENSAO_FREIOS | CARROCERIA_DOC",
      "title": "string",
      "inspection_instruction": "string",
      "priority": "ESSENTIAL | RECOMMENDED"
    }
  ]
}
Use null para real_consumption se não houver números citados no texto.
""".strip()


def _strip_markdown_fences(raw: str) -> str:
    cleaned = raw.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, flags=re.DOTALL | re.IGNORECASE)
    return match.group(1).strip() if match else cleaned


class KnowledgeExtractor(Protocol):
    """Port for extracting structured vehicle knowledge and vector embeddings."""

    def extract_structured(self, vehicle_label: str, clean_text: str) -> ExtractedKnowledgeBatch:
        ...

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        ...


class GeminiKnowledgeExtractor:
    """Google Gemini REST API structured output + 1536-dim embedding client using httpx."""

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        llm_model: str = "gemini-flash-lite-latest",
        fallback_model: str = "gemini-flash-latest",
        embedding_model: str = "gemini-embedding-001",
        embedding_dimensions: int = 1536,
        timeout_seconds: float = 45.0,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._llm_model = llm_model
        self._fallback_model = fallback_model
        self._embedding_model = embedding_model
        self._embedding_dimensions = embedding_dimensions
        self._timeout = timeout_seconds

    def _post_with_retry(self, url: str, payload: dict) -> dict:
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                with httpx.Client(timeout=self._timeout) as client:
                    response = client.post(url, params={"key": self._api_key}, json=payload)
                if response.status_code in (429, 503) and attempt < 2:
                    wait = 2 ** attempt
                    logger.warning("Gemini HTTP %s, retrying in %ss...", response.status_code, wait)
                    time.sleep(wait)
                    continue
                response.raise_for_status()
                return response.json()
            except httpx.HTTPError as exc:
                last_error = exc
                if attempt < 2:
                    time.sleep(2 ** attempt)
        assert last_error is not None
        raise last_error

    def extract_structured(self, vehicle_label: str, clean_text: str) -> ExtractedKnowledgeBatch:
        payload = {
            "system_instruction": {"parts": [{"text": f"{_SYSTEM_PROMPT}\n\n{_JSON_FORMAT_HINT}"}]},
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": (
                                f"Veículo: {vehicle_label}\n\n"
                                f"Relato/transcrição:\n{clean_text[:12000]}"
                            )
                        }
                    ],
                }
            ],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": 0.1,
            },
        }

        models_to_try = [self._llm_model]
        if self._fallback_model and self._fallback_model != self._llm_model:
            models_to_try.append(self._fallback_model)

        last_exc: Exception | None = None
        for model_name in models_to_try:
            url = f"{self._base_url}/models/{model_name}:generateContent"
            try:
                data = self._post_with_retry(url, payload)
                content = data["candidates"][0]["content"]["parts"][0]["text"]
                return ExtractedKnowledgeBatch.model_validate(json.loads(_strip_markdown_fences(content)))
            except (httpx.HTTPStatusError, KeyError, IndexError, ValueError) as exc:
                last_exc = exc
                if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in (404, 429, 503):
                    logger.warning("Model %s unavailable (%s); trying fallback...", model_name, exc.response.status_code)
                    continue
                raise
        assert last_exc is not None
        raise last_exc

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        model_ref = (
            self._embedding_model
            if self._embedding_model.startswith("models/")
            else f"models/{self._embedding_model}"
        )
        url = f"{self._base_url}/{model_ref}:batchEmbedContents"
        payload = {
            "requests": [
                {
                    "model": model_ref,
                    "content": {"parts": [{"text": text}]},
                    "outputDimensionality": self._embedding_dimensions,
                }
                for text in texts
            ]
        }
        data = self._post_with_retry(url, payload)
        return [item["values"] for item in data["embeddings"]]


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
        user_prompt = f"Veículo: {vehicle_label}\n\nRelato/transcrição:\n{clean_text[:12000]}"

        payload = {
            "model": self._llm_model,
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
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
