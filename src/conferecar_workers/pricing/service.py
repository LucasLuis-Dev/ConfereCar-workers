from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import Session

from conferecar_workers.common.events import (
    EventEnvelope,
    FipePriceUpdatedPayload,
    MaintenanceBasketItemEvent,
    MaintenanceBasketUpdatedPayload,
)
from conferecar_workers.common.logging import get_logger
from conferecar_workers.common.messaging import EventPublisher
from conferecar_workers.pricing.clients.fipe import FipeClient
from conferecar_workers.pricing.clients.mercadolivre import MercadoLivreClient
from conferecar_workers.pricing.db.models import (
    FipePriceHistory,
    MaintenanceBasketRun,
    PartCatalogQuery,
    PartPriceSample,
)
from conferecar_workers.pricing.domain.statistics import (
    calculate_fipe_cash_range,
    calculate_median,
    classify_maintenance_tier,
    filter_trusted_brand,
    remove_outliers_iqr,
)

logger = get_logger(__name__)


class PricingService:
    """Collects part prices & FIPE quotes, removes outliers and emits domain events."""

    def __init__(
        self,
        session: Session,
        ml_client: MercadoLivreClient,
        fipe_client: FipeClient,
        publisher: EventPublisher,
    ) -> None:
        self._session = session
        self._ml_client = ml_client
        self._fipe_client = fipe_client
        self._publisher = publisher

    def collect_maintenance_basket(self, brand_slug: str, generation_slug: str) -> MaintenanceBasketRun | None:
        queries = self._session.scalars(
            select(PartCatalogQuery).where(
                PartCatalogQuery.brand_slug == brand_slug,
                PartCatalogQuery.generation_slug == generation_slug,
                PartCatalogQuery.active.is_(True),
            )
        ).all()
        if not queries:
            logger.warning("No active part queries for %s/%s", brand_slug, generation_slug)
            return None

        now = datetime.now(timezone.utc)
        basket_items: list[MaintenanceBasketItemEvent] = []
        total_median = Decimal("0.00")

        for query in queries:
            listings = self._ml_client.search_parts(query.search_query)
            trusted_prices: list[Decimal] = []
            matched_listings = []

            for listing in listings:
                brand = filter_trusted_brand(listing.title, listing.brand, query.trusted_brands)
                if brand is not None:
                    trusted_prices.append(listing.price_brl)
                    matched_listings.append((listing, brand))

            valid_prices, outlier_prices = remove_outliers_iqr(trusted_prices)
            outlier_set = set(outlier_prices)

            for listing, brand in matched_listings:
                is_outlier = listing.price_brl in outlier_set
                self._session.add(
                    PartPriceSample(
                        query_id=query.id,
                        external_item_id=listing.item_id,
                        title=listing.title[:300],
                        matched_brand=brand,
                        price_brl=listing.price_brl,
                        is_outlier=is_outlier,
                        moderation_status="OUTLIER_AUTO" if is_outlier else "VALID",
                        source_url=listing.permalink,
                        collected_at=now,
                    )
                )

            if not valid_prices:
                continue

            item_median = calculate_median(valid_prices)
            total_median += item_median
            basket_items.append(
                MaintenanceBasketItemEvent(
                    part_category=query.part_category,
                    part_name=query.part_name,
                    median_price_brl=item_median,
                    min_price_brl=min(valid_prices),
                    max_price_brl=max(valid_prices),
                    sample_size=len(valid_prices),
                    trusted_brands=list(query.trusted_brands),
                )
            )

        if not basket_items:
            self._session.commit()
            return None

        tier = classify_maintenance_tier(total_median)
        run = MaintenanceBasketRun(
            brand_slug=brand_slug,
            generation_slug=generation_slug,
            total_median_brl=total_median,
            maintenance_tier=tier,
            items_json=[item.model_dump(mode="json", by_alias=True) for item in basket_items],
            published=True,
            collected_at=now,
        )
        self._session.add(run)
        self._session.commit()

        event = EventEnvelope(
            event_type="MaintenanceBasketUpdated",
            payload=MaintenanceBasketUpdatedPayload(
                generation_slug=generation_slug,
                brand_slug=brand_slug,
                total_median_brl=total_median,
                maintenance_tier=tier,
                collected_at=now,
                items=basket_items,
            ),
        )
        self._publisher.publish("pricing.maintenance-basket.updated", event)
        return run

    def sync_fipe_quote(
        self,
        brand_slug: str,
        generation_slug: str,
        brand_code: str,
        model_code: str,
        year_code: str,
    ) -> FipePriceHistory:
        quote = self._fipe_client.fetch_car_quote(brand_code, model_code, year_code)
        cash_min, cash_max = calculate_fipe_cash_range(quote.price_brl)
        now = datetime.now(timezone.utc)

        entry = FipePriceHistory(
            brand_slug=brand_slug,
            generation_slug=generation_slug,
            fipe_code=quote.fipe_code,
            reference_month=quote.reference_month,
            reference_year=quote.reference_year,
            fipe_price_brl=quote.price_brl,
            recommended_cash_min_brl=cash_min,
            recommended_cash_max_brl=cash_max,
            updated_at=now,
        )
        self._session.add(entry)
        self._session.commit()

        event = EventEnvelope(
            event_type="FipePriceUpdated",
            payload=FipePriceUpdatedPayload(
                generation_slug=generation_slug,
                brand_slug=brand_slug,
                fipe_code=quote.fipe_code,
                reference_month=quote.reference_month,
                reference_year=quote.reference_year,
                fipe_price_brl=quote.price_brl,
                recommended_cash_min_brl=cash_min,
                recommended_cash_max_brl=cash_max,
                updated_at=now,
            ),
        )
        self._publisher.publish("pricing.fipe.updated", event)
        return entry

    def publish_latest_baskets(self) -> int:
        pending = self._session.scalars(
            select(MaintenanceBasketRun).where(MaintenanceBasketRun.published.is_(False))
        ).all()
        for run in pending:
            items = [MaintenanceBasketItemEvent.model_validate(i) for i in run.items_json]
            event = EventEnvelope(
                event_type="MaintenanceBasketUpdated",
                payload=MaintenanceBasketUpdatedPayload(
                    generation_slug=run.generation_slug,
                    brand_slug=run.brand_slug,
                    total_median_brl=run.total_median_brl,
                    maintenance_tier=run.maintenance_tier,  # type: ignore[arg-type]
                    collected_at=run.collected_at,
                    items=items,
                ),
            )
            self._publisher.publish("pricing.maintenance-basket.updated", event)
            run.published = True
        self._session.commit()
        return len(pending)
