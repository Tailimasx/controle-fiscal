"""Fixtures compartilhadas: banco de testes e cliente HTTP."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.config import settings
import app.models  # noqa: F401  (registra as tabelas antes do create_all)
from app.db import Base, get_db
from app.main import app


@pytest.fixture(scope="session")
def engine_teste():
    """Engine do banco de TESTE (nunca o banco real). Cria as tabelas uma vez por execução."""
    engine = create_engine(settings.test_database_url)
    # Recria o esquema do zero: mudanças nos modelos em tarefas futuras sempre valem no teste.
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine_teste):
    """Sessão no banco de teste; ao fim de cada teste esvazia todas as tabelas."""
    with sessionmaker(bind=engine_teste)() as sessao:
        yield sessao
        sessao.rollback()
    tabelas = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    if tabelas:  # sem tabelas ainda: nada a limpar
        with engine_teste.begin() as conexao:
            conexao.execute(text(f"TRUNCATE {tabelas} RESTART IDENTITY CASCADE"))


@pytest.fixture
def client(db):
    """TestClient do FastAPI usando a sessão do banco de teste."""
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app)
    app.dependency_overrides.clear()
