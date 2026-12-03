"""Cria o banco (se faltar) e as tabelas. Uso: python -m scripts.criar_banco"""
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.config import settings
from app.db import Base
import app.models  # noqa: F401  (importar registra as tabelas em Base.metadata)


def criar_banco(url: str) -> None:
    alvo = make_url(url)
    # CREATE DATABASE não roda dentro de transação, e só dá para executá-lo
    # conectado a outro banco: usamos o "postgres" (manutenção) com AUTOCOMMIT.
    admin = create_engine(alvo.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conexao:
        existe = conexao.execute(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": alvo.database}).first()
        if existe is None:
            conexao.execute(text(f'CREATE DATABASE "{alvo.database}"'))
    admin.dispose()

    engine = create_engine(alvo)
    Base.metadata.create_all(engine)  # só cria o que falta; não altera tabelas existentes
    engine.dispose()


if __name__ == "__main__":
    criar_banco(settings.database_url)
    print("Banco e tabelas prontos.")
