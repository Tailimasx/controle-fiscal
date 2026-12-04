"""Testes da API: login, empresas, atividades, carteira mensal e matriz."""
import threading
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.auth import hash_senha
from app.db import get_db
from app.main import app
from app.models import Atividade, Canal, Carteira, Empresa, Regime, Situacao, TipoObrigacao, Usuario
from app.services.eventos import broadcaster

HASH = hash_senha("segredo")  # uma vez só: PBKDF2 é lento de propósito


@pytest.fixture
def cenario(db):
    """Duas usuárias, o usuário técnico (inativo), uma empresa e dois tipos (um com vencimento)."""
    ana = Usuario(nome="Ana", login="ana", senha_hash=HASH)
    bia = Usuario(nome="Bia", login="bia", senha_hash=HASH)
    tecnico = Usuario(nome="Importação", login="importacao", senha_hash=HASH, ativo=False)
    empresa = Empresa(razao_social="ALFA LTDA", regime_atual=Regime.SIMPLES, cnpj="11111111000111")
    das = TipoObrigacao(nome="DAS", regime=Regime.SIMPLES, ordem=1, dia_vencimento=10)
    dms = TipoObrigacao(nome="DMS", regime=Regime.SIMPLES, ordem=2)
    db.add_all([ana, bia, tecnico, empresa, das, dms])
    db.commit()
    return {"ana": ana.id, "bia": bia.id, "empresa": empresa.id, "das": das.id, "dms": dms.id}


@pytest.fixture
def logado(client, cenario):
    """Cliente já autenticado como Ana."""
    assert client.post("/api/login", json={"login": "ana", "senha": "segredo"}).status_code == 200
    return client


def _atividade(db, cenario, **campos):
    dados = {"empresa_id": cenario["empresa"], "competencia": date(2026, 11, 1),
             "tipo_obrigacao_id": cenario["dms"], "situacao": Situacao.PENDENTE, **campos}
    atividade = Atividade(**dados)
    db.add(atividade)
    db.commit()
    return atividade.id


def _put(cliente, id_, version, alteracoes, **extra):
    corpo = {"version": version, "alteracoes": {c: {"de": de, "para": para} for c, (de, para) in alteracoes.items()},
             **extra}
    return cliente.put(f"/api/atividades/{id_}", json=corpo)


# ---------- login ----------

def test_sem_login_401(client):
    for rota in ("/api/me", "/api/empresas", "/api/atividades", "/api/competencias"):
        resposta = client.get(rota)
        assert resposta.status_code == 401
        assert resposta.json() == {"detail": "Sessão expirada. Entre novamente."}


def test_login_ok_e_me(client, cenario):
    resposta = client.post("/api/login", json={"login": "ana", "senha": "segredo"})
    assert resposta.status_code == 200
    assert client.get("/api/me").json() == {"id": cenario["ana"], "nome": "Ana", "login": "ana", "admin": False}
    client.post("/api/logout")
    assert client.get("/api/me").status_code == 401


def test_login_senha_errada_401(client, cenario):
    assert client.post("/api/login", json={"login": "ana", "senha": "errada"}).status_code == 401
    assert client.post("/api/login", json={"login": "ninguem", "senha": "segredo"}).status_code == 401
    assert client.get("/api/me").status_code == 401


def test_usuario_importacao_nao_loga(client, cenario):
    assert client.post("/api/login", json={"login": "importacao", "senha": "segredo"}).status_code == 401


def test_listar_usuarios_so_ativos_sem_tecnico(client, db, cenario):
    assert client.get("/api/usuarios").status_code == 401
    # mesmo ativo por engano, o usuário técnico não aparece como responsável
    db.query(Usuario).filter_by(login="importacao").update({"ativo": True})
    db.add(Usuario(nome="Carla", login="carla", senha_hash=HASH, ativo=False))
    db.commit()
    assert client.post("/api/login", json={"login": "ana", "senha": "segredo"}).status_code == 200
    assert client.get("/api/usuarios").json() == [
        {"id": cenario["ana"], "nome": "Ana", "login": "ana"},
        {"id": cenario["bia"], "nome": "Bia", "login": "bia"}]


