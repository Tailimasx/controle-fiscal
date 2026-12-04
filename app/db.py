"""Conexão com o PostgreSQL via SQLAlchemy."""
from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings

# pool_pre_ping: testa a conexão antes de usar (o banco gratuito na nuvem suspende e derruba as paradas)
engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine)


class Base(DeclarativeBase):
    """Classe-base de todos os modelos (tabelas)."""


def get_db() -> Iterator[Session]:
    """Dependência do FastAPI: abre uma sessão por requisição e a fecha no fim."""
    with SessionLocal() as sessao:
        yield sessao
