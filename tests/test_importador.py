"""Testes do importador da planilha de referência."""
from datetime import date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.models import (Atividade, Canal, Carteira, Empresa, Origem, Regime, Situacao,
                        TipoObrigacao, Usuario)
from app.services.importador import JaImportadoError, importar, interpretar_celula
from tests.fixtures import gerar_planilha


# ---------- Unidade: interpretação de uma célula de obrigação ----------

def test_celula_vazia():
    assert interpretar_celula(None, False) is None
    assert interpretar_celula("   ", False) is None


def test_textos_conhecidos():
    assert interpretar_celula("S/MOVIMENTO", False).situacao == Situacao.SEM_MOVIMENTO
    assert interpretar_celula("S/M", False).situacao == Situacao.SEM_MOVIMENTO
    assert interpretar_celula("NADA REC", False).situacao == Situacao.AGUARDANDO_CLIENTE
    assert interpretar_celula("JÁ PAGO", False).situacao == Situacao.CONCLUIDO
    assert interpretar_celula("ok", False).situacao == Situacao.CONCLUIDO


def test_erros_de_digitacao_conhecidos():
    for texto in ("S/MOVIMWNTO", "S/MOVIMENTI", "S/MOV"):
        c = interpretar_celula(texto, False)
        assert c.situacao == Situacao.SEM_MOVIMENTO and c.texto_original == texto
    c = interpretar_celula("PAGO", False)
    assert c.situacao == Situacao.CONCLUIDO and c.texto_original == "PAGO"
    # O que não é reconhecido continua pendente (sem adivinhar)
    assert interpretar_celula("-", False).situacao == Situacao.PENDENTE
    assert interpretar_celula("02/02/206", False).situacao == Situacao.PENDENTE


def test_envio_com_canal():
    c = interpretar_celula(" 17/11/2025 Whats ", False)
    assert (c.data_envio, c.canal, c.situacao) == (date(2025, 11, 17), Canal.WHATSAPP, Situacao.CONCLUIDO)
    assert interpretar_celula("13/11/2025 whats/email", False).canal == Canal.EMAIL_WHATSAPP
    assert interpretar_celula("06/11/2025 email", False).canal == Canal.EMAIL
    # Formato certo, mas data inexistente: não derruba a importação, fica pendente
    c = interpretar_celula("31/02/2026 email", False)
    assert c.situacao == Situacao.PENDENTE and c.observacao == "31/02/2026 email"


def test_valores_e_datas():
    assert interpretar_celula(9119.700000000001, False).valor == Decimal("9119.70")
    assert interpretar_celula(0, False).valor == Decimal("0")
    assert interpretar_celula(0, False).situacao == Situacao.CONCLUIDO
    assert interpretar_celula(datetime(2025, 11, 4), True).data_conclusao == date(2025, 11, 4)


def test_outro_texto_fica_pendente():
    c = interpretar_celula("VER COM CLIENTE", False)
    assert c.situacao == Situacao.PENDENTE and c.observacao == "VER COM CLIENTE"
    assert c.texto_original == "VER COM CLIENTE"


# ---------- Integração: planilha mínima gerada em tmp_path ----------

@pytest.fixture
def planilha(tmp_path):
    return gerar_planilha(tmp_path)


@pytest.fixture
def usuario_importacao(db):
    usuario = Usuario(login="importacao", nome="Importação", ativo=False, senha_hash="x")
    db.add(usuario)
    db.commit()
    return usuario


def _contar(db, modelo, *filtros) -> int:
    return db.scalar(select(func.count()).select_from(modelo).where(*filtros))


