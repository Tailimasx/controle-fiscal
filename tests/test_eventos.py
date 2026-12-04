"""Tempo real: broadcaster, fluxo SSE e aviso "em uso" (presença por célula)."""
import asyncio
import json
import threading

import pytest

from app.auth import hash_senha
from app.db import get_db
from app.models import Usuario
from app.routers import eventos as rotas_eventos
from app.services import eventos as servico_eventos
from app.services.eventos import Broadcaster, broadcaster
from app.services.presenca import Celula, Presencas

ABA = "aba-teste-1"
CELULA = Celula("2026-11", 1, 2)


# ---------- broadcaster ----------

def test_broadcaster_entrega_a_todas_as_conexoes():
    async def cenario():
        b = Broadcaster()
        filas = [b.conectar() for _ in range(3)]
        b.publicar({"id": 7})
        await asyncio.sleep(0)  # a entrega é agendada no loop
        return [f.get_nowait() for f in filas]

    assert asyncio.run(cenario()) == [{"id": 7}] * 3


def test_publicar_de_outra_thread():
    async def cenario():
        b = Broadcaster()
        fila = b.conectar()
        thread = threading.Thread(target=b.publicar, args=({"id": 1},))  # como numa rota síncrona
        thread.start()
        thread.join()
        return await asyncio.wait_for(fila.get(), timeout=2)

    assert asyncio.run(cenario()) == {"id": 1}


def test_fila_cheia_descarta_a_conexao():
    async def cenario():
        b = Broadcaster()
        lenta, normal = b.conectar(), b.conectar()
        for i in range(servico_eventos.TAMANHO_FILA):
            lenta.put_nowait({"id": i})  # cliente que parou de ler
        b.publicar({"id": "novo"})
        await asyncio.sleep(0)
        return b.conectada(lenta), b.conectada(normal), normal.get_nowait()

    assert asyncio.run(cenario()) == (False, True, {"id": "novo"})


# ---------- fluxo SSE ----------

def test_fluxo_envia_eventos_ping_e_termina(monkeypatch):
    monkeypatch.setattr(rotas_eventos, "INTERVALO_PING_S", 0.01)

    async def cenario():
        fila = broadcaster.conectar()
        texto = rotas_eventos.fluxo(fila)
        partes = [await anext(texto)]
        broadcaster.publicar({"entidade": "atividade", "id": 5, "por": "Ana"})
        partes.append(await anext(texto))
        partes.append(await anext(texto))  # nada na fila: ping
        broadcaster.publicar(None)  # aviso de encerramento
        with pytest.raises(StopAsyncIteration):
            await anext(texto)
        return partes, broadcaster.conectada(fila)

    partes, conectada = asyncio.run(cenario())
    assert partes[0] == "retry: 3000\n\n"
    cabecalho, dados = partes[1].strip().split("\n")
    assert cabecalho == "event: mudanca"
    assert json.loads(dados.removeprefix("data: ")) == {"entidade": "atividade", "id": 5, "por": "Ana"}
    assert partes[2] == "event: ping\ndata: {}\n\n"
    assert not conectada


def test_eventos_exige_login(client):
    resposta = client.get("/api/eventos")
    assert resposta.status_code == 401


def test_eventos_abre_fluxo_com_cabecalhos(client, db, monkeypatch):
    db.add(Usuario(nome="Ana", login="ana", senha_hash=hash_senha("segredo")))
    db.commit()
    assert client.post("/api/login", json={"login": "ana", "senha": "segredo"}).status_code == 200
    monkeypatch.setattr(broadcaster, "encerrando", True)  # o fluxo termina logo após o "retry"
    resposta = client.get("/api/eventos")
    assert resposta.status_code == 200
    assert resposta.headers["content-type"].startswith("text/event-stream")
    assert resposta.headers["cache-control"] == "no-cache"
    assert resposta.headers["x-accel-buffering"] == "no"
    assert resposta.text == "retry: 3000\n\n"
    assert not broadcaster._filas  # a conexão saiu do broadcaster


def test_eventos_devolve_a_conexao_do_banco_antes_do_fluxo(client, db, monkeypatch):
    """O fluxo fica aberto por horas: não pode prender uma conexão do pool do banco."""
    db.add(Usuario(nome="Ana", login="ana", senha_hash=hash_senha("segredo")))
    db.commit()
    assert client.post("/api/login", json={"login": "ana", "senha": "segredo"}).status_code == 200
    sessao_aberta = []

    def get_db_observado():
        sessao_aberta.append(True)
        yield db
        sessao_aberta.append(False)

    async def fluxo_observado(fila):
        broadcaster.desconectar(fila)
        yield f"sessao_aberta={sessao_aberta[-1]}"

    client.app.dependency_overrides[get_db] = get_db_observado
    monkeypatch.setattr(rotas_eventos, "fluxo", fluxo_observado)
    assert client.get("/api/eventos").text == "sessao_aberta=False"


