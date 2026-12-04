"""Tipos de obrigação: a usuária define o dia de vencimento (começa vazio) e ativa/inativa."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import usuario_atual
from app.models import Regime, TipoObrigacao, Usuario
from app.schemas import TipoEdicao
from app.services.eventos import broadcaster, montar_evento

router = APIRouter(prefix="/api/tipos", tags=["tipos"], dependencies=[Depends(usuario_atual)])


def _tipo_dict(t: TipoObrigacao) -> dict:
    return {"id": t.id, "nome": t.nome, "regime": t.regime.value, "ordem": t.ordem,
            "dia_vencimento": t.dia_vencimento, "ativo": t.ativo}


@router.get("")
def listar(regime: Regime | None = None, db: Session = Depends(get_db)):
    consulta = select(TipoObrigacao).order_by(TipoObrigacao.regime, TipoObrigacao.ordem, TipoObrigacao.id)
    if regime:
        consulta = consulta.where(TipoObrigacao.regime == regime)
    return [_tipo_dict(t) for t in db.scalars(consulta)]


@router.put("/{id}")
def editar(id: int, corpo: TipoEdicao, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    por, por_id = usuario.nome, usuario.id
    tipo = db.get(TipoObrigacao, id)
    if tipo is None:
        raise HTTPException(404, "Tipo de obrigação não encontrado.")
    # Só mexe no que veio no corpo (ausente ≠ nulo: dia_vencimento null limpa o vencimento).
    for campo in corpo.model_fields_set:
        setattr(tipo, campo, getattr(corpo, campo))
    db.commit()
    broadcaster.publicar(montar_evento("tipo", id, "alterado", None, por, por_id=por_id))
    return _tipo_dict(tipo)
