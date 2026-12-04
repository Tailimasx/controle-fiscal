"""Configurações lidas do arquivo .env (na raiz do projeto)."""
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

RAIZ = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    database_url: str
    test_database_url: str = ""  # só os testes usam; o servidor publicado não precisa
    secret_key: str
    senha_demo: str = "fiscal123"  # senha inicial dos usuários de demonstração

    model_config = SettingsConfigDict(env_file=RAIZ / ".env", extra="ignore")

    @field_validator("database_url", "test_database_url")
    @classmethod
    def _driver_psycopg(cls, url: str) -> str:
        """Provedores (ex.: Neon) entregam "postgresql://..."; o SQLAlchemy precisa saber o driver."""
        for prefixo in ("postgresql://", "postgres://"):
            if url.startswith(prefixo):
                return "postgresql+psycopg://" + url.removeprefix(prefixo)
        return url


settings = Settings()
