"""Consulta de atividades com filtros, situação exibida e nomes (lista, matriz e exportação)."""
import re
from datetime import date

from sqlalchemy import (Date, Integer, String, and_, case, cast, extract, func, literal, literal_column,
                        or_, select)
from sqlalchemy.orm import Session

from app.models import Atividade, Carteira, Empresa, Regime, Situacao, TipoObrigacao, Usuario
from app.schemas import FiltroAtividades, competencia_texto
from app.services.situacao import SITUACOES_ABERTAS, situacao_exibida

SITUACOES_TOTAIS = ("CONCLUIDO", "SEM_MOVIMENTO", "PENDENTE", "AGUARDANDO_CLIENTE", "ATRASADO")

_COLUNAS = (Atividade, Empresa.razao_social, Empresa.cnpj, TipoObrigacao.nome, TipoObrigacao.regime,
            TipoObrigacao.dia_vencimento, Usuario.nome)

_ORDENS = {"competencia": Atividade.competencia, "empresa": Empresa.razao_social,
           "tipo": TipoObrigacao.ordem, "situacao": Atividade.situacao, "valor": Atividade.valor,
           "atualizado_em": Atividade.atualizado_em}


def digitos_de_cnpj(texto: str) -> str | None:
    """Dígitos do texto, se ele parece um CNPJ (só números e pontuação); senão, None."""
    return "".join(c for c in texto if c.isdigit()) if re.fullmatch(r"[\d.\-/ ]+", texto) else None


def _juncoes(consulta):
    return (consulta.select_from(Atividade)
            .join(Empresa, Empresa.id == Atividade.empresa_id)
            .join(TipoObrigacao, TipoObrigacao.id == Atividade.tipo_obrigacao_id)
            .outerjoin(Usuario, Usuario.id == Atividade.responsavel_id))


def _atrasado(hoje: date):
    """Mesma regra de `services.situacao`, calculada no banco para filtrar e paginar:
    vence no dia `dia_vencimento` do mês seguinte (ou no último dia, se o mês for mais curto)."""
    mes_seguinte = cast(Atividade.competencia + literal_column("INTERVAL '1 month'"), Date)
    ultimo_dia = extract("day", mes_seguinte + literal_column("INTERVAL '1 month'")
                         - literal_column("INTERVAL '1 day'"))
    vence = mes_seguinte + cast(func.least(TipoObrigacao.dia_vencimento, ultimo_dia) - 1, Integer)
    return and_(TipoObrigacao.dia_vencimento.is_not(None), Atividade.situacao.in_(SITUACOES_ABERTAS),
                literal(hoje, Date) > vence)


def _condicoes(filtro: FiltroAtividades, hoje: date) -> list:
    condicoes = []
    if filtro.competencia:
        condicoes.append(Atividade.competencia == filtro.competencia)
    if filtro.regime:
        condicoes.append(TipoObrigacao.regime == filtro.regime)
    if filtro.empresa_id:
        condicoes.append(Atividade.empresa_id == filtro.empresa_id)
    if filtro.tipo_id:
        condicoes.append(Atividade.tipo_obrigacao_id == filtro.tipo_id)
    if filtro.responsavel_id:
        condicoes.append(Atividade.responsavel_id == filtro.responsavel_id)
    if filtro.canal:
        condicoes.append(Atividade.canal == filtro.canal)
    if filtro.situacao == "ATRASADO":
        condicoes.append(_atrasado(hoje))
    elif filtro.situacao:
        condicoes.append(Atividade.situacao == Situacao(filtro.situacao))
        if Situacao(filtro.situacao) in SITUACOES_ABERTAS:
            condicoes.append(~_atrasado(hoje))  # a situação exibida dos atrasados é ATRASADO
    if filtro.q:
        # % e _ digitados pela pessoa valem como texto comum
        texto = filtro.q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        alternativas = [Empresa.razao_social.ilike(f"%{texto}%", escape="\\"),
                        Atividade.observacao.ilike(f"%{texto}%", escape="\\")]
        if digitos := digitos_de_cnpj(filtro.q):
            alternativas.append(Empresa.cnpj.like(f"%{digitos}%"))
        condicoes.append(or_(*alternativas))
    return condicoes


def _ordenacao(ordem: str | None) -> list:
    if ordem:
        coluna = _ORDENS[ordem.lstrip("-")]
        principal = [coluna.desc() if ordem.startswith("-") else coluna.asc()]
    else:
        principal = [Atividade.competencia.desc(), Empresa.razao_social, TipoObrigacao.ordem]
    return principal + [Atividade.id]  # id por último: paginação estável


def item_atividade(linha, hoje: date) -> dict:
    a, empresa, cnpj, tipo, regime, dia_vencimento, responsavel = linha
    return {"id": a.id, "empresa_id": a.empresa_id, "empresa_nome": empresa, "empresa_cnpj": cnpj,
            "competencia": competencia_texto(a.competencia),
            "tipo_obrigacao_id": a.tipo_obrigacao_id, "tipo_nome": tipo, "regime": regime.value,
            "situacao": a.situacao.value,
            "situacao_exibida": situacao_exibida(a.situacao, dia_vencimento, a.competencia, hoje),
            "data_conclusao": a.data_conclusao.isoformat() if a.data_conclusao else None,
            "valor": str(a.valor) if a.valor is not None else None,
            "data_envio": a.data_envio.isoformat() if a.data_envio else None,
            "canal": a.canal.value if a.canal else None, "observacao": a.observacao,
            "responsavel_id": a.responsavel_id, "responsavel_nome": responsavel,
            "origem": a.origem.value, "origem_celula": a.origem_celula,
            "version": a.version, "atualizado_em": a.atualizado_em.isoformat()}


