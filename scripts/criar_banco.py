"""Cria o banco (se faltar) e as tabelas. Uso: python -m scripts.criar_banco"""
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError

from app.config import settings
from app.db import Base
import app.models  # noqa: F401  (importar registra as tabelas em Base.metadata)


def _criar_se_faltar(alvo) -> None:
    """Se o banco já responde (caso da nuvem, onde o provedor o cria), não há nada a fazer."""
    engine = create_engine(alvo)
    try:
        with engine.connect():
            return
    except OperationalError:
        pass
    finally:
        engine.dispose()
    # CREATE DATABASE não roda dentro de transação, e só dá para executá-lo
    # conectado a outro banco: usamos o "postgres" (manutenção) com AUTOCOMMIT.
    admin = create_engine(alvo.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conexao:
        existe = conexao.execute(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": alvo.database}).first()
        if existe is None:
            conexao.execute(text(f'CREATE DATABASE "{alvo.database}"'))
    admin.dispose()


def criar_banco(url: str) -> None:
    alvo = make_url(url)
    _criar_se_faltar(alvo)
    engine = create_engine(alvo)
    Base.metadata.create_all(engine)  # só cria o que falta; não altera tabelas existentes
    # Sem ferramenta de migração no MVP: colunas novas de tabelas já existentes entram aqui (idempotente).
    with engine.begin() as conexao:
        conexao.execute(text("ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS admin BOOLEAN NOT NULL DEFAULT FALSE"))
    engine.dispose()


if __name__ == "__main__":
    criar_banco(settings.database_url)
    print("Banco e tabelas prontos.")
