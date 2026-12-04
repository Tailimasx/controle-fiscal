"""Cria os usuários de demonstração. Uso: python -m scripts.criar_usuarios (pode repetir)."""
from sqlalchemy.orm import Session

from app.auth import hash_senha
from app.config import settings
from app.db import SessionLocal
from app.models import Usuario


def criar_usuarios(session: Session) -> None:
    # (login, nome, ativo). O "importacao" é técnico: aparece como autor dos dados
    # importados, mas não pode entrar no sistema (ativo=False). O fiscal1 é o administrador.
    usuarios = [(f"fiscal{n}", f"Fiscal {n}", True) for n in range(1, 5)]
    usuarios.append(("importacao", "Importação", False))
    for login, nome, ativo in usuarios:
        usuario = session.query(Usuario).filter_by(login=login).first()
        if usuario is None:  # idempotente
            usuario = Usuario(login=login, nome=nome, ativo=ativo, senha_hash=hash_senha(settings.senha_demo))
            session.add(usuario)
        if login == "fiscal1":
            usuario.admin = True
    session.commit()


if __name__ == "__main__":
    with SessionLocal() as sessao:
        criar_usuarios(sessao)
    print("Usuários de demonstração prontos.")
