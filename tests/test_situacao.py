from datetime import date

from app.models import Situacao
from app.services.situacao import situacao_exibida, vencimento


def test_vencimento_cai_no_mes_seguinte_no_dia_informado():
    assert vencimento(date(2026, 11, 1), 20) == date(2026, 12, 20)


def test_vencimento_dia_maior_que_o_mes_vai_para_o_ultimo_dia():
    assert vencimento(date(2026, 1, 1), 31) == date(2026, 2, 28)


def test_vencimento_virada_de_ano():
    assert vencimento(date(2026, 12, 1), 15) == date(2027, 1, 15)
    assert vencimento(date(2027, 1, 1), 31) == date(2027, 2, 28)


def test_sem_prazo_nunca_fica_atrasado():
    assert situacao_exibida(Situacao.PENDENTE, None, date(2025, 10, 1), date(2026, 12, 3)) == "PENDENTE"


def test_pendente_apos_vencimento_vira_atrasado():
    assert situacao_exibida(Situacao.PENDENTE, 20, date(2026, 11, 1), date(2026, 12, 21)) == "ATRASADO"


def test_no_dia_do_vencimento_ainda_nao_esta_atrasado():
    assert situacao_exibida(Situacao.PENDENTE, 20, date(2026, 11, 1), date(2026, 12, 20)) == "PENDENTE"


def test_aguardando_cliente_apos_vencimento_vira_atrasado():
    assert situacao_exibida(Situacao.AGUARDANDO_CLIENTE, 20, date(2026, 11, 1), date(2026, 12, 21)) == "ATRASADO"


def test_concluido_nunca_fica_atrasado():
    assert situacao_exibida(Situacao.CONCLUIDO, 20, date(2026, 11, 1), date(2027, 1, 1)) == "CONCLUIDO"
