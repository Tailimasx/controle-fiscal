"""Páginas HTML (Jinja2). Os dados vêm da API pelo JavaScript de cada tela."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from app.config import RAIZ
from app.deps import usuario_pagina
from app.models import Usuario

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=RAIZ / "app" / "templates")

# Itens do menu lateral, na ordem exibida: (rota, rótulo).
MENU = [
    ("/painel", "Painel"),
    ("/controle", "Controle mensal"),
    ("/lancamentos", "Lançamentos"),
    ("/empresas", "Empresas"),
    ("/obrigacoes", "Obrigações"),
    ("/importar", "Importar/Exportar"),
]
templates.env.globals["MENU"] = MENU


@router.get("/")
def inicio():
    return RedirectResponse("/controle", status_code=303)


@router.get("/login")
def login(request: Request):
    return templates.TemplateResponse(request, "login.html")


def _registrar(rota: str, titulo: str) -> None:
    """Cria a rota GET de uma tela com layout (exige login)."""
    def pagina(request: Request, usuario: Usuario = Depends(usuario_pagina)):
        return templates.TemplateResponse(request, f"{rota[1:]}.html",
                                          {"usuario": usuario, "ativo": rota, "titulo": titulo})
    router.add_api_route(rota, pagina, methods=["GET"], name=f"pagina_{rota[1:]}")


for _rota, _titulo in MENU:
    _registrar(_rota, _titulo)
