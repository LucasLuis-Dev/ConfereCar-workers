from __future__ import annotations

from decimal import Decimal
import json
import httpx

from conferecar_workers.common.events import FipePriceUpdatedPayload
from conferecar_workers.pricing.clients.catalog_sync import CatalogSyncClient, PricingTarget
from conferecar_workers.pricing.clients.fipe import FipeClient
from conferecar_workers.pricing.clients.mercadolivre import MercadoLivreListing
from conferecar_workers.pricing.monthly_routine import (
    MonthlyPricingRoutine,
    STANDARD_PART_TEMPLATES,
)


def test_fipe_client_v2_quote_and_history() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/v2/cars/025144-5/years":
            return httpx.Response(
                200,
                json=[
                    {"code": "2012-1", "name": "2012 Gasolina"},
                    {"code": "2013-1", "name": "2013 Gasolina"},
                ],
            )
        if path == "/api/v2/cars/025144-5/years/2012-1":
            assert request.headers.get("X-Subscription-Token") == "tok-123"
            return httpx.Response(
                200,
                json={
                    "codeFipe": "025144-5",
                    "referenceMonth": "janeiro de 2027",
                    "modelYear": 2012,
                    "price": "R$ 28.600,00",
                },
            )
        if path == "/api/v2/cars/025144-5/years/2012-1/history":
            return httpx.Response(
                200,
                json={
                    "priceHistory": [
                        {"month": "dezembro de 2026", "price": "R$ 28.950,00"},
                        {"month": "janeiro de 2027", "price": "R$ 28.600,00"},
                    ]
                },
            )
        return httpx.Response(404)

    client = FipeClient(
        v2_base_url="https://fipe.example/api/v2",
        api_token="tok-123",
        transport=httpx.MockTransport(handler),
    )

    quote = client.fetch_quote_by_fipe_code("025144-5", 2012)
    assert quote.fipe_code == "025144-5"
    assert quote.reference_month == "janeiro de 2027"
    assert quote.price_brl == Decimal("28600.00")

    history = client.fetch_history_by_fipe_code("025144-5", 2012)
    assert len(history) == 2
    assert history[0].price_brl == Decimal("28950.00")


