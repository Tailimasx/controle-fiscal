"""Exportação para planilha (xlsx) e CSV: lançamentos filtrados e matriz mensal."""
from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import Literal

import pandas as pd
from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Atividade, Canal, Carteira, Empresa, Regime, Situacao
from app.schemas import FiltroAtividades
from app.services.consultas import listar_atividades, montar_matriz

COLUNAS = ["Empresa", "CNPJ", "Competência", "Obrigação", "Situação", "Data conclusão", "Valor",
           "Data envio", "Canal", "Responsável", "Observação"]

SITUACOES = {"CONCLUIDO": "Concluído", "SEM_MOVIMENTO": "Sem movimento", "PENDENTE": "Pendente",
             "AGUARDANDO_CLIENTE": "Aguardando cliente", "ATRASADO": "Atrasado"}
CANAIS = {"EMAIL": "E-mail", "WHATSAPP": "WhatsApp", "EMAIL_WHATSAPP": "E-mail e WhatsApp", "OUTRO": "Outro"}
# Palavras de canal como na planilha original (inverso de `interpretar_celula` no importador)
CANAIS_CELULA = {Canal.EMAIL: "email", Canal.WHATSAPP: "whats", Canal.EMAIL_WHATSAPP: "whats/email",
                 Canal.OUTRO: "outro"}


def _data(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _valor_br(v: Decimal) -> str:
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _texto_atividade(a: Atividade) -> str:
    """Um lançamento como o texto da célula da planilha original."""
    if a.data_envio:
        return f"{_data(a.data_envio)} {CANAIS_CELULA[a.canal]}" if a.canal else _data(a.data_envio)
    if a.data_conclusao:
        return _data(a.data_conclusao)
    if a.valor is not None:
        return _valor_br(a.valor)
    if a.situacao == Situacao.SEM_MOVIMENTO:
        return "S/MOVIMENTO"
    if a.situacao == Situacao.AGUARDANDO_CLIENTE:
        return "NADA REC"
    return a.observacao or ("OK" if a.situacao == Situacao.CONCLUIDO else "")


def texto_celula(atividades: list[Atividade]) -> str:
    """Texto da célula da matriz: inverso da importação; vários lançamentos separados por " | "."""
    return " | ".join(t for t in map(_texto_atividade, atividades) if t)


def _ajustar_larguras(planilha) -> None:
    """Largura de cada coluna pelo maior texto dela (limitada)."""
    for coluna in planilha.columns:
        maior = max((len(str(c.value)) for c in coluna if c.value is not None), default=0)
        planilha.column_dimensions[coluna[0].column_letter].width = min(maior + 2, 50)


def _sem_formulas(planilha) -> None:
    """Tudo o que se exporta é dado: texto começado por "=" digitado por alguém não pode virar fórmula."""
    for linha in planilha.iter_rows():
        for celula in linha:
            if celula.data_type == "f":
                celula.data_type = "s"


def _texto_seguro_csv(v):
    """No CSV não há tipo de célula: o apóstrofo impede o Excel de executar o texto como fórmula."""
    return "'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@", "\t", "\r")) else v


def _xlsx(tabela: pd.DataFrame, aba: str) -> bytes:
    saida = BytesIO()
    with pd.ExcelWriter(saida, engine="openpyxl", date_format="DD/MM/YYYY") as escritor:
        tabela.to_excel(escritor, sheet_name=aba, index=False)
        _sem_formulas(escritor.sheets[aba])
        _ajustar_larguras(escritor.sheets[aba])
    return saida.getvalue()


def _csv(tabela: pd.DataFrame) -> bytes:
    """CSV para o Excel brasileiro: separador `;`, UTF-8 com BOM, datas dd/mm/aaaa e valor 1.234,56."""
    tabela = tabela.copy()
    for coluna in ("Data conclusão", "Data envio"):
        tabela[coluna] = tabela[coluna].map(lambda d: _data(d) if d else None)
    tabela["Valor"] = tabela["Valor"].map(lambda v: _valor_br(v) if v is not None else None)
    for coluna in ("Empresa", "Obrigação", "Responsável", "Observação"):
        tabela[coluna] = tabela[coluna].map(_texto_seguro_csv, na_action="ignore")
    return tabela.to_csv(sep=";", index=False).encode("utf-8-sig")


