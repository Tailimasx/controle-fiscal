"""Lançamentos (atividades) de cada empresa, competência e obrigação."""
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import usuario_atual
from app.models import Atividade, Carteira, Empresa, TipoObrigacao, Usuario
from app.routers.edicao import executar_edicao, executar_exclusao
from app.schemas import (AtividadeEntrada, EdicaoEntrada, FiltroAtividades, competencia_texto,
                         validar_edicao)
from app.services.consultas import buscar_atividade, listar_atividades
from app.services.eventos import broadcaster, montar_evento

router = APIRouter(prefix="/api/atividades", tags=["atividades"], dependencies=[Depends(usuario_atual)])

MSG_INTEGRIDADE = "Não foi possível gravar: o lançamento mudou. Recarregue e tente de novo."


def _publicar(acao: str, id: int, version: int | None, por: str, por_id: int, competencia: date | None) -> None:
    broadcaster.publicar(montar_evento("atividade", id, acao, version, por,
                                       competencia_texto(competencia) if competencia else None, por_id))


@router.get("")
def listar(filtro: Annotated[FiltroAtividades, Query()], db: Session = Depends(get_db)):
    itens, total = listar_atividades(db, filtro)
    return {"itens": itens, "total": total}


@router.get("/{id}")
def obter(id: int, db: Session = Depends(get_db)):
    item = buscar_atividade(db, id)
    if item is None:
        raise HTTPException(404, "Lançamento não encontrado.")
    return item


@router.post("", status_code=201)
def criar(corpo: AtividadeEntrada, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    por, por_id = usuario.nome, usuario.id
    responsavel_id = corpo.responsavel_id or usuario.id
    for modelo, id_, campo in ((Empresa, corpo.empresa_id, "empresa_id"),
                               (TipoObrigacao, corpo.tipo_obrigacao_id, "tipo_obrigacao_id"),
                               (Usuario, responsavel_id, "responsavel_id")):
        if db.get(modelo, id_) is None:
            raise HTTPException(422, [{"campo": campo, "mensagem": "Registro não encontrado."}])
    # Trava compartilhada na linha da carteira até o commit: quem estiver retirando a empresa do mês espera.
    na_carteira = db.scalar(select(Carteira.id).where(Carteira.empresa_id == corpo.empresa_id,
                                                      Carteira.competencia == corpo.competencia)
                            .with_for_update(read=True))
    if na_carteira is None:
        raise HTTPException(409, "A empresa não está neste mês (alguém pode tê-la retirado). Nada foi gravado.")
    dados = corpo.model_dump(exclude={"responsavel_id"})
    atividade = Atividade(**dados, responsavel_id=responsavel_id, criado_por=usuario.id,
                          atualizado_por=usuario.id)  # origem fica MANUAL (padrão do modelo)
    db.add(atividade)
    db.commit()
    _publicar("criado", atividade.id, atividade.version, por, por_id, atividade.competencia)
    return buscar_atividade(db, atividade.id)


@router.put("/{id}")
def editar(id: int, corpo: EdicaoEntrada, db: Session = Depends(get_db),
           usuario: Usuario = Depends(usuario_atual)):
    por, por_id = usuario.nome, usuario.id
    alteracoes, vistos = validar_edicao(Atividade, corpo)
    atual = db.get(Atividade, id)  # leitura sem trava, só para validar o estado final
    if atual is not None and ({"data_envio", "canal"} & alteracoes.keys()):
        final = {c: alteracoes[c][1] if c in alteracoes else getattr(atual, c) for c in ("data_envio", "canal")}
        if final["data_envio"] and not final["canal"]:
            raise HTTPException(422, [{"campo": "canal", "mensagem": "Informe o canal quando há data de envio."}])
    if "responsavel_id" in alteracoes and alteracoes["responsavel_id"][1] is not None \
            and db.get(Usuario, alteracoes["responsavel_id"][1]) is None:
        raise HTTPException(422, [{"campo": "responsavel_id", "mensagem": "Registro não encontrado."}])
    resultado = executar_edicao(db, Atividade, id, corpo.version, alteracoes, vistos, usuario, MSG_INTEGRIDADE)
    _publicar("alterado", id, resultado.registro.version, por, por_id, resultado.registro.competencia)
    return {"registro": buscar_atividade(db, id), "mesclados": resultado.mesclados}


@router.delete("/{id}")
def excluir(id: int, version: int, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    por, por_id = usuario.nome, usuario.id
    existente = db.get(Atividade, id)
    competencia = existente.competencia if existente else None  # o serviço devolve só os campos editáveis
    executar_exclusao(db, Atividade, id, version, usuario, MSG_INTEGRIDADE)
    _publicar("excluido", id, None, por, por_id, competencia)
    return Response(status_code=204)
