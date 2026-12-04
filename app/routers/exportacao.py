"""Download dos lançamentos filtrados (xlsx/csv) e da matriz mensal (xlsx)."""
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import usuario_atual
from app.models import Regime
from app.schemas import Competencia, FiltroAtividades, competencia_texto
from app.services.exportador import exportar_completa, exportar_lancamentos, exportar_matriz

router = APIRouter(prefix="/api/exportar", tags=["exportacao"], dependencies=[Depends(usuario_atual)])

TIPOS = {"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
         "csv": "text/csv; charset=utf-8"}


class FiltroExportacao(FiltroAtividades):
    """Os mesmos filtros da lista, mais o formato do arquivo (o filtro base recusa parâmetros extras)."""
    formato: Literal["xlsx", "csv"] = "xlsx"


def _arquivo(conteudo: bytes, nome: str, formato: str) -> Response:
    return Response(conteudo, media_type=TIPOS[formato],
                    headers={"Content-Disposition": f'attachment; filename="{nome}"'})


@router.get("/lancamentos")
def lancamentos(filtro: Annotated[FiltroExportacao, Query()], db: Session = Depends(get_db)):
    sufixo = f"_{competencia_texto(filtro.competencia)}" if filtro.competencia else ""
    return _arquivo(exportar_lancamentos(db, filtro, filtro.formato), f"lancamentos{sufixo}.{filtro.formato}",
                    filtro.formato)


@router.get("/matriz")
def matriz(competencia: Annotated[Competencia, Query()], regime: Regime, db: Session = Depends(get_db)):
    nome = f"controle_{competencia_texto(competencia)}_{regime.value.lower()}.xlsx"
    return _arquivo(exportar_matriz(db, competencia, regime), nome, "xlsx")


@router.get("/completa")
def completa(db: Session = Depends(get_db)):
    return _arquivo(exportar_completa(db), f"controle_fiscal_completo_{date.today().isoformat()}.xlsx", "xlsx")
