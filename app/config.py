"""Configurações lidas do arquivo .env (na raiz do projeto)."""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

RAIZ = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    database_url: str
    test_database_url: str
    secret_key: str
    senha_demo: str = "fiscal123"  # senha inicial dos usuários de demonstração

    model_config = SettingsConfigDict(env_file=RAIZ / ".env", extra="ignore")


settings = Settings()
