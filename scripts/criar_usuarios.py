"""Cria os usuários de demonstração. Uso: python -m scripts.criar_usuarios (pode repetir)."""
from sqlalchemy.orm import Session

from app.auth import hash_senha
from app.config import settings
from app.db import SessionLocal
from app.models import Usuario


def criar_usuarios(session: Session) -> None:
    # (login, nome, ativo). O "importacao" é técnico: aparece como autor dos dados
    # importados, mas não pode entrar no sistema (ativo=False).
    usuarios = [(f"fiscal{n}", f"Fiscal {n}", True) for n in range(1, 5)]
    usuarios.append(("importacao", "Importação", False))
    for login, nome, ativo in usuarios:
        if session.query(Usuario).filter_by(login=login).first() is None:  # idempotente
            session.add(Usuario(login=login, nome=nome, ativo=ativo, senha_hash=hash_senha(settings.senha_demo)))
    session.commit()


if __name__ == "__main__":
    with SessionLocal() as sessao:
        criar_usuarios(sessao)
    print("Usuários de demonstração prontos.")