def test_importa_carteira_por_competencia(db, planilha, usuario_importacao):
    resumo = importar(db, planilha)
    assert resumo.empresas == 5
    assert resumo.carteira == 8
    assert resumo.atividades == 10
    assert resumo.por_aba["10-2025"] == {"presumido_real": 2, "simples": 2, "atividades": 7}
    assert resumo.por_aba["11-2025"] == {"presumido_real": 2, "simples": 2, "atividades": 3}
    assert "Planilha2" not in resumo.por_aba
    # rótulo MEI, linha sem nome com dado, valor sem cabeçalho e DELTA repetida
    assert [i.split()[0] for i in resumo.ignoradas] == [
        "10-2025!A9", "10-2025!A10", "11-2025!K7", "11-2025!A9"]
    assert "sem cabeçalho" in resumo.ignoradas[2]
    assert _contar(db, Carteira, Carteira.competencia == date(2025, 10, 1)) == 4
    assert _contar(db, Carteira, Carteira.competencia == date(2025, 11, 1)) == 4
    # Empresa sem CNPJ casada pelo nome com espaços colapsados nas duas abas
    padaria = db.scalars(select(Empresa).where(Empresa.razao_social == "PADARIA SEM CNPJ")).one()
    assert padaria.cnpj is None
    assert _contar(db, Carteira, Carteira.empresa_id == padaria.id) == 2
    # Tipos de obrigação criados pelos cabeçalhos, com a ordem da coluna
    sped = db.scalars(select(TipoObrigacao).where(TipoObrigacao.nome == "Sped Fiscal")).one()
    assert (sped.regime, sped.ordem) == (Regime.PRESUMIDO_REAL, 9)


def test_celulas_gravadas(db, planilha, usuario_importacao):
    importar(db, planilha)
    ativ = {a.origem_celula: a for a in db.scalars(select(Atividade))}
    assert ativ["10-2025!G2"].data_conclusao == date(2025, 11, 4)
    assert ativ["10-2025!H2"].valor == Decimal("1725.39")
    assert (ativ["10-2025!I2"].data_envio, ativ["10-2025!I2"].canal) == (date(2025, 11, 6), Canal.EMAIL)
    assert ativ["10-2025!G3"].situacao == Situacao.SEM_MOVIMENTO
    assert ativ["10-2025!H7"].valor == Decimal("0")
    assert all(a.origem == Origem.IMPORTACAO and a.responsavel_id == usuario_importacao.id
               for a in ativ.values())
    assert ativ["11-2025!H2"].competencia == date(2025, 11, 1)
    assert "11-2025!G2" not in ativ  # célula vazia não cria lançamento


def test_cnpj_troca_regime(db, planilha, usuario_importacao):
    importar(db, planilha)
    gama = db.scalars(select(Empresa).where(Empresa.cnpj == "33333333000133")).one()
    # Nome e regime atuais vêm da aba mais recente
    assert (gama.razao_social, gama.regime_atual) == ("GAMA LTDA", Regime.PRESUMIDO_REAL)
    carteiras = db.scalars(select(Carteira).where(Carteira.empresa_id == gama.id)
                           .order_by(Carteira.competencia)).all()
    assert [(c.regime, c.nome_no_mes) for c in carteiras] == [
        (Regime.SIMPLES, "GAMA ME"), (Regime.PRESUMIDO_REAL, "GAMA LTDA")]


def test_comentario_vira_observacao(db, planilha, usuario_importacao):
    importar(db, planilha)
    atividade = db.scalars(select(Atividade).where(Atividade.origem_celula == "10-2025!H3")).one()
    assert atividade.observacao == "[OMNI] nota de serviço"
    assert atividade.situacao == Situacao.PENDENTE


def test_reimportar_sem_recriar_recusa(db, planilha, usuario_importacao):
    importar(db, planilha)
    with pytest.raises(JaImportadoError):
        importar(db, planilha)


def test_recriar_preserva_manual(db, planilha, usuario_importacao):
    primeira = importar(db, planilha)
    empresa = db.scalars(select(Empresa).where(Empresa.cnpj == "11111111000111")).one()
    tipo = db.scalars(select(TipoObrigacao)).first()
    db.add(Atividade(empresa_id=empresa.id, competencia=date(2025, 10, 1), tipo_obrigacao_id=tipo.id,
                     situacao=Situacao.PENDENTE, origem=Origem.MANUAL, observacao="lançada à mão"))
    db.commit()

    segunda = importar(db, planilha, recriar=True)

    assert _contar(db, Atividade, Atividade.origem == Origem.MANUAL) == 1
    assert _contar(db, Atividade, Atividade.origem == Origem.IMPORTACAO) == primeira.atividades
    assert segunda.atividades == primeira.atividades
    assert _contar(db, Empresa) == 5  # empresas reaproveitadas, não duplicadas
    assert _contar(db, Carteira) == 8


def test_resumo_em_markdown(db, planilha, usuario_importacao):
    texto = importar(db, planilha).como_markdown()
    assert "10-2025" in texto and "MEI" in texto
