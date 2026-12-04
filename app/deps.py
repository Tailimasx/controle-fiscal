"""Dependências compartilhadas pelas rotas."""
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Usuario


def usuario_atual(request: Request, db: Session = Depends(get_db)) -> Usuario:
    """Usuário da sessão (cookie assinado). Sem sessão válida, 401."""
    usuario_id = request.session.get("usuario_id")
    usuario = db.get(Usuario, usuario_id) if usuario_id else None
    if usuario is None or not usuario.ativo:
        raise HTTPException(401, "Sessão expirada. Entre novamente.")
    return usuario
