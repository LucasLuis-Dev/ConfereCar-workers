from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import uuid
import httpx

from conferecar_workers.common.events import (
    FipePriceUpdatedPayload,
    MaintenanceBasketUpdatedPayload,
)


@dataclass(frozen=True)
class PricingTarget:
    """Published vehicle target returned by ConfereCar-api internal sync endpoint."""

    generation_id: str
    brand_slug: str
    brand_name: str
    model_name: str
    generation_slug: str
    display_name: str
    year_start: int
    year_end: int
    fipe_code: str | None
    fipe_reference_year: int | None
    fipe_price_brl: Decimal | None
    basket_part_categories: tuple[str, ...]


class CatalogSyncClient:
    """HTTP client that syncs pricing updates directly with ConfereCar-api."""

    def __init__(
        self,
        base_url: str,
        sync_secret: str,
        timeout_seconds: float = 30.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._sync_secret = sync_secret
        self._timeout = timeout_seconds
        self._transport = transport

    def _client(self) -> httpx.Client:
        return httpx.Client(
            timeout=self._timeout,
            transport=self._transport,
            headers={"X-Worker-Secret": self._sync_secret},
        )

    def list_targets(self) -> list[PricingTarget]:
        with self._client() as client:
            response = client.get(f"{self._base_url}/api/v1/internal/pricing/targets")
            response.raise_for_status()
            rows = response.json()

        targets: list[PricingTarget] = []
        for raw in rows:
            price = raw.get("fipePriceBrl")
            targets.append(
                PricingTarget(
                    generation_id=str(raw["generationId"]),
                    brand_slug=str(raw["brandSlug"]),
                    brand_name=str(raw["brandName"]),
                    model_name=str(raw["modelName"]),
                    generation_slug=str(raw["generationSlug"]),
                    display_name=str(raw["displayName"]),
                    year_start=int(raw["yearStart"]),
                    year_end=int(raw["yearEnd"]),
                    fipe_code=str(raw["fipeCode"]) if raw.get("fipeCode") else None,
                    fipe_reference_year=(
                        int(raw["fipeReferenceYear"]) if raw.get("fipeReferenceYear") is not None else None
                    ),
                    fipe_price_brl=Decimal(str(price)) if price is not None else None,
                    basket_part_categories=tuple(raw.get("basketPartCategories") or []),
                )
            )
        return targets

    def push_fipe_update(
        self,
        payload: FipePriceUpdatedPayload,
        event_id: uuid.UUID | None = None,
        correlation_id: uuid.UUID | None = None,
    ) -> None:
        body = payload.model_dump(mode="json", by_alias=True)
        body["eventId"] = str(event_id or uuid.uuid4())
        body["correlationId"] = str(correlation_id or uuid.uuid4())
        with self._client() as client:
            response = client.post(f"{self._base_url}/api/v1/internal/pricing/fipe", json=body)
            response.raise_for_status()

    def push_basket_update(
        self,
        payload: MaintenanceBasketUpdatedPayload,
        event_id: uuid.UUID | None = None,
        correlation_id: uuid.UUID | None = None,
    ) -> None:
        body = payload.model_dump(mode="json", by_alias=True)
        body["eventId"] = str(event_id or uuid.uuid4())
        body["correlationId"] = str(correlation_id or uuid.uuid4())
        with self._client() as client:
            response = client.post(
                f"{self._base_url}/api/v1/internal/pricing/maintenance-basket",
                json=body,
            )
            response.raise_for_status()