# ---------- presença ----------

class Relogio:
    def __init__(self):
        self.agora = 1000.0

    def __call__(self):
        return self.agora


@pytest.fixture
def publicados(monkeypatch):
    eventos = []
    monkeypatch.setattr(broadcaster, "publicar", lambda e: eventos.append(e))
    return eventos


def _resumo(eventos):
    return [(e["acao"], e["usuario"]["nome"], e["empresa_id"], e["tipo_id"]) for e in eventos]


def test_presenca_entrar_renovar_e_sair(publicados):
    p = Presencas()
    p.entrar(ABA, 2, "Fiscal 2", CELULA)
    p.entrar(ABA, 2, "Fiscal 2", CELULA)  # renovação: sem evento novo
    assert p.listar("2026-11") == [{"usuario": {"id": 2, "nome": "Fiscal 2"}, "empresa_id": 1, "tipo_id": 2}]
    assert p.listar("2026-10") == []
    p.sair(ABA, 2)
    assert p.listar("2026-11") == []
    assert _resumo(publicados) == [("entrou", "Fiscal 2", 1, 2), ("saiu", "Fiscal 2", 1, 2)]
    assert publicados[0]["entidade"] == "presenca" and publicados[0]["competencia"] == "2026-11"


def test_presenca_duas_abas_da_mesma_pessoa_contam_uma_vez(publicados):
    p = Presencas()
    p.entrar("aba-um-aaaa", 2, "Fiscal 2", CELULA)
    p.entrar("aba-dois-bb", 2, "Fiscal 2", CELULA)
    assert len(p.listar("2026-11")) == 1
    p.sair("aba-um-aaaa", 2)  # a outra aba continua na célula
    assert len(p.listar("2026-11")) == 1
    p.sair("aba-dois-bb", 2)
    assert _resumo(publicados) == [("entrou", "Fiscal 2", 1, 2), ("saiu", "Fiscal 2", 1, 2)]


def test_presenca_trocar_de_celula(publicados):
    p = Presencas()
    p.entrar(ABA, 2, "Fiscal 2", CELULA)
    p.entrar(ABA, 2, "Fiscal 2", Celula("2026-11", 1, 3))
    assert _resumo(publicados) == [("entrou", "Fiscal 2", 1, 2), ("saiu", "Fiscal 2", 1, 2),
                                   ("entrou", "Fiscal 2", 1, 3)]


def test_presenca_expira_sem_renovacao(publicados):
    relogio = Relogio()
    p = Presencas(relogio)
    p.entrar(ABA, 2, "Fiscal 2", CELULA)
    relogio.agora += 59
    assert len(p.listar("2026-11")) == 1
    relogio.agora += 2  # passou de 60 s desde a última renovação
    p.limpar_expiradas()
    assert p.listar("2026-11") == []
    assert _resumo(publicados) == [("entrou", "Fiscal 2", 1, 2), ("saiu", "Fiscal 2", 1, 2)]


def test_presenca_so_a_propria_pessoa_tira_a_aba(publicados):
    p = Presencas()
    p.entrar(ABA, 2, "Fiscal 2", CELULA)
    p.sair(ABA, 3)
    assert len(p.listar("2026-11")) == 1


def test_presenca_pela_api(client, db, monkeypatch, publicados):
    monkeypatch.setattr(rotas_eventos, "presencas", Presencas())
    db.add(Usuario(nome="Fiscal 2", login="fiscal2", senha_hash=hash_senha("segredo")))
    db.commit()
    assert client.get("/api/presenca", params={"competencia": "2026-11"}).status_code == 401
    assert client.post("/api/login", json={"login": "fiscal2", "senha": "segredo"}).status_code == 200
    corpo = {"aba_id": ABA, "competencia": "2026-11", "empresa_id": 1, "tipo_id": 2}
    assert client.post("/api/presenca", json=corpo).status_code == 204
    assert client.post("/api/presenca", json={**corpo, "aba_id": "x"}).status_code == 422
    lista = client.get("/api/presenca", params={"competencia": "2026-11"}).json()
    assert [(i["usuario"]["nome"], i["empresa_id"], i["tipo_id"]) for i in lista] == [("Fiscal 2", 1, 2)]
    assert client.post(f"/api/presenca/{ABA}/sair").status_code == 204  # como o navigator.sendBeacon
    assert client.get("/api/presenca", params={"competencia": "2026-11"}).json() == []
    assert client.post("/api/presenca", json=corpo).status_code == 204
    assert client.delete(f"/api/presenca/{ABA}").status_code == 204
    assert [e["acao"] for e in publicados] == ["entrou", "saiu", "entrou", "saiu"]