# ---------- atividades ----------

def test_criar_atividade_registra_responsavel(logado, db, cenario):
    _carteira(db, cenario, date(2026, 11, 1))
    resposta = logado.post("/api/atividades", json={
        "empresa_id": cenario["empresa"], "competencia": "2026-11", "tipo_obrigacao_id": cenario["das"]})
    assert resposta.status_code == 201
    item = resposta.json()
    assert item["origem"] == "MANUAL" and item["situacao"] == "PENDENTE"
    assert item["empresa_nome"] == "ALFA LTDA" and item["empresa_cnpj"] == "11111111000111" and item["tipo_nome"] == "DAS"
    assert item["regime"] == "SIMPLES"
    assert item["responsavel_nome"] == "Ana" and item["competencia"] == "2026-11"
    registro = db.get(Atividade, item["id"])
    assert registro.criado_por == cenario["ana"] == registro.responsavel_id == registro.atualizado_por


def test_criar_atividade_invalida_422(logado, cenario):
    base = {"empresa_id": cenario["empresa"], "competencia": "2026-11", "tipo_obrigacao_id": cenario["das"]}
    assert logado.post("/api/atividades", json={**base, "data_envio": "2026-11-17"}).status_code == 422  # sem canal
    assert logado.post("/api/atividades", json={**base, "competencia": "2026-13"}).status_code == 422
    assert logado.post("/api/atividades", json={**base, "valor": "-5"}).status_code == 422
    assert logado.post("/api/atividades", json={**base, "empresa_id": 999}).status_code == 422


def test_valor_formato_brasileiro(logado, db, cenario):
    _carteira(db, cenario, date(2026, 11, 1))
    base = {"empresa_id": cenario["empresa"], "competencia": "2026-11", "tipo_obrigacao_id": cenario["das"]}
    for texto, esperado in (("1.234,56", "1234.56"), ("1234.56", "1234.56"), (1234.56, "1234.56"), ("10,5", "10.50")):
        resposta = logado.post("/api/atividades", json={**base, "valor": texto})
        assert resposta.status_code == 201, texto
        assert Decimal(resposta.json()["valor"]) == Decimal(esperado)
    assert logado.post("/api/atividades", json={**base, "valor": "abc"}).status_code == 422
    assert logado.post("/api/atividades", json={**base, "valor": "1,234"}).status_code == 422  # 3 casas


def test_put_aplica_e_responde_registro(logado, db, cenario):
    id_ = _atividade(db, cenario)
    resposta = _put(logado, id_, 1, {"valor": (None, "1.234,56"), "canal": (None, "EMAIL"),
                                     "data_envio": ("", "2026-11-17")})
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["registro"]["version"] == 2 and Decimal(corpo["registro"]["valor"]) == Decimal("1234.56")
    assert corpo["registro"]["canal"] == "EMAIL" and corpo["mesclados"] == []
    db.expire_all()
    assert db.get(Atividade, id_).canal == Canal.EMAIL


def test_put_mescla_informa_campos_de_outra_pessoa(logado, db, cenario):
    id_ = _atividade(db, cenario)
    visto = {"situacao": "PENDENTE", "valor": None, "observacao": None, "id": id_, "version": 1}
    assert _put(logado, id_, 1, {"valor": (None, "10")}).status_code == 200  # a "outra pessoa"
    resposta = _put(logado, id_, 1, {"observacao": (None, "ok")}, vistos=visto)
    assert resposta.status_code == 200
    assert resposta.json()["mesclados"] == ["valor"]
    assert resposta.json()["registro"]["version"] == 3


def test_put_conflito_409_formato(logado, db, cenario):
    id_ = _atividade(db, cenario)
    assert _put(logado, id_, 1, {"valor": (None, "10")}).status_code == 200
    resposta = _put(logado, id_, 1, {"valor": (None, "20"), "observacao": (None, "x")})
    assert resposta.status_code == 409
    detalhe = resposta.json()["detail"]
    assert detalhe["mensagem"].startswith("Ana alterou este lançamento às ")
    assert detalhe["campos"] == ["valor"]
    assert detalhe["atual"]["valor"] == "10.00" and detalhe["atual"]["version"] == 2
    assert detalhe["atualizado_por"] == "Ana" and detalhe["atualizado_em"]
    db.expire_all()
    assert db.get(Atividade, id_).observacao is None  # nada foi gravado