def listar_atividades(db: Session, filtro: FiltroAtividades, hoje: date | None = None,
                      paginar: bool = True) -> tuple[list[dict], int]:
    """Itens da página pedida (ou todos, com `paginar=False`) e o total que bate com o filtro."""
    hoje = hoje or date.today()
    condicoes = _condicoes(filtro, hoje)
    consulta = _juncoes(select(*_COLUNAS)).where(*condicoes).order_by(*_ordenacao(filtro.ordem))
    if paginar:
        consulta = consulta.limit(filtro.por_pagina).offset((filtro.pagina - 1) * filtro.por_pagina)
    total = db.scalar(_juncoes(select(func.count(Atividade.id))).where(*condicoes))
    return [item_atividade(linha, hoje) for linha in db.execute(consulta)], total


def buscar_atividade(db: Session, id: int, hoje: date | None = None) -> dict | None:
    linha = db.execute(_juncoes(select(*_COLUNAS)).where(Atividade.id == id)).one_or_none()
    return item_atividade(linha, hoje or date.today()) if linha else None


def atividades_da_matriz(db: Session, competencia: date, empresa_ids: list[int], tipo_ids: list[int],
                         hoje: date) -> list[dict]:
    consulta = (_juncoes(select(*_COLUNAS))
                .where(Atividade.competencia == competencia, Atividade.empresa_id.in_(empresa_ids),
                       Atividade.tipo_obrigacao_id.in_(tipo_ids))
                .order_by(Atividade.id))
    return [item_atividade(linha, hoje) for linha in db.execute(consulta)]


def montar_matriz(db: Session, competencia: date, regime: Regime, hoje: date) -> dict:
    """Carteira do mês x tipos de obrigação do regime, com as células e os totais (tela e exportação)."""
    aberta = bool(db.scalar(select(func.count()).select_from(Carteira).where(Carteira.competencia == competencia)))
    linhas_carteira = db.execute(
        select(Carteira, Empresa).join(Empresa, Empresa.id == Carteira.empresa_id)
        .where(Carteira.competencia == competencia, Carteira.regime == regime)
        .order_by(Carteira.ordem, func.coalesce(Carteira.nome_no_mes, Empresa.razao_social), Carteira.id)).all()
    # Colunas: tipos ativos do regime, mais os inativos que ainda têm lançamento no mês (não escondê-los).
    com_lancamento = select(Atividade.tipo_obrigacao_id).where(Atividade.competencia == competencia)
    tipos = db.scalars(
        select(TipoObrigacao).where(TipoObrigacao.regime == regime,
                                    TipoObrigacao.ativo.is_(True) | TipoObrigacao.id.in_(com_lancamento))
        .order_by(TipoObrigacao.ordem, TipoObrigacao.id)).all()

    empresa_ids = [e.id for _, e in linhas_carteira]
    atividades = atividades_da_matriz(db, competencia, empresa_ids, [t.id for t in tipos], hoje) if empresa_ids else []
    celulas: dict[int, dict[str, list]] = {id_: {} for id_ in empresa_ids}
    totais = dict.fromkeys(SITUACOES_TOTAIS, 0)
    for item in atividades:
        celulas[item["empresa_id"]].setdefault(str(item["tipo_obrigacao_id"]), []).append(item)
        totais[item["situacao_exibida"]] += 1

    return {"competencia": competencia_texto(competencia), "regime": regime.value, "aberta": aberta,
            "tipos": [{"id": t.id, "nome": t.nome} for t in tipos],
            "linhas": [{"carteira_id": c.id,
                        "empresa": {"id": e.id, "razao_social": c.nome_no_mes or e.razao_social,
                                    "razao_social_cadastro": e.razao_social,
                                    "codigo": e.codigo, "cnpj": e.cnpj, "municipio": e.municipio,
                                    "ativo": e.ativo},
                        "celulas": celulas[e.id]} for c, e in linhas_carteira],
            "totais": totais}


def montar_painel(db: Session, competencia: date, regime: Regime | None, hoje: date) -> dict:
    """Totais por situação exibida (ATRASADO incluso) e por responsável, num GROUP BY só."""
    exibida = case((_atrasado(hoje), "ATRASADO"), else_=cast(Atividade.situacao, String))
    consulta = (_juncoes(select(Atividade.responsavel_id, Usuario.nome, exibida, func.count()))
                .where(Atividade.competencia == competencia)
                .group_by(Atividade.responsavel_id, Usuario.nome, exibida))
    if regime:
        consulta = consulta.where(TipoObrigacao.regime == regime)
    totais = dict.fromkeys(SITUACOES_TOTAIS, 0)
    por_responsavel: dict[int | None, dict] = {}
    for responsavel_id, nome, situacao, quantidade in db.execute(consulta):
        linha = por_responsavel.setdefault(responsavel_id, {"responsavel_id": responsavel_id, "nome": nome,
                                                            "totais": dict.fromkeys(SITUACOES_TOTAIS, 0)})
        linha["totais"][situacao] += quantidade
        totais[situacao] += quantidade
    return {"competencia": competencia_texto(competencia), "regime": regime.value if regime else None,
            "totais": totais, "por_responsavel": sorted(por_responsavel.values(), key=lambda l: l["nome"] or "")}
