"""Testes do serviço de concorrência: duas pessoas editando o mesmo lançamento."""
import threading
import time
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from app.models import Atividade, Canal, Empresa, Regime, Situacao, TipoObrigacao, Usuario
from app.services.concorrencia import (ConflitoEdicao, RegistroExcluido, aplicar_edicao,
                                       excluir_com_versao)


@pytest.fixture
def cenario(db):
    """Duas usuárias (A e B) e uma atividade na versão 1, já gravada no banco."""
    ana = Usuario(nome="Ana", login="ana", senha_hash="x")
    bia = Usuario(nome="Bia", login="bia", senha_hash="x")
    empresa = Empresa(razao_social="ALFA LTDA", regime_atual=Regime.SIMPLES)
    tipo = TipoObrigacao(nome="DAS", regime=Regime.SIMPLES)
    db.add_all([ana, bia, empresa, tipo])
    db.flush()
    atividade = Atividade(empresa_id=empresa.id, competencia=date(2026, 11, 1),
                          tipo_obrigacao_id=tipo.id, situacao=Situacao.PENDENTE)
    db.add(atividade)
    db.commit()
    return {"ana": ana.id, "bia": bia.id, "id": atividade.id}


def _recarregar(db, id_):
    db.expire_all()
    return db.get(Atividade, id_)


def test_mesma_versao_aplica(db, cenario):
    resultado = aplicar_edicao(db, Atividade, cenario["id"], 1, {"valor": (None, "4250.00")}, cenario["ana"])
    registro = _recarregar(db, cenario["id"])
    assert registro.valor == Decimal("4250")
    assert registro.version == 2
    assert registro.atualizado_por == cenario["ana"]
    assert resultado.mesclados == []


def test_campos_diferentes_mesclam(db, cenario):
    # B abriu o formulário na versão 1 e guardou o registro como estava (vistos)
    vistos_por_b = {"valor": None, "canal": None, "situacao": "PENDENTE", "observacao": None}
    aplicar_edicao(db, Atividade, cenario["id"], 1, {"valor": (None, "10")}, cenario["ana"])

    resultado = aplicar_edicao(db, Atividade, cenario["id"], 1, {"canal": (None, "EMAIL")},
                               cenario["bia"], vistos=vistos_por_b)

    registro = _recarregar(db, cenario["id"])
    assert registro.valor == Decimal("10")
    assert registro.canal == Canal.EMAIL
    assert registro.version == 3
    assert resultado.mesclados == ["valor"]


def test_sem_vistos_mesclados_fica_vazio(db, cenario):
    aplicar_edicao(db, Atividade, cenario["id"], 1, {"valor": (None, "10")}, cenario["ana"])
    resultado = aplicar_edicao(db, Atividade, cenario["id"], 1, {"canal": (None, "EMAIL")}, cenario["bia"])
    assert resultado.mesclados == []


def test_mesmo_campo_conflita_sem_aplicar_nada(db, cenario):
    aplicar_edicao(db, Atividade, cenario["id"], 1, {"valor": (None, "10")}, cenario["ana"])

    with pytest.raises(ConflitoEdicao) as erro:
        aplicar_edicao(db, Atividade, cenario["id"], 1,
                       {"valor": (None, "20"), "canal": (None, "EMAIL")}, cenario["bia"])

    assert erro.value.campos == ["valor"]
    assert erro.value.atualizado_por == "Ana"
    assert erro.value.atual["valor"] == "10.00"
    assert erro.value.atual["version"] == 2
    registro = _recarregar(db, cenario["id"])
    assert registro.valor == Decimal("10")
    assert registro.canal is None  # canal NÃO foi gravado
    assert registro.version == 2


def test_mesmo_valor_nao_conflita(db, cenario):
    aplicar_edicao(db, Atividade, cenario["id"], 1, {"valor": (None, "10")}, cenario["ana"])
    aplicar_edicao(db, Atividade, cenario["id"], 1, {"valor": (None, "10.00")}, cenario["bia"])
    assert _recarregar(db, cenario["id"]).valor == Decimal("10")


