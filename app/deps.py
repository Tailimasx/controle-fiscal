"""Dependências compartilhadas pelas rotas."""
from urllib.parse import urlencode

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Usuario


def _usuario_da_sessao(request: Request, db: Session) -> Usuario | None:
    usuario_id = request.session.get("usuario_id")
    usuario = db.get(Usuario, usuario_id) if usuario_id else None
    return usuario if usuario is not None and usuario.ativo else None


def usuario_atual(request: Request, db: Session = Depends(get_db)) -> Usuario:
    """Usuário da sessão (cookie assinado). Sem sessão válida, 401."""
    usuario = _usuario_da_sessao(request, db)
    if usuario is None:
        raise HTTPException(401, "Sessão expirada. Entre novamente.")
    return usuario


def administrador(usuario: Usuario = Depends(usuario_atual)) -> Usuario:
    """Só o administrador (Fiscal 1); os demais recebem 403."""
    if not usuario.admin:
        raise HTTPException(403, "Somente o administrador pode importar a planilha.")
    return usuario


def usuario_pagina(request: Request, db: Session = Depends(get_db)) -> Usuario:
    """Como `usuario_atual`, mas para páginas HTML: sem sessão, 303 para o login, que depois volta aqui."""
    usuario = _usuario_da_sessao(request, db)
    if usuario is None:
        volta = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        raise HTTPException(303, headers={"Location": "/login?" + urlencode({"volta": volta})})
    return usuario