def test_put_excluido_404_mensagem(logado, db, cenario):
    id_ = _atividade(db, cenario)
    assert logado.delete(f"/api/atividades/{id_}", params={"version": 1}).status_code == 204
    resposta = _put(logado, id_, 1, {"valor": (None, "10")})
    assert resposta.status_code == 404
    assert resposta.json() == {"detail": "Este lançamento foi excluído."}


def test_put_valida_antes_de_gravar_422(logado, db, cenario):
    id_ = _atividade(db, cenario)
    invalidos = [{"valor": (None, "abc")}, {"situacao": ("PENDENTE", "")}, {"situacao": ("PENDENTE", "XYZ")},
                 {"data_envio": (None, "2026-02-30")}, {"canal": (None, "FAX")}, {"version": (1, 5)},
                 {"valor": ("abc", "10")}, {"data_envio": (None, "2026-11-17")},  # canal faltando
                 {"responsavel_id": (None, 9999)}]
    for alteracoes in invalidos:
        assert _put(logado, id_, 1, alteracoes).status_code == 422, alteracoes
    assert logado.put(f"/api/atividades/{id_}", json={"version": 1, "alteracoes": {}}).status_code == 422
    db.expire_all()
    assert db.get(Atividade, id_).version == 1  # nenhuma gravação; e a sessão segue utilizável


def test_delete_atividade_com_versao(logado, db, cenario):
    id_ = _atividade(db, cenario)
    assert _put(logado, id_, 1, {"valor": (None, "10")}).status_code == 200
    resposta = logado.delete(f"/api/atividades/{id_}", params={"version": 1})
    assert resposta.status_code == 409 and resposta.json()["detail"]["campos"] == []
    assert logado.delete(f"/api/atividades/{id_}", params={"version": 2}).status_code == 204
    assert logado.get(f"/api/atividades/{id_}").status_code == 404


def test_filtros_atividades(logado, db, cenario):
    # DAS vence dia 10 do mês seguinte: janeiro/2025 pendente já está atrasado; DMS não tem vencimento
    atrasada = _atividade(db, cenario, competencia=date(2025, 1, 1), tipo_obrigacao_id=cenario["das"])
    sem_prazo = _atividade(db, cenario, competencia=date(2025, 1, 1), tipo_obrigacao_id=cenario["dms"])
    concluida = _atividade(db, cenario, competencia=date(2025, 1, 1), tipo_obrigacao_id=cenario["das"],
                           situacao=Situacao.CONCLUIDO)
    outro_mes = _atividade(db, cenario, competencia=date(2025, 2, 1), tipo_obrigacao_id=cenario["das"],
                           observacao="Parcela 100%")

    def ids(**params):
        corpo = logado.get("/api/atividades", params=params).json()
        assert corpo["total"] == len(corpo["itens"])
        return {i["id"] for i in corpo["itens"]}

    assert ids(competencia="2025-01", situacao="ATRASADO") == {atrasada}
    assert ids(competencia="2025-01", situacao="PENDENTE") == {sem_prazo}  # atrasada não conta como pendente
    assert ids(situacao="CONCLUIDO") == {concluida}
    assert ids(competencia="2025-02") == {outro_mes}
    assert ids(tipo_id=cenario["dms"]) == {sem_prazo}
    assert ids(q="alfa", competencia="2025-01") == {atrasada, sem_prazo, concluida}
    assert ids(q="100%") == {outro_mes}
    assert ids(q="11.111.111/0001-11", canal="") == {atrasada, sem_prazo, concluida, outro_mes}
    assert ids(regime="PRESUMIDO_REAL") == set()
    item = next(i for i in logado.get("/api/atividades", params={"situacao": "ATRASADO"}).json()["itens"])
    assert item["situacao_exibida"] == "ATRASADO" and item["situacao"] == "PENDENTE"

    pagina = logado.get("/api/atividades", params={"por_pagina": 2, "pagina": 2, "ordem": "-competencia"}).json()
    assert pagina["total"] == 4 and len(pagina["itens"]) == 2
    assert logado.get("/api/atividades", params={"ordem": "senha"}).status_code == 422
    assert logado.get("/api/atividades", params={"situacao": "X"}).status_code == 422


