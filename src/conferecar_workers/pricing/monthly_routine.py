from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
import time
import uuid

from conferecar_workers.common.events import (
    FipePriceUpdatedPayload,
    MaintenanceBasketItemEvent,
    MaintenanceBasketUpdatedPayload,
)
from conferecar_workers.common.logging import get_logger
from conferecar_workers.pricing.clients.catalog_sync import CatalogSyncClient, PricingTarget
from conferecar_workers.pricing.clients.fipe import FipeClient
from conferecar_workers.pricing.clients.mercadolivre import MercadoLivreClient
from conferecar_workers.pricing.domain.statistics import (
    calculate_fipe_cash_range,
    calculate_median,
    classify_maintenance_tier,
    filter_trusted_brand,
    remove_outliers_iqr,
)

logger = get_logger(__name__)

MIN_VALID_BASKET_CATEGORIES = 4


@dataclass(frozen=True)
class PartTemplate:
    category: str
    part_name: str
    search_keyword: str
    trusted_brands: tuple[str, ...]


STANDARD_PART_TEMPLATES: tuple[PartTemplate, ...] = (
    PartTemplate(
        category="FILTROS",
        part_name="Kit filtros (óleo, ar, combustível, cabine)",
        search_keyword="kit filtros revisao",
        trusted_brands=("Tecfil", "Mahle", "Mann", "Wega", "Fram"),
    ),
    PartTemplate(
        category="VELAS",
        part_name="Jogo 4 velas de ignição",
        search_keyword="jogo velas ignicao",
        trusted_brands=("NGK", "Bosch", "Denso"),
    ),
    PartTemplate(
        category="PASTILHAS_FREIO",
        part_name="Jogo pastilhas dianteiras",
        search_keyword="pastilha freio dianteira",
        trusted_brands=("Cobreq", "TRW", "Bosch", "Fras-le", "Jurid"),
    ),
    PartTemplate(
        category="AMORTECEDORES",
        part_name="Par amortecedores dianteiros",
        search_keyword="par amortecedor dianteiro",
        trusted_brands=("Cofap", "Monroe", "KYB", "Nakata"),
    ),
    PartTemplate(
        category="KIT_EMBREAGEM",
        part_name="Kit embreagem / revisão câmbio",
        search_keyword="kit embreagem",
        trusted_brands=("LuK", "Sachs", "Valeo"),
    ),
    PartTemplate(
        category="CORREIAS",
        part_name="Kit correia dentada + tensor",
        search_keyword="kit correia dentada",
        trusted_brands=("Gates", "Contitech", "Dayco", "SKF"),
    ),
)


@dataclass
class MonthlyRoutineSummary:
    total_targets: int = 0
    fipe_updated: int = 0
    fipe_failed: int = 0
    baskets_updated: int = 0
    baskets_skipped: int = 0
    baskets_failed: int = 0
    errors: list[str] = field(default_factory=list)


