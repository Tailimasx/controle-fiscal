"""Cadastro de empresas."""
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import usuario_atual
from app.models import Atividade, Carteira, Empresa, Regime, Usuario
from app.routers.edicao import executar_edicao, executar_exclusao
from app.services.consultas import digitos_de_cnpj
from app.schemas import EdicaoEntrada, EmpresaEntrada, empresa_dict, validar_edicao
from app.services.eventos import broadcaster, montar_evento

router = APIRouter(prefix="/api/empresas", tags=["empresas"], dependencies=[Depends(usuario_atual)])

MSG_CNPJ = "Já existe empresa com este CNPJ."
MSG_COM_LANCAMENTOS = "Empresa possui lançamentos; inative-a em vez de excluir."


def _publicar(acao: str, empresa_id: int, version: int | None, por: str, por_id: int) -> None:
    broadcaster.publicar(montar_evento("empresa", empresa_id, acao, version, por, por_id=por_id))


@router.get("")
def listar(q: str | None = None, regime: Regime | None = None, ativo: bool | None = None,
           db: Session = Depends(get_db)):
    consulta = select(Empresa).order_by(Empresa.razao_social, Empresa.id)
    if q:
        texto = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        alternativas = [Empresa.razao_social.ilike(f"%{texto}%", escape="\\"),
                        Empresa.codigo.ilike(f"%{texto}%", escape="\\")]
        if digitos := digitos_de_cnpj(q):
            alternativas.append(Empresa.cnpj.like(f"%{digitos}%"))
        consulta = consulta.where(or_(*alternativas))
    if regime:
        consulta = consulta.where(Empresa.regime_atual == regime)
    if ativo is not None:
        consulta = consulta.where(Empresa.ativo == ativo)
    return [empresa_dict(e) for e in db.scalars(consulta)]


@router.get("/{id}")
def obter(id: int, db: Session = Depends(get_db)):
    empresa = db.get(Empresa, id)
    if empresa is None:
        raise HTTPException(404, "Empresa não encontrada.")
    return empresa_dict(empresa)


@router.post("", status_code=201)
def criar(corpo: EmpresaEntrada, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    por, por_id = usuario.nome, usuario.id
    empresa = Empresa(**corpo.model_dump(), criado_por=usuario.id, atualizado_por=usuario.id)
    db.add(empresa)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, MSG_CNPJ) from None
    _publicar("criado", empresa.id, empresa.version, por, por_id)
    return empresa_dict(empresa)


@router.put("/{id}")
def editar(id: int, corpo: EdicaoEntrada, db: Session = Depends(get_db),
           usuario: Usuario = Depends(usuario_atual)):
    por, por_id = usuario.nome, usuario.id
    alteracoes, vistos = validar_edicao(Empresa, corpo)
    resultado = executar_edicao(db, Empresa, id, corpo.version, alteracoes, vistos, usuario, MSG_CNPJ)
    _publicar("alterado", id, resultado.registro.version, por, por_id)
    return {"registro": empresa_dict(resultado.registro), "mesclados": resultado.mesclados}


@router.delete("/{id}")
def excluir(id: int, version: int, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    por, por_id = usuario.nome, usuario.id
    tem_vinculos = db.scalar(select(func.count()).select_from(Carteira).where(Carteira.empresa_id == id)) \
        or db.scalar(select(func.count()).select_from(Atividade).where(Atividade.empresa_id == id))
    if tem_vinculos:
        raise HTTPException(409, MSG_COM_LANCAMENTOS)
    executar_exclusao(db, Empresa, id, version, usuario, MSG_COM_LANCAMENTOS)
    _publicar("excluido", id, None, por, por_id)
    return Response(status_code=204)
