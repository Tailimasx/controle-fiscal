"""Testes da exportação: texto das células, lançamentos (xlsx/csv) e matriz mensal."""
from datetime import date
from decimal import Decimal
from io import BytesIO

import pandas as pd
import pytest

from app.auth import hash_senha
from app.models import (Atividade, Canal, Carteira, Empresa, Regime, Situacao, TipoObrigacao, Usuario)
from app.services.exportador import texto_celula

COMP = date(2026, 11, 1)


@pytest.fixture
def logado(client, db):
    ana = Usuario(nome="Ana", login="ana", senha_hash=hash_senha("segredo"))
    empresa = Empresa(razao_social="ALFA LTDA", regime_atual=Regime.SIMPLES, cnpj="11111111000111")
    das = TipoObrigacao(nome="DAS", regime=Regime.SIMPLES, ordem=1, dia_vencimento=10)
    dms = TipoObrigacao(nome="DMS", regime=Regime.SIMPLES, ordem=2)
    db.add_all([ana, empresa, das, dms])
    db.flush()
    db.add(Carteira(empresa_id=empresa.id, competencia=COMP, regime=Regime.SIMPLES, ordem=1))
    base = {"empresa_id": empresa.id, "competencia": COMP, "responsavel_id": ana.id}
    db.add_all([
        Atividade(tipo_obrigacao_id=das.id, situacao=Situacao.CONCLUIDO, valor=Decimal("1725.39"), **base),
        Atividade(tipo_obrigacao_id=dms.id, situacao=Situacao.CONCLUIDO, data_envio=date(2026, 11, 17),
                  canal=Canal.WHATSAPP, observacao="enviado", **base),
        Atividade(tipo_obrigacao_id=dms.id, situacao=Situacao.PENDENTE, **{**base, "competencia": date(2026, 10, 1)}),
    ])
    db.commit()
    assert client.post("/api/login", json={"login": "ana", "senha": "segredo"}).status_code == 200
    return client


def test_texto_celula_envio():
    assert texto_celula([Atividade(situacao=Situacao.CONCLUIDO, data_envio=date(2025, 11, 17),
                                   canal=Canal.WHATSAPP)]) == "17/11/2025 whats"
    assert texto_celula([Atividade(situacao=Situacao.CONCLUIDO, data_envio=date(2025, 11, 13),
                                   canal=Canal.EMAIL_WHATSAPP)]) == "13/11/2025 whats/email"


def test_texto_celula_valor():
    assert texto_celula([Atividade(situacao=Situacao.CONCLUIDO, valor=Decimal("1725.39"))]) == "1.725,39"
    assert texto_celula([Atividade(situacao=Situacao.CONCLUIDO, valor=Decimal("0"))]) == "0,00"


def test_texto_celula_demais_casos():
    assert texto_celula([Atividade(situacao=Situacao.CONCLUIDO, data_conclusao=date(2025, 11, 4))]) == "04/11/2025"
    assert texto_celula([Atividade(situacao=Situacao.SEM_MOVIMENTO)]) == "S/MOVIMENTO"
    assert texto_celula([Atividade(situacao=Situacao.AGUARDANDO_CLIENTE)]) == "NADA REC"
    assert texto_celula([Atividade(situacao=Situacao.PENDENTE, observacao="faltam notas")]) == "faltam notas"
    assert texto_celula([Atividade(situacao=Situacao.PENDENTE)]) == ""
    assert texto_celula([Atividade(situacao=Situacao.SEM_MOVIMENTO),
                         Atividade(situacao=Situacao.AGUARDANDO_CLIENTE)]) == "S/MOVIMENTO | NADA REC"


def test_exporta_xlsx_abre_com_pandas(logado):
    resposta = logado.get("/api/exportar/lancamentos", params={"formato": "xlsx", "competencia": "2026-11"})
    assert resposta.status_code == 200
    assert resposta.headers["content-disposition"] == 'attachment; filename="lancamentos_2026-11.xlsx"'
    tabela = pd.read_excel(BytesIO(resposta.content))
    assert list(tabela.columns) == ["Empresa", "CNPJ", "Competência", "Obrigação", "Situação", "Data conclusão",
                                    "Valor", "Data envio", "Canal", "Responsável", "Observação"]
    assert len(tabela) == 2
    das = tabela[tabela["Obrigação"] == "DAS"].iloc[0]
    assert das["Valor"] == 1725.39 and das["Responsável"] == "Ana" and das["Situação"] == "Concluído"


def test_exporta_sem_filtro_traz_tudo_e_atrasado(logado):
    resposta = logado.get("/api/exportar/lancamentos")  # padrão xlsx, sem paginar
    assert resposta.headers["content-disposition"] == 'attachment; filename="lancamentos.xlsx"'
    tabela = pd.read_excel(BytesIO(resposta.content))
    assert len(tabela) == 3
    assert "Pendente" in set(tabela["Situação"])  # DMS sem vencimento nunca atrasa


def test_csv_bom_e_ponto_e_virgula(logado):
    resposta = logado.get("/api/exportar/lancamentos", params={"formato": "csv", "competencia": "2026-11"})
    assert resposta.headers["content-type"].startswith("text/csv")
    assert resposta.content.startswith(b"\xef\xbb\xbf")
    linhas = resposta.content.decode("utf-8-sig").splitlines()
    assert linhas[0].startswith("Empresa;CNPJ;Competência;")
    assert any("1.725,39" in linha and "ALFA LTDA" in linha for linha in linhas)
    assert any("17/11/2026" in linha and "WhatsApp" in linha for linha in linhas)


def test_exporta_filtro_invalido_422_e_sem_login_401(logado, client):
    assert logado.get("/api/exportar/lancamentos", params={"situacao": "XX"}).status_code == 422
    assert logado.get("/api/exportar/lancamentos", params={"formato": "pdf"}).status_code == 422
    logado.post("/api/logout")
    assert client.get("/api/exportar/lancamentos").status_code == 401
    assert client.get("/api/exportar/matriz", params={"competencia": "2026-11", "regime": "SIMPLES"}).status_code == 401


def test_exporta_matriz(logado):
    resposta = logado.get("/api/exportar/matriz", params={"competencia": "2026-11", "regime": "SIMPLES"})
    assert resposta.status_code == 200
    assert resposta.headers["content-disposition"] == 'attachment; filename="controle_2026-11_simples.xlsx"'
    tabela = pd.read_excel(BytesIO(resposta.content), dtype=str)
    assert list(tabela.columns) == ["Empresa", "CNPJ", "DAS", "DMS"]
    linha = tabela.iloc[0]
    assert (linha["Empresa"], linha["DAS"], linha["DMS"]) == ("ALFA LTDA", "1.725,39", "17/11/2026 whats")
