"""Testes da exportação: texto das células, lançamentos (xlsx/csv) e matriz mensal."""
from datetime import date
from decimal import Decimal
from io import BytesIO

import pandas as pd
import pytest
from openpyxl import load_workbook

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


def test_exporta_planilha_completa(logado, db):
    """Uma aba MM-AAAA por competência (da mais antiga à mais recente); blocos Presumido/Real e Simples."""
    beta = Empresa(razao_social="BETA SA", regime_atual=Regime.PRESUMIDO_REAL, cnpj="22222222000122")
    sped = TipoObrigacao(nome="Sped Fiscal", regime=Regime.PRESUMIDO_REAL, ordem=1)
    alfa = db.query(Empresa).filter_by(razao_social="ALFA LTDA").one()
    db.add_all([beta, sped])
    db.flush()
    db.add_all([Carteira(empresa_id=beta.id, competencia=COMP, regime=Regime.PRESUMIDO_REAL, ordem=1),
                Carteira(empresa_id=alfa.id, competencia=date(2026, 10, 1), regime=Regime.SIMPLES, ordem=1)])
    db.add(Atividade(empresa_id=beta.id, competencia=COMP, tipo_obrigacao_id=sped.id,
                     situacao=Situacao.SEM_MOVIMENTO))
    db.commit()

    resposta = logado.get("/api/exportar/completa")
    assert resposta.status_code == 200
    assert resposta.headers["content-disposition"] == (
        f'attachment; filename="controle_fiscal_completo_{date.today().isoformat()}.xlsx"')
    abas = pd.read_excel(BytesIO(resposta.content), sheet_name=None, header=None, dtype=str)
    assert list(abas) == ["10-2026", "11-2026"]
    # outubro: só o bloco Simples (o Presumido/Real, sem carteira no mês, é omitido)
    assert abas["10-2026"].iloc[0, 0] == "Simples Nacional"
    assert abas["10-2026"].shape[0] == 3
    # novembro: Presumido/Real, linha em branco, Simples
    novembro = abas["11-2026"]
    assert list(novembro.iloc[0].dropna()) == ["Lucro Presumido/Real"]
    assert list(novembro.iloc[1].dropna()) == ["EMPRESA", "CNPJ", "Sped Fiscal"]
    assert list(novembro.iloc[2].dropna()) == ["BETA SA", "22222222000122", "S/MOVIMENTO"]
    assert novembro.iloc[4, 0] == "Simples Nacional"
    assert list(novembro.iloc[5].dropna()) == ["EMPRESA", "CNPJ", "DAS", "DMS"]
    assert list(novembro.iloc[6, :3]) == ["ALFA LTDA", "11111111000111", "1.725,39"]
    assert novembro.iloc[6, 3] == "17/11/2026 whats"


def test_exporta_completa_exige_login(client):
    assert client.get("/api/exportar/completa").status_code == 401


@pytest.mark.parametrize("rota", ["/api/exportar/lancamentos?formato=xlsx", "/api/exportar/completa",
                                  "/api/exportar/matriz?competencia=2026-11&regime=SIMPLES"])
def test_texto_com_igual_nao_vira_formula_no_xlsx(logado, db, rota):
    empresa = db.query(Empresa).one()
    empresa.razao_social = '=HYPERLINK("http://x","clique")'
    db.query(Carteira).update({"nome_no_mes": None})
    db.commit()
    livro = load_workbook(BytesIO(logado.get(rota).content))
    celulas = [c for aba in livro for linha in aba.iter_rows() for c in linha]
    assert not [c.value for c in celulas if c.data_type == "f"]
    assert empresa.razao_social in [c.value for c in celulas]  # o texto continua igual


@pytest.mark.parametrize("texto", ["=1+1", "+55 71", "-2", "@x"])
def test_texto_perigoso_no_csv_ganha_apostrofo(logado, db, texto):
    db.query(Atividade).update({"observacao": texto})
    db.commit()
    conteudo = logado.get("/api/exportar/lancamentos?formato=csv").content.decode("utf-8-sig")
    assert f"'{texto}" in conteudo
