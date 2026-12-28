import typer

from conferecar_workers.common.config import get_settings
from conferecar_workers.common.messaging import RabbitMqEventPublisher
from conferecar_workers.pricing.clients.catalog_sync import CatalogSyncClient
from conferecar_workers.pricing.clients.fipe import FipeClient
from conferecar_workers.pricing.clients.mercadolivre import MercadoLivreClient
from conferecar_workers.pricing.db.session import get_pricing_session
from conferecar_workers.pricing.monthly_routine import MonthlyPricingRoutine
from conferecar_workers.pricing.service import PricingService

app = typer.Typer(help="ConfereCar Pricing Worker CLI (Mercado Livre + FIPE).")


def _build_service() -> tuple[PricingService, object]:
    settings = get_settings()
    session = get_pricing_session()
    service = PricingService(
        session=session,
        ml_client=MercadoLivreClient(
            base_url=settings.mercadolivre_base_url,
            access_token=settings.mercadolivre_access_token,
        ),
        fipe_client=FipeClient(
            base_url=settings.fipe_base_url,
            v2_base_url=settings.fipe_v2_base_url,
            api_token=settings.fipe_api_token,
        ),
        publisher=RabbitMqEventPublisher(
            amqp_url=settings.rabbitmq_url,
            exchange=settings.rabbitmq_events_exchange,
        ),
    )
    return service, session


@app.command("collect-basket")
def collect_basket(brand_slug: str, generation_slug: str) -> None:
    """Collect trusted part listings and emit MaintenanceBasketUpdated."""
    service, session = _build_service()
    try:
        run = service.collect_maintenance_basket(brand_slug, generation_slug)
        if run is None:
            typer.echo(f"No valid basket generated for {brand_slug}/{generation_slug}.")
        else:
            typer.echo(f"Basket consolidated: R$ {run.total_median_brl} ({run.maintenance_tier})")
    finally:
        session.close()


@app.command("sync-fipe")
def sync_fipe(
    brand_slug: str,
    generation_slug: str,
    brand_code: str,
    model_code: str,
    year_code: str,
) -> None:
    """Fetch FIPE quote and emit FipePriceUpdated."""
    service, session = _build_service()
    try:
        entry = service.sync_fipe_quote(brand_slug, generation_slug, brand_code, model_code, year_code)
        typer.echo(
            f"FIPE {entry.fipe_code}: R$ {entry.fipe_price_brl} "
            f"(à vista: R$ {entry.recommended_cash_min_brl} - R$ {entry.recommended_cash_max_brl})"
        )
    finally:
        session.close()


@app.command("publish-latest")
def publish_latest() -> None:
    """Publish any unpublished MaintenanceBasketRun records to RabbitMQ."""
    service, session = _build_service()
    try:
        count = service.publish_latest_baskets()
        typer.echo(f"Published {count} maintenance basket event(s).")
    finally:
        session.close()


@app.command("run-monthly")
def run_monthly(
    mode: str = typer.Option("all", help="Sync mode: all, fipe, or basket."),
    limit: int | None = typer.Option(None, help="Optional max number of vehicles to process."),
    delay_seconds: float = typer.Option(1.2, help="Delay between vehicles to respect rate limits."),
    dry_run: bool = typer.Option(False, help="Fetch and calculate without pushing updates to API."),
) -> None:
    """Run monthly FIPE and maintenance basket sync directly against ConfereCar-api."""
    settings = get_settings()
    if not settings.worker_sync_secret:
        typer.echo("Error: WORKER_SYNC_SECRET is required to run monthly sync.", err=True)
        raise typer.Exit(code=2)

    routine = MonthlyPricingRoutine(
        catalog_sync=CatalogSyncClient(
            base_url=settings.catalog_api_base_url,
            sync_secret=settings.worker_sync_secret,
        ),
        fipe_client=FipeClient(
            base_url=settings.fipe_base_url,
            v2_base_url=settings.fipe_v2_base_url,
            api_token=settings.fipe_api_token,
        ),
        ml_client=MercadoLivreClient(
            base_url=settings.mercadolivre_base_url,
            access_token=settings.mercadolivre_access_token,
        ),
    )
    summary = routine.run(
        mode=mode,
        limit=limit,
        delay_seconds=delay_seconds,
        dry_run=dry_run,
    )
    typer.echo(
        f"Monthly pricing sync completed (dry_run={dry_run}, mode={mode}): "
        f"targets={summary.total_targets}, "
        f"fipe_updated={summary.fipe_updated}, fipe_failed={summary.fipe_failed}, "
        f"baskets_updated={summary.baskets_updated}, baskets_skipped={summary.baskets_skipped}, "
        f"baskets_failed={summary.baskets_failed}"
    )
    for err in summary.errors[:20]:
        typer.echo(f"  - {err}", err=True)

    succeeded = summary.fipe_updated + summary.baskets_updated
    failed = summary.fipe_failed + summary.baskets_failed
    if summary.total_targets > 0 and succeeded == 0 and failed > 0:
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
