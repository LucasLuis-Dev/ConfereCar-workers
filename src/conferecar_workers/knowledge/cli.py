import typer

from conferecar_workers.common.config import get_settings
from conferecar_workers.common.messaging import RabbitMqEventPublisher
from conferecar_workers.knowledge.collectors.reddit import RedditCollector
from conferecar_workers.knowledge.collectors.youtube import YouTubeCollector
from conferecar_workers.knowledge.db.session import get_knowledge_session
from conferecar_workers.knowledge.llm.extractor import (
    GeminiKnowledgeExtractor,
    KnowledgeExtractor,
    OpenAiKnowledgeExtractor,
)
from conferecar_workers.knowledge.service import KnowledgePipelineService

app = typer.Typer(help="ConfereCar Knowledge Worker CLI (ETL + LLM + Consensus).")


def _build_service() -> tuple[KnowledgePipelineService, object]:
    settings = get_settings()
    session = get_knowledge_session()
    extractor: KnowledgeExtractor | None = None
    if settings.gemini_api_key and settings.llm_provider.lower() != "openai":
        extractor = GeminiKnowledgeExtractor(
            api_key=settings.gemini_api_key,
            base_url=settings.gemini_base_url,
            llm_model=settings.gemini_model,
            embedding_model=settings.gemini_embedding_model,
            embedding_dimensions=settings.embedding_dimensions,
        )
    elif settings.openai_api_key:
        extractor = OpenAiKnowledgeExtractor(
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url,
            llm_model=settings.llm_model,
            embedding_model=settings.embedding_model,
        )
    service = KnowledgePipelineService(
        session=session,
        extractor=extractor,
        publisher=RabbitMqEventPublisher(
            amqp_url=settings.rabbitmq_url,
            exchange=settings.rabbitmq_events_exchange,
        ),
    )
    return service, session


@app.command("run-pipeline")
def run_pipeline(
    brand_slug: str,
    generation_slug: str,
    vehicle_label: str,
    video_id: list[str] = typer.Option([], help="YouTube video IDs to extract transcripts/comments from."),
    reddit_query: str | None = typer.Option(None, help="Optional search query for r/carros."),
) -> None:
    """Collect sources, run LLM structured extraction + consensus clustering and queue PENDING_REVIEW draft."""
    settings = get_settings()
    yt = YouTubeCollector(api_key=settings.youtube_api_key)
    sources = []
    for vid in video_id:
        sources.append(yt.fetch_transcript(vid))
        comments = yt.fetch_top_comments(vid)
        if comments is not None:
            sources.append(comments)

    if reddit_query:
        sources.extend(RedditCollector().search_subreddit(reddit_query))

    service, session = _build_service()
    try:
        draft = service.run_pipeline(brand_slug, generation_slug, vehicle_label, sources)
        if draft is None:
            typer.echo("No sources collected; nothing queued.")
        else:
            typer.echo(f"Queued draft {draft.id} ({draft.status}) with {len(draft.source_urls)} sources.")
    finally:
        session.close()


@app.command("publish-approved")
def publish_approved() -> None:
    """Publish Directus-approved drafts (status=APPROVED) to RabbitMQ."""
    service, session = _build_service()
    try:
        count = service.publish_approved_drafts()
        typer.echo(f"Published {count} approved knowledge draft(s).")
    finally:
        session.close()


if __name__ == "__main__":
    app()