def test_catalog_sync_client_sends_secret_header_and_payload() -> None:
    captured: list[tuple[str, str, dict | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("X-Worker-Secret") == "sync-secret"
        body = json.loads(request.content.decode()) if request.content else None
        captured.append((request.method, request.url.path, body))
        if request.method == "GET":
            return httpx.Response(
                200,
                json=[
                    {
                        "generationId": "11111111-1111-1111-1111-111111111111",
                        "brandSlug": "renault",
                        "brandName": "Renault",
                        "modelName": "Sandero",
                        "generationSlug": "sandero-1-0-16v-2012",
                        "displayName": "Sandero 1.0 16V",
                        "yearStart": 2011,
                        "yearEnd": 2014,
                        "fipeCode": "025144-5",
                        "fipeReferenceYear": 2012,
                        "fipePriceBrl": 28950.00,
                        "basketPartCategories": ["FILTROS", "VELAS"],
                    }
                ],
            )
        return httpx.Response(200, json={"status": "updated"})

    client = CatalogSyncClient(
        base_url="https://api.example",
        sync_secret="sync-secret",
        transport=httpx.MockTransport(handler),
    )

    targets = client.list_targets()
    assert len(targets) == 1
    assert targets[0].fipe_code == "025144-5"

    client.push_fipe_update(
        FipePriceUpdatedPayload(
            generation_slug="sandero-1-0-16v-2012",
            brand_slug="renault",
            fipe_code="025144-5",
            reference_month="janeiro de 2027",
            reference_year=2012,
            fipe_price_brl=Decimal("28600.00"),
            recommended_cash_min_brl=Decimal("25200.00"),
            recommended_cash_max_brl=Decimal("27500.00"),
            updated_at="2027-01-05T06:00:00Z",  # type: ignore[arg-type]
        )
    )
    assert captured[1][0] == "POST"
    assert captured[1][1] == "/api/v1/internal/pricing/fipe"
    assert captured[1][2]["eventId"]
    assert captured[1][2]["fipePriceBrl"] == "28600.00"


class _FakeSyncClient:
    def __init__(self, targets: list[PricingTarget]) -> None:
        self._targets = targets
        self.fipe_pushes: list[FipePriceUpdatedPayload] = []
        self.basket_pushes = []

    def list_targets(self) -> list[PricingTarget]:
        return self._targets

    def push_fipe_update(self, payload: FipePriceUpdatedPayload, correlation_id=None) -> None:
        self.fipe_pushes.append(payload)

    def push_basket_update(self, payload, correlation_id=None) -> None:
        self.basket_pushes.append(payload)


class _FakeFipeClient:
    def __init__(self, fail_codes: set[str] | None = None) -> None:
        self._fail_codes = fail_codes or set()

    def fetch_quote_by_fipe_code(self, fipe_code: str, reference_year: int):
        if fipe_code in self._fail_codes:
            raise RuntimeError("upstream timeout")
        from conferecar_workers.pricing.clients.fipe import FipeQuote

        return FipeQuote(
            fipe_code=fipe_code,
            reference_month="janeiro de 2027",
            reference_year=reference_year,
            price_brl=Decimal("30000.00"),
        )

    def fetch_history_by_fipe_code(self, fipe_code: str, reference_year: int):
        return []


class _FakeMlClient:
    def __init__(self, enough_categories: bool = True) -> None:
        self._enough = enough_categories

    def search_parts(self, query: str) -> list[MercadoLivreListing]:
        if not self._enough:
            return []
        for template in STANDARD_PART_TEMPLATES:
            if query.startswith(template.search_keyword):
                brand = template.trusted_brands[0]
                return [
                    MercadoLivreListing("MLB1", f"{brand} item 1", brand, Decimal("200.00"), "https://ml/1"),
                    MercadoLivreListing("MLB2", f"{brand} item 2", brand, Decimal("210.00"), "https://ml/2"),
                    MercadoLivreListing("MLB3", f"{brand} item 3", brand, Decimal("220.00"), "https://ml/3"),
                ]
        return []


def _sample_target(slug: str, fipe_code: str) -> PricingTarget:
    return PricingTarget(
        generation_id="11111111-1111-1111-1111-111111111111",
        brand_slug="renault",
        brand_name="Renault",
        model_name="Sandero",
        generation_slug=slug,
        display_name="Sandero 1.0",
        year_start=2012,
        year_end=2014,
        fipe_code=fipe_code,
        fipe_reference_year=2012,
        fipe_price_brl=Decimal("28950.00"),
        basket_part_categories=("FILTROS",),
    )


def test_monthly_routine_updates_both_and_tolerates_partial_failure() -> None:
    sync = _FakeSyncClient([_sample_target("ok-car", "001"), _sample_target("bad-car", "002")])
    routine = MonthlyPricingRoutine(
        catalog_sync=sync,  # type: ignore[arg-type]
        fipe_client=_FakeFipeClient(fail_codes={"002"}),  # type: ignore[arg-type]
        ml_client=_FakeMlClient(enough_categories=True),  # type: ignore[arg-type]
    )

    summary = routine.run(mode="all", delay_seconds=0, dry_run=False)
    assert summary.total_targets == 2
    assert summary.fipe_updated == 1
    assert summary.fipe_failed == 1
    assert summary.baskets_updated == 2
    assert len(sync.fipe_pushes) == 1
    assert len(sync.basket_pushes) == 2


def test_monthly_routine_dry_run_and_incomplete_basket_guard() -> None:
    sync = _FakeSyncClient([_sample_target("ok-car", "001")])
    routine = MonthlyPricingRoutine(
        catalog_sync=sync,  # type: ignore[arg-type]
        fipe_client=_FakeFipeClient(),  # type: ignore[arg-type]
        ml_client=_FakeMlClient(enough_categories=False),  # type: ignore[arg-type]
    )

    summary = routine.run(mode="all", delay_seconds=0, dry_run=True)
    assert summary.fipe_updated == 1
    assert summary.baskets_skipped == 1
    assert summary.baskets_updated == 0
    assert sync.fipe_pushes == []
    assert sync.basket_pushes == []
