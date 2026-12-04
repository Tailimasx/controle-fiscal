"""Login por sessão (cookie assinado)."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import verificar_senha
from app.db import get_db
from app.deps import usuario_atual
from app.models import Usuario

router = APIRouter(prefix="/api", tags=["auth"])


class LoginEntrada(BaseModel):
    login: str
    senha: str


@router.post("/login")
def login(corpo: LoginEntrada, request: Request, db: Session = Depends(get_db)):
    usuario = db.scalar(select(Usuario).where(Usuario.login == corpo.login))
    # Inativo (como o usuário técnico `importacao`) nunca entra; mesma mensagem para não revelar nada.
    if usuario is None or not usuario.ativo or not verificar_senha(corpo.senha, usuario.senha_hash):
        raise HTTPException(401, "Login ou senha inválidos.")
    request.session.clear()
    request.session["usuario_id"] = usuario.id
    return {"id": usuario.id, "nome": usuario.nome, "login": usuario.login}


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@router.get("/me")
def me(usuario: Usuario = Depends(usuario_atual)):
    return {"id": usuario.id, "nome": usuario.nome, "login": usuario.login, "admin": usuario.admin}


@router.get("/usuarios", dependencies=[Depends(usuario_atual)])
def listar_usuarios(db: Session = Depends(get_db)):
    """Pessoas que podem ser responsáveis (ativas; sem o usuário técnico da importação)."""
    consulta = (select(Usuario).where(Usuario.ativo.is_(True), Usuario.login != "importacao")
                .order_by(Usuario.nome, Usuario.id))
    return [{"id": u.id, "nome": u.nome, "login": u.login} for u in db.scalars(consulta)]