def test_evento_publicado_apos_gravar(logado, db, cenario, monkeypatch):
    eventos = []
    monkeypatch.setattr(broadcaster, "publicar", lambda e: eventos.append(e))
    id_ = _atividade(db, cenario)
    assert _put(logado, id_, 1, {"valor": (None, "10")}).status_code == 200
    assert _put(logado, id_, 1, {"valor": (None, "20")}).status_code == 409  # conflito: nada publicado
    assert len(eventos) == 1
    evento = eventos[0]
    assert evento["acao"] == "alterado" and evento["entidade"] == "atividade" and evento["id"] == id_
    assert evento["version"] == 2 and evento["por"] == "Ana" and evento["competencia"] == "2026-11"
    assert evento["por_id"] == cenario["ana"]
    assert evento["em"]


# ---------- empresas e tipos ----------

def test_empresas_crud(logado, db, cenario):
    resposta = logado.post("/api/empresas", json={"razao_social": "NOVA SA", "regime_atual": "SIMPLES",
                                                  "cnpj": "22.222.222/0001-22", "municipio": ""})
    assert resposta.status_code == 201
    nova = resposta.json()
    assert nova["cnpj"] == "22222222000122" and nova["municipio"] is None and nova["version"] == 1
    assert logado.post("/api/empresas", json={"razao_social": "OUTRA", "regime_atual": "SIMPLES",
                                              "cnpj": "22222222000122"}).status_code == 409
    assert db.scalar(select(func.count()).select_from(Empresa)) == 2  # sessão segue utilizável

    assert [e["razao_social"] for e in logado.get("/api/empresas", params={"q": "nova"}).json()] == ["NOVA SA"]
    assert len(logado.get("/api/empresas", params={"ativo": "true"}).json()) == 2
    assert logado.get("/api/empresas/999").status_code == 404

    # inativar é um PUT; booleano precisa ser booleano de verdade
    corpo = {"version": 1, "alteracoes": {"ativo": {"de": True, "para": "false"}}}
    assert logado.put(f"/api/empresas/{nova['id']}", json=corpo).status_code == 422
    corpo["alteracoes"]["ativo"]["para"] = False
    resposta = logado.put(f"/api/empresas/{nova['id']}", json=corpo)
    assert resposta.status_code == 200 and resposta.json()["registro"]["ativo"] is False
    # CNPJ repetido numa edição: 409 e a trava é solta
    corpo = {"version": 2, "alteracoes": {"cnpj": {"de": "22222222000122", "para": "11111111000111"}}}
    assert logado.put(f"/api/empresas/{nova['id']}", json=corpo).status_code == 409
    assert logado.delete(f"/api/empresas/{nova['id']}", params={"version": 1}).status_code == 409  # versão velha
    assert logado.delete(f"/api/empresas/{nova['id']}", params={"version": 2}).status_code == 204
    # já excluída: a mensagem fala da empresa, não de lançamento
    for resposta in (logado.put(f"/api/empresas/{nova['id']}", json=corpo),
                     logado.delete(f"/api/empresas/{nova['id']}", params={"version": 2})):
        assert resposta.status_code == 404 and resposta.json() == {"detail": "Esta empresa foi excluída."}


def test_excluir_empresa_com_lancamentos_409(logado, db, cenario):
    _atividade(db, cenario)
    resposta = logado.delete(f"/api/empresas/{cenario['empresa']}", params={"version": 1})
    assert resposta.status_code == 409
    assert resposta.json() == {"detail": "Empresa possui lançamentos; inative-a em vez de excluir."}


