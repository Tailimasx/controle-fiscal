"""Situação exibida e data de vencimento das obrigações.

Regra de negócio: a planilha não traz datas de vencimento. Cada tipo de obrigação
tem um dia de vencimento (opcional). Uma obrigação da competência M vence no mês
M+1, nesse dia (se o mês não tiver esse dia, vence no último dia do mês).
Se estiver PENDENTE ou AGUARDANDO_CLIENTE depois do vencimento, a exibição mostra
ATRASADO. Sem dia de vencimento, nunca fica atrasada. No próprio dia do vencimento
ainda não está atrasada.
"""
from calendar import monthrange
from datetime import date

from app.models import Situacao

# Situações que ainda dependem de ação e, por isso, podem ficar atrasadas
SITUACOES_ABERTAS = (Situacao.PENDENTE, Situacao.AGUARDANDO_CLIENTE)


def vencimento(competencia: date, dia: int) -> date:
    """Data de vencimento de uma obrigação da competência informada."""
    # Mês seguinte à competência (dezembro vira janeiro do ano seguinte)
    ano = competencia.year + (competencia.month // 12)
    mes = competencia.month % 12 + 1
    # Se o dia não existe no mês (ex.: 31 em fevereiro), usa o último dia do mês
    ultimo_dia = monthrange(ano, mes)[1]
    return date(ano, mes, min(dia, ultimo_dia))


def situacao_exibida(situacao: Situacao, dia_vencimento: int | None,
                     competencia: date, hoje: date) -> str:
    """Texto da situação mostrado na tela, incluindo ATRASADO quando for o caso."""
    if dia_vencimento is not None and situacao in SITUACOES_ABERTAS:
        if hoje > vencimento(competencia, dia_vencimento):
            return "ATRASADO"
    return situacao.value