def exportar_lancamentos(session: Session, filtros: FiltroAtividades, formato: Literal["xlsx", "csv"],
                         hoje: date | None = None) -> bytes:
    """Todos os lançamentos que batem com o filtro (sem paginar), um por linha."""
    itens, _ = listar_atividades(session, filtros, hoje, paginar=False)
    cnpjs = dict(session.execute(select(Empresa.id, Empresa.cnpj).where(
        Empresa.id.in_({i["empresa_id"] for i in itens}))).all())
    linhas = [[i["empresa_nome"], cnpjs[i["empresa_id"]], i["competencia"], i["tipo_nome"],
               SITUACOES[i["situacao_exibida"]],
               date.fromisoformat(i["data_conclusao"]) if i["data_conclusao"] else None,
               Decimal(i["valor"]) if i["valor"] is not None else None,
               date.fromisoformat(i["data_envio"]) if i["data_envio"] else None,
               CANAIS[i["canal"]] if i["canal"] else None, i["responsavel_nome"], i["observacao"]]
              for i in itens]
    tabela = pd.DataFrame(linhas, columns=COLUNAS)
    if formato == "csv":
        return _csv(tabela)
    tabela["Valor"] = tabela["Valor"].map(lambda v: float(v) if v is not None else None)  # número no Excel
    return _xlsx(tabela, "Lançamentos")


def _tabela_da_matriz(session: Session, matriz: dict) -> tuple[list[str], list[list[str]]]:
    """Cabeçalho e linhas (uma por empresa) da matriz, com o texto das células como na planilha."""
    ids = [item["id"] for linha in matriz["linhas"] for itens in linha["celulas"].values() for item in itens]
    atividades = {a.id: a for a in session.scalars(select(Atividade).where(Atividade.id.in_(ids)))}
    linhas = [[linha["empresa"]["razao_social"], linha["empresa"]["cnpj"]]
              + [texto_celula([atividades[i["id"]] for i in linha["celulas"].get(str(t["id"]), [])])
                 for t in matriz["tipos"]]
              for linha in matriz["linhas"]]
    return ["Empresa", "CNPJ"] + [t["nome"] for t in matriz["tipos"]], linhas


def exportar_matriz(session: Session, competencia: date, regime: Regime, hoje: date | None = None) -> bytes:
    """A matriz do mês (empresas x obrigações) em xlsx, com o texto das células como na planilha."""
    matriz = montar_matriz(session, competencia, regime, hoje or date.today())
    cabecalho, linhas = _tabela_da_matriz(session, matriz)
    return _xlsx(pd.DataFrame(linhas, columns=cabecalho), "Controle")


BLOCOS = ((Regime.PRESUMIDO_REAL, "Lucro Presumido/Real"), (Regime.SIMPLES, "Simples Nacional"))


def exportar_completa(session: Session, hoje: date | None = None) -> bytes:
    """A planilha inteira: uma aba "MM-AAAA" por competência (da mais antiga à mais recente), cada uma com os
    blocos Presumido/Real e Simples (título, cabeçalho "EMPRESA" + obrigações, uma linha por empresa)."""
    hoje = hoje or date.today()
    livro = Workbook()
    livro.remove(livro.active)
    for competencia in session.scalars(select(Carteira.competencia).distinct().order_by(Carteira.competencia)):
        aba = livro.create_sheet(competencia.strftime("%m-%Y"))
        for regime, titulo in BLOCOS:
            matriz = montar_matriz(session, competencia, regime, hoje)
            if not matriz["linhas"]:  # sem carteira neste regime no mês: bloco omitido
                continue
            cabecalho, linhas = _tabela_da_matriz(session, matriz)
            if aba.max_row > 1:
                aba.append([])  # linha em branco entre os blocos
            aba.append([titulo])
            aba.append(["EMPRESA"] + cabecalho[1:])  # como o cabeçalho da planilha original
            for linha in linhas:
                aba.append(linha)
        _sem_formulas(aba)
        _ajustar_larguras(aba)
    saida = BytesIO()
    livro.save(saida)
    return saida.getvalue()