def test_tipos_listar_e_editar_vencimento(logado, db, cenario):
    tipos = logado.get("/api/tipos", params={"regime": "SIMPLES"}).json()
    assert [t["nome"] for t in tipos] == ["DAS", "DMS"]
    assert logado.get("/api/tipos", params={"regime": "PRESUMIDO_REAL"}).json() == []
    assert logado.put(f"/api/tipos/{cenario['dms']}", json={"dia_vencimento": 20}).json()["dia_vencimento"] == 20
    assert logado.put(f"/api/tipos/{cenario['dms']}", json={"ativo": False}).json() == {
        "id": cenario["dms"], "nome": "DMS", "regime": "SIMPLES", "ordem": 2, "dia_vencimento": 20, "ativo": False}
    assert logado.put(f"/api/tipos/{cenario['dms']}", json={"dia_vencimento": None}).json()["dia_vencimento"] is None
    for invalido in ({"dia_vencimento": 32}, {"dia_vencimento": 0}, {"ativo": None}):
        assert logado.put(f"/api/tipos/{cenario['dms']}", json=invalido).status_code == 422


# ---------- competências, carteira e matriz ----------

def _carteira(db, cenario, competencia, empresas=1):
    """`empresas` linhas de carteira em SIMPLES; a primeira é a empresa do cenário."""
    ids = [cenario["empresa"]]
    for n in range(empresas - 1):
        outra = Empresa(razao_social=f"EMPRESA {n}", regime_atual=Regime.SIMPLES)
        db.add(outra)
        db.flush()
        ids.append(outra.id)
    db.add_all(Carteira(empresa_id=e, competencia=competencia, regime=Regime.SIMPLES, ordem=i)
               for i, e in enumerate(ids, start=1))
    db.commit()


def test_matriz_competencia_sem_carteira(logado, cenario):
    corpo = logado.get("/api/matriz", params={"competencia": "2030-01", "regime": "SIMPLES"}).json()
    assert corpo["aberta"] is False and corpo["linhas"] == []
    assert corpo["totais"]["CONCLUIDO"] == 0 and [t["nome"] for t in corpo["tipos"]] == ["DAS", "DMS"]


def test_matriz_celulas_ordem_e_totais(logado, db, cenario):
    _carteira(db, cenario, date(2026, 11, 1), empresas=2)
    db.get(Carteira, 1).ordem = 5  # a empresa do cenário passa para depois da outra
    db.commit()
    _atividade(db, cenario, tipo_obrigacao_id=cenario["das"], situacao=Situacao.CONCLUIDO)
    _atividade(db, cenario, tipo_obrigacao_id=cenario["das"])  # duas do mesmo tipo na mesma célula
    _atividade(db, cenario, competencia=date(2026, 10, 1))  # outro mês: fora

    corpo = logado.get("/api/matriz", params={"competencia": "2026-11", "regime": "SIMPLES"}).json()
    assert corpo["aberta"] is True
    assert [l["empresa"]["razao_social"] for l in corpo["linhas"]] == ["EMPRESA 0", "ALFA LTDA"]
    assert corpo["linhas"][1]["empresa"]["razao_social_cadastro"] == "ALFA LTDA"  # a busca do controle usa os dois nomes
    celulas = corpo["linhas"][1]["celulas"]
    assert [a["situacao"] for a in celulas[str(cenario["das"])]] == ["CONCLUIDO", "PENDENTE"]
    assert celulas.get(str(cenario["dms"])) is None
    assert corpo["totais"] == {"CONCLUIDO": 1, "SEM_MOVIMENTO": 0, "PENDENTE": 1,
                               "AGUARDANDO_CLIENTE": 0, "ATRASADO": 0}
    assert logado.get("/api/matriz", params={"competencia": "2026-11", "regime": "PRESUMIDO_REAL"}).json()["linhas"] == []


