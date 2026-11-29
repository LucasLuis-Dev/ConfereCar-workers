from functools import lru_cache
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from conferecar_workers.common.config import get_settings


@lru_cache(maxsize=1)
def get_knowledge_engine():
    settings = get_settings()
    return create_engine(settings.knowledge_db_url, pool_pre_ping=True)


def get_knowledge_session() -> Session:
    factory = sessionmaker(bind=get_knowledge_engine(), expire_on_commit=False)
    return factory()
