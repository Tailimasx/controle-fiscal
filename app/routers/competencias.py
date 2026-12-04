"""Competências (meses), carteira mensal e matriz empresas x obrigações."""
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy import Date, func, literal, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import usuario_atual
from app.models import Atividade, Carteira, Empresa, Regime, Usuario
from app.schemas import CarteiraEntrada, Competencia, competencia_texto
from app.services.consultas import montar_matriz, montar_painel
from app.services.eventos import broadcaster, montar_evento

router = APIRouter(prefix="/api", tags=["competencias"], dependencies=[Depends(usuario_atual)])

def _carteira_dict(c: Carteira) -> dict:
    return {"id": c.id, "empresa_id": c.empresa_id, "competencia": competencia_texto(c.competencia),
            "regime": c.regime.value, "nome_no_mes": c.nome_no_mes, "ordem": c.ordem}


def _carteira_do_mes(db: Session, competencia: date) -> list[dict]:
    consulta = select(Carteira).where(Carteira.competencia == competencia).order_by(Carteira.ordem, Carteira.id)
    return [_carteira_dict(c) for c in db.scalars(consulta)]


@router.get("/competencias")
def listar_competencias(db: Session = Depends(get_db)):
    """Meses que têm carteira, do mais recente para o mais antigo."""
    datas = db.scalars(select(Carteira.competencia).distinct().order_by(Carteira.competencia.desc()))
    return [competencia_texto(d) for d in datas]


@router.post("/competencias/{competencia}/abrir")
def abrir_competencia(competencia: Annotated[Competencia, Path()], db: Session = Depends(get_db),
                      usuario: Usuario = Depends(usuario_atual)):
    """Cria a carteira do mês copiando a do mês anterior (só empresas ativas). Idempotente."""
    por, por_id = usuario.nome, usuario.id
    if db.scalar(select(func.count()).select_from(Carteira).where(Carteira.competencia == competencia)):
        return {"competencia": competencia_texto(competencia), "ja_existia": True,
                "carteira": _carteira_do_mes(db, competencia)}

    anterior = date(competencia.year - (competencia.month == 1), (competencia.month - 2) % 12 + 1, 1)
    # Ordenar por empresa_id faz duas aberturas simultâneas inserirem na mesma ordem (sem deadlock).
    origem = (select(Carteira.empresa_id, literal(competencia, Date), Carteira.regime,
                     Carteira.nome_no_mes, Carteira.ordem)
              .join(Empresa, Empresa.id == Carteira.empresa_id)
              .where(Carteira.competencia == anterior, Empresa.ativo.is_(True))
              .order_by(Carteira.empresa_id))
    # Corrida: dois cliques simultâneos passam pela checagem acima. A restrição única
    # (empresa_id, competencia) + DO NOTHING faz a segunda inserção esperar a primeira e não duplicar.
    # (RETURNING porque `rowcount` não é confiável neste INSERT ... SELECT.)
    inseridas = len(db.execute(
        pg_insert(Carteira)
        .from_select(["empresa_id", "competencia", "regime", "nome_no_mes", "ordem"], origem)
        .on_conflict_do_nothing(index_elements=["empresa_id", "competencia"])
        .returning(Carteira.id)).all())
    db.commit()

    carteira = _carteira_do_mes(db, competencia)
    if not carteira:
        raise HTTPException(422, "Não há carteira ativa no mês anterior para copiar.")
    if inseridas:
        # id 0: o evento vale para a carteira inteira do mês, não para uma linha
        broadcaster.publicar(montar_evento("carteira", 0, "criado", None, por, competencia_texto(competencia), por_id))
    return {"competencia": competencia_texto(competencia), "ja_existia": inseridas == 0, "carteira": carteira}


@router.post("/carteira", status_code=201)
def incluir_na_carteira(corpo: CarteiraEntrada, db: Session = Depends(get_db),
                        usuario: Usuario = Depends(usuario_atual)):
    por, por_id = usuario.nome, usuario.id
    empresa = db.get(Empresa, corpo.empresa_id)
    if empresa is None:
        raise HTTPException(422, [{"campo": "empresa_id", "mensagem": "Registro não encontrado."}])
    ordem = db.scalar(select(func.coalesce(func.max(Carteira.ordem), 0) + 1)
                      .where(Carteira.competencia == corpo.competencia))
    linha = Carteira(empresa_id=empresa.id, competencia=corpo.competencia, regime=corpo.regime,
                     nome_no_mes=empresa.razao_social, ordem=ordem)
    db.add(linha)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Empresa já está na carteira deste mês.") from None
    broadcaster.publicar(montar_evento("carteira", linha.id, "criado", None, por, competencia_texto(corpo.competencia), por_id))
    return _carteira_dict(linha)


@router.delete("/carteira/{id}")
def retirar_da_carteira(id: int, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    por, por_id = usuario.nome, usuario.id
    linha = db.get(Carteira, id, with_for_update=True)  # espera quem estiver lançando nesta empresa
    if linha is None:
        raise HTTPException(404, "Linha da carteira não encontrada.")
    if db.scalar(select(Atividade.id).where(Atividade.empresa_id == linha.empresa_id,
                                            Atividade.competencia == linha.competencia).limit(1)):
        raise HTTPException(409, "A empresa tem lançamentos neste mês; exclua-os antes de retirá-la.")
    competencia = competencia_texto(linha.competencia)
    db.delete(linha)
    db.commit()
    broadcaster.publicar(montar_evento("carteira", id, "excluido", None, por, competencia, por_id))
    return Response(status_code=204)


@router.get("/matriz")
def matriz(competencia: Annotated[Competencia, Query()], regime: Regime, db: Session = Depends(get_db)):
    return montar_matriz(db, competencia, regime, date.today())


@router.get("/painel")
def painel(competencia: Annotated[Competencia, Query()], regime: Regime | None = None,
           db: Session = Depends(get_db)):
    """Totais por situação e por responsável da competência (sem `regime`: os dois regimes juntos)."""
    return montar_painel(db, competencia, regime, date.today())