def test_painel_totais_por_situacao_e_responsavel(logado, db, cenario):
    antiga = date(2020, 1, 1)  # há muito vencida: DAS (vence dia 10) pendente fica ATRASADO; DMS (sem dia) não
    _atividade(db, cenario, competencia=antiga, tipo_obrigacao_id=cenario["das"], responsavel_id=cenario["ana"])
    _atividade(db, cenario, competencia=antiga, tipo_obrigacao_id=cenario["das"], situacao=Situacao.CONCLUIDO,
               responsavel_id=cenario["ana"])
    _atividade(db, cenario, competencia=antiga, responsavel_id=cenario["bia"])  # DMS pendente, sem vencimento
    _atividade(db, cenario, competencia=antiga, situacao=Situacao.SEM_MOVIMENTO)  # sem responsável
    _atividade(db, cenario, competencia=date(2020, 2, 1))  # outro mês: fora
    outro = Empresa(razao_social="BETA SA", regime_atual=Regime.PRESUMIDO_REAL)
    icms = TipoObrigacao(nome="ICMS", regime=Regime.PRESUMIDO_REAL, ordem=1)
    db.add_all([outro, icms])
    db.commit()
    db.add(Atividade(empresa_id=outro.id, competencia=antiga, tipo_obrigacao_id=icms.id,
                     situacao=Situacao.AGUARDANDO_CLIENTE, responsavel_id=cenario["bia"]))
    db.commit()

    todos = logado.get("/api/painel", params={"competencia": "2020-01"}).json()
    assert todos["regime"] is None
    assert todos["totais"] == {"CONCLUIDO": 1, "SEM_MOVIMENTO": 1, "PENDENTE": 1,
                               "AGUARDANDO_CLIENTE": 1, "ATRASADO": 1}
    linhas = {l["responsavel_id"]: l for l in todos["por_responsavel"]}
    assert linhas[cenario["ana"]]["nome"] == "Ana"
    assert linhas[cenario["ana"]]["totais"] == {"CONCLUIDO": 1, "SEM_MOVIMENTO": 0, "PENDENTE": 0,
                                                "AGUARDANDO_CLIENTE": 0, "ATRASADO": 1}
    assert linhas[cenario["bia"]]["totais"]["PENDENTE"] == 1 and linhas[cenario["bia"]]["totais"]["AGUARDANDO_CLIENTE"] == 1
    assert linhas[None]["nome"] is None and linhas[None]["totais"]["SEM_MOVIMENTO"] == 1

    simples = logado.get("/api/painel", params={"competencia": "2020-01", "regime": "SIMPLES"}).json()
    assert simples["regime"] == "SIMPLES" and simples["totais"]["AGUARDANDO_CLIENTE"] == 0
    assert sum(simples["totais"].values()) == 4
    assert logado.get("/api/painel", params={"competencia": "2030-01"}).json()["por_responsavel"] == []
    assert logado.get("/api/painel", params={"competencia": "2020-01", "regime": "X"}).status_code == 422
    assert logado.get("/api/painel", params={"competencia": "2020-01-15"}).status_code == 422


def test_abrir_competencia_copia_carteira(logado, db, cenario):
    _carteira(db, cenario, date(2026, 10, 1), empresas=3)
    inativa = db.get(Empresa, 3)
    inativa.ativo = False
    db.commit()

    resposta = logado.post("/api/competencias/2026-11/abrir")
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["ja_existia"] is False
    assert [c["empresa_id"] for c in corpo["carteira"]] == [1, 2]  # a inativa não vai
    assert logado.get("/api/competencias").json() == ["2026-11", "2026-10"]
    assert logado.post("/api/competencias/2026-13/abrir").status_code == 422


def test_abrir_competencia_sem_mes_anterior_422(logado, cenario):
    assert logado.post("/api/competencias/2026-11/abrir").status_code == 422


def test_abrir_competencia_janeiro_copia_dezembro(logado, db, cenario):
    _carteira(db, cenario, date(2025, 12, 1))
    assert logado.post("/api/competencias/2026-01/abrir").json()["ja_existia"] is False