def test_valores_normalizados_sao_iguais(db, cenario):
    aplicar_edicao(db, Atividade, cenario["id"], 1,
                   {"valor": (None, "4250"), "data_envio": (None, "2025-11-17"), "canal": (None, "EMAIL")},
                   cenario["ana"])
    # B viu os mesmos valores, em outros formatos: nada de conflito
    aplicar_edicao(db, Atividade, cenario["id"], 1,
                   {"valor": (None, Decimal("4250.00")), "data_envio": ("", date(2025, 11, 17)),
                    "canal": (None, Canal.EMAIL)},
                   cenario["bia"])


def test_campo_nao_editavel_levanta_value_error(db, cenario):
    with pytest.raises(ValueError):
        aplicar_edicao(db, Atividade, cenario["id"], 1, {"version": (1, 99)}, cenario["ana"])


def test_exclusao_versao_antiga_conflita(db, cenario):
    aplicar_edicao(db, Atividade, cenario["id"], 1, {"valor": (None, "10")}, cenario["ana"])
    with pytest.raises(ConflitoEdicao):
        excluir_com_versao(db, Atividade, cenario["id"], 1, cenario["bia"])
    assert _recarregar(db, cenario["id"]) is not None

    snapshot = excluir_com_versao(db, Atividade, cenario["id"], 2, cenario["bia"])
    assert snapshot["id"] == cenario["id"]
    assert _recarregar(db, cenario["id"]) is None


def test_editar_excluido_levanta_registro_excluido(db, cenario):
    excluir_com_versao(db, Atividade, cenario["id"], 1, cenario["ana"])
    with pytest.raises(RegistroExcluido) as erro:
        aplicar_edicao(db, Atividade, cenario["id"], 1, {"valor": (None, "10")}, cenario["bia"])
    assert erro.value.id == cenario["id"]


def _sessoes_esperando_trava(sessao) -> int:
    """Quantas conexões estão paradas esperando uma trava (pg_locks é lido ao vivo)."""
    return sessao.execute(text("SELECT count(DISTINCT pid) FROM pg_locks WHERE NOT granted")).scalar_one()


def test_threads_simultaneas_nao_perdem_gravacao(db, cenario, engine_teste):
    nova_sessao = sessionmaker(bind=engine_teste)
    largada = threading.Barrier(3)  # as duas threads + o teste partem juntos
    erros = []

    def editar(alteracoes, usuario_id):
        try:
            with nova_sessao() as sessao:
                largada.wait()
                aplicar_edicao(sessao, Atividade, cenario["id"], 1, alteracoes, usuario_id)
        except Exception as exc:  # noqa: BLE001  (repassado ao teste abaixo)
            erros.append(exc)

    threads = [threading.Thread(target=editar, args=({"valor": (None, "10")}, cenario["ana"])),
               threading.Thread(target=editar, args=({"canal": (None, "WHATSAPP")}, cenario["bia"]))]
    # Uma 3ª sessão segura a linha enquanto as duas threads chegam: assim elas se sobrepõem de
    # verdade (sem a trava do serviço, as duas leriam a versão 1 e uma apagaria a outra).
    with nova_sessao() as porteiro:
        porteiro.get(Atividade, cenario["id"], with_for_update=True)
        for t in threads:
            t.start()
        largada.wait()
        limite = time.monotonic() + 15
        while _sessoes_esperando_trava(porteiro) < 2 and time.monotonic() < limite:
            time.sleep(0.05)
        porteiro.commit()  # solta a linha: as duas threads seguem
    for t in threads:
        t.join(timeout=30)

    assert erros == []
    registro = _recarregar(db, cenario["id"])
    assert registro.valor == Decimal("10")
    assert registro.canal == Canal.WHATSAPP
    assert registro.version == 3
