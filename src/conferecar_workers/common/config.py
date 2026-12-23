from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class WorkerSettings(BaseSettings):
    """Configuration shared across ConfereCar Python workers."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    pricing_db_url: str = "postgresql+psycopg://pricing_user:pricing_dev@localhost:5433/conferecar"
    knowledge_db_url: str = "postgresql+psycopg://knowledge_user:knowledge_dev@localhost:5433/conferecar"

    rabbitmq_url: str = "amqp://conferecar:conferecar_dev@localhost:5672/"
    rabbitmq_events_exchange: str = "conferecar.events"

    mercadolivre_access_token: str | None = None
    mercadolivre_base_url: str = "https://api.mercadolibre.com"
    fipe_base_url: str = "https://parallelum.com.br/fipe/api/v1"

    youtube_api_key: str | None = None

    llm_provider: str = "gemini"
    gemini_api_key: str | None = None
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    gemini_model: str = "gemini-flash-lite-latest"
    gemini_embedding_model: str = "gemini-embedding-001"
    embedding_dimensions: int = 1536

    openai_api_key: str | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    embedding_model: str = "text-embedding-3-small"


@lru_cache(maxsize=1)
def get_settings() -> WorkerSettings:
    """Return cached worker settings instance."""
    return WorkerSettings()