def test_abrir_competencia_duas_vezes_nao_duplica(logado, db, cenario):
    _carteira(db, cenario, date(2026, 10, 1), empresas=3)
    primeira = logado.post("/api/competencias/2026-11/abrir").json()
    segunda = logado.post("/api/competencias/2026-11/abrir")
    assert segunda.status_code == 200
    assert primeira["ja_existia"] is False and segunda.json()["ja_existia"] is True
    assert segunda.json()["carteira"] == primeira["carteira"]
    assert db.scalar(select(func.count()).select_from(Carteira).where(Carteira.competencia == date(2026, 11, 1))) == 3


def test_abrir_competencia_simultaneo_nao_duplica(db, cenario, engine_teste):
    _carteira(db, cenario, date(2026, 10, 1), empresas=5)
    # cada requisição com a sua própria sessão (a sessão do teste não pode ser usada por duas threads)
    nova_sessao = sessionmaker(bind=engine_teste)

    def get_db_proprio():
        with nova_sessao() as sessao:
            yield sessao

    app.dependency_overrides[get_db] = get_db_proprio
    try:
        largada = threading.Barrier(2)
        respostas, erros = [], []

        def abrir():
            try:
                with TestClient(app) as cliente:
                    cliente.post("/api/login", json={"login": "ana", "senha": "segredo"})
                    largada.wait()
                    respostas.append(cliente.post("/api/competencias/2026-11/abrir"))
            except Exception as exc:  # noqa: BLE001  (repassado ao teste abaixo)
                erros.append(exc)

        threads = [threading.Thread(target=abrir) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
    finally:
        app.dependency_overrides.clear()

    assert not erros
    assert [r.status_code for r in respostas] == [200, 200]
    assert sorted(r.json()["ja_existia"] for r in respostas) == [False, True]
    assert all(len(r.json()["carteira"]) == 5 for r in respostas)
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Carteira).where(Carteira.competencia == date(2026, 11, 1))) == 5


def test_carteira_incluir_e_retirar(logado, db, cenario, monkeypatch):
    eventos = []
    monkeypatch.setattr(broadcaster, "publicar", lambda e: eventos.append(e))
    corpo = {"empresa_id": cenario["empresa"], "competencia": "2026-11", "regime": "SIMPLES"}
    resposta = logado.post("/api/carteira", json=corpo)
    assert resposta.status_code == 201 and resposta.json()["nome_no_mes"] == "ALFA LTDA"
    assert logado.post("/api/carteira", json=corpo).status_code == 409
    assert db.scalar(select(func.count()).select_from(Carteira)) == 1  # sessão segue utilizável
    assert logado.post("/api/carteira", json={**corpo, "empresa_id": 999}).status_code == 422
    assert logado.delete(f"/api/carteira/{resposta.json()['id']}").status_code == 204
    assert logado.delete(f"/api/carteira/{resposta.json()['id']}").status_code == 404
    assert [(e["entidade"], e["acao"]) for e in eventos] == [("carteira", "criado"), ("carteira", "excluido")]


def test_carteira_nao_retira_empresa_com_lancamento_no_mes(logado, db, cenario):
    corpo = {"empresa_id": cenario["empresa"], "competencia": "2026-11", "regime": "SIMPLES"}
    linha = logado.post("/api/carteira", json=corpo).json()["id"]
    assert logado.post("/api/atividades", json={"empresa_id": cenario["empresa"], "competencia": "2026-11",
                                                "tipo_obrigacao_id": cenario["dms"]}).status_code == 201
    resposta = logado.delete(f"/api/carteira/{linha}")
    assert resposta.status_code == 409
    assert "lançamentos" in resposta.json()["detail"]
    assert db.scalar(select(func.count()).select_from(Carteira)) == 1


def test_nao_cria_lancamento_de_empresa_fora_do_mes(logado, db, cenario):
    corpo = {"empresa_id": cenario["empresa"], "competencia": "2026-11", "tipo_obrigacao_id": cenario["dms"]}
    resposta = logado.post("/api/atividades", json=corpo)  # outra pessoa retirou a empresa do mês
    assert resposta.status_code == 409
    assert "não está neste mês" in resposta.json()["detail"]
    assert db.scalar(select(func.count()).select_from(Atividade)) == 0
