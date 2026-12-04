"""Configuração para publicação: endereço do banco como o provedor entrega."""
import pytest

from app.config import Settings
from app.db import engine


@pytest.mark.parametrize("entregue", ["postgresql://u:s@host/db?sslmode=require", "postgres://u:s@host/db?sslmode=require",
                                      "postgresql+psycopg://u:s@host/db?sslmode=require"])
def test_endereco_do_provedor_usa_o_driver_psycopg(entregue):
    config = Settings(_env_file=None, database_url=entregue, secret_key="x")
    assert config.database_url == "postgresql+psycopg://u:s@host/db?sslmode=require"


def test_banco_de_teste_e_dispensavel_no_servidor(monkeypatch):
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    assert Settings(_env_file=None, database_url="postgresql://u:s@h/db", secret_key="x").test_database_url == ""


def test_conexao_morta_e_trocada_antes_do_uso():
    assert engine.pool._pre_ping is True  # o banco gratuito suspende e derruba conexões paradas