class MonthlyPricingRoutine:
    """Orchestrates monthly FIPE + maintenance basket refreshes directly against ConfereCar-api."""

    def __init__(
        self,
        catalog_sync: CatalogSyncClient,
        fipe_client: FipeClient,
        ml_client: MercadoLivreClient,
    ) -> None:
        self._catalog_sync = catalog_sync
        self._fipe_client = fipe_client
        self._ml_client = ml_client

    def run(
        self,
        mode: str = "all",
        limit: int | None = None,
        delay_seconds: float = 1.2,
        dry_run: bool = False,
        targets: list[PricingTarget] | None = None,
    ) -> MonthlyRoutineSummary:
        if mode not in ("all", "fipe", "basket"):
            raise ValueError(f"Unsupported mode: {mode}")

        resolved_targets = list(targets) if targets is not None else self._catalog_sync.list_targets()
        if limit is not None and limit > 0:
            resolved_targets = resolved_targets[:limit]

        summary = MonthlyRoutineSummary(total_targets=len(resolved_targets))
        correlation_id = uuid.uuid4()

        for idx, target in enumerate(resolved_targets):
            if mode in ("all", "fipe"):
                self._sync_target_fipe(target, correlation_id, dry_run, summary)
            if mode in ("all", "basket"):
                self._sync_target_basket(target, correlation_id, dry_run, summary)
            if delay_seconds > 0 and idx < len(resolved_targets) - 1:
                time.sleep(delay_seconds)

        return summary

    def _sync_target_fipe(
        self,
        target: PricingTarget,
        correlation_id: uuid.UUID,
        dry_run: bool,
        summary: MonthlyRoutineSummary,
    ) -> None:
        if not target.fipe_code or target.fipe_reference_year is None:
            summary.fipe_failed += 1
            summary.errors.append(f"FIPE missing metadata: {target.brand_slug}/{target.generation_slug}")
            return

        try:
            quote = self._fipe_client.fetch_quote_by_fipe_code(
                target.fipe_code,
                target.fipe_reference_year,
            )
            cash_min, cash_max = calculate_fipe_cash_range(quote.price_brl)
            now = datetime.now(timezone.utc)
            payload = FipePriceUpdatedPayload(
                generation_slug=target.generation_slug,
                brand_slug=target.brand_slug,
                fipe_code=quote.fipe_code,
                reference_month=quote.reference_month,
                reference_year=quote.reference_year,
                fipe_price_brl=quote.price_brl,
                recommended_cash_min_brl=cash_min,
                recommended_cash_max_brl=cash_max,
                updated_at=now,
            )
            if not dry_run:
                self._catalog_sync.push_fipe_update(payload, correlation_id=correlation_id)
                for entry in self._fipe_client.fetch_history_by_fipe_code(
                    target.fipe_code,
                    target.fipe_reference_year,
                ):
                    if entry.reference_month.lower() == quote.reference_month.lower():
                        continue
                    h_min, h_max = calculate_fipe_cash_range(entry.price_brl)
                    self._catalog_sync.push_fipe_update(
                        FipePriceUpdatedPayload(
                            generation_slug=target.generation_slug,
                            brand_slug=target.brand_slug,
                            fipe_code=quote.fipe_code,
                            reference_month=entry.reference_month,
                            reference_year=quote.reference_year,
                            fipe_price_brl=entry.price_brl,
                            recommended_cash_min_brl=h_min,
                            recommended_cash_max_brl=h_max,
                            updated_at=now,
                        ),
                        correlation_id=correlation_id,
                    )
            summary.fipe_updated += 1
        except Exception as exc:  # noqa: BLE001
            summary.fipe_failed += 1
            msg = f"FIPE failed {target.brand_slug}/{target.generation_slug}: {exc}"
            logger.warning(msg)
            summary.errors.append(msg)

    def _sync_target_basket(
        self,
        target: PricingTarget,
        correlation_id: uuid.UUID,
        dry_run: bool,
        summary: MonthlyRoutineSummary,
    ) -> None:
        try:
            basket_items: list[MaintenanceBasketItemEvent] = []
            total_median = Decimal("0.00")

            for template in STANDARD_PART_TEMPLATES:
                query = f"{template.search_keyword} {target.brand_name} {target.model_name} {target.year_start}"
                listings = self._ml_client.search_parts(query)
                trusted_prices: list[Decimal] = []

                for listing in listings:
                    matched = filter_trusted_brand(listing.title, listing.brand, template.trusted_brands)
                    if matched is not None and listing.price_brl > 0:
                        trusted_prices.append(listing.price_brl)

                valid_prices, _ = remove_outliers_iqr(trusted_prices)
                if not valid_prices:
                    continue

                item_median = calculate_median(valid_prices)
                total_median += item_median
                basket_items.append(
                    MaintenanceBasketItemEvent(
                        part_category=template.category,
                        part_name=template.part_name,
                        median_price_brl=item_median,
                        min_price_brl=min(valid_prices),
                        max_price_brl=max(valid_prices),
                        sample_size=len(valid_prices),
                        trusted_brands=list(template.trusted_brands),
                    )
                )

            if len(basket_items) < MIN_VALID_BASKET_CATEGORIES:
                summary.baskets_skipped += 1
                logger.info(
                    "Basket skipped for %s/%s (only %d/%d valid categories)",
                    target.brand_slug,
                    target.generation_slug,
                    len(basket_items),
                    len(STANDARD_PART_TEMPLATES),
                )
                return

            tier = classify_maintenance_tier(total_median)
            payload = MaintenanceBasketUpdatedPayload(
                generation_slug=target.generation_slug,
                brand_slug=target.brand_slug,
                total_median_brl=total_median,
                maintenance_tier=tier,
                collected_at=datetime.now(timezone.utc),
                items=basket_items,
            )
            if not dry_run:
                self._catalog_sync.push_basket_update(payload, correlation_id=correlation_id)
            summary.baskets_updated += 1
        except Exception as exc:  # noqa: BLE001
            summary.baskets_failed += 1
            msg = f"Basket failed {target.brand_slug}/{target.generation_slug}: {exc}"
            logger.warning(msg)
            summary.errors.append(msg)
