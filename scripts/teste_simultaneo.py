"""Teste de acesso simultâneo: 4 usuários gravando ao mesmo tempo pela API de um servidor no ar.

Uso: python -m scripts.teste_simultaneo [--url http://127.0.0.1:8000] [--rodadas 10] [--senha ...]

Cria uma empresa e lançamentos próprios na competência 2099-01 (que não existe na operação), dispara as
gravações juntas (barreira de threads), confere o que ficou gravado e apaga tudo no final.
Sai com código 1 se houver sobrescrita silenciosa, resposta inesperada ou evento perdido.
"""
import argparse
import json
import sys
import threading
import time
from collections import Counter

import httpx

from app.config import settings

COMPETENCIA = "2099-01"
EMPRESA = "ZZ TESTE SIMULTANEO"
USUARIOS = [f"fiscal{n}" for n in range(1, 5)]


def entrar(url: str, login: str, senha: str) -> httpx.Client:
    cliente = httpx.Client(base_url=url, timeout=30)
    cliente.post("/api/login", json={"login": login, "senha": senha}).raise_for_status()
    return cliente


class Ouvinte(threading.Thread):
    """Uma conexão SSE (como uma tela aberta): guarda os eventos de lançamento alterado."""

    def __init__(self, cliente: httpx.Client):
        super().__init__(daemon=True)
        self.cliente = cliente
        self.pronto = threading.Event()
        self.eventos: list[int] = []  # id do lançamento, um por aviso recebido

    def run(self) -> None:
        try:
            with self.cliente.stream("GET", "/api/eventos", timeout=httpx.Timeout(30, read=40)) as resposta:
                resposta.raise_for_status()
                for linha in resposta.iter_lines():
                    self.pronto.set()  # a primeira linha ("retry") confirma a conexão
                    if not linha.startswith("data:"):
                        continue
                    evento = json.loads(linha[5:])
                    if evento.get("entidade") == "atividade" and evento.get("acao") == "alterado":
                        self.eventos.append(evento["id"])
        except Exception as erro:  # no fim o cliente é fechado com o fluxo aberto
            if not self.pronto.is_set():
                print(f"Falha ao abrir o tempo real: {erro}")


def disparar(pedidos: list) -> list[httpx.Response]:
    """Executa as funções ao mesmo tempo (uma thread por usuário, largada na barreira)."""
    barreira = threading.Barrier(len(pedidos))
    respostas: list = [None] * len(pedidos)

    def correr(i: int) -> None:
        barreira.wait(timeout=30)
        respostas[i] = pedidos[i]()

    threads = [threading.Thread(target=correr, args=(i,)) for i in range(len(pedidos))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if any(r is None for r in respostas):
        raise RuntimeError("Um dos pedidos não teve resposta.")
    return respostas


def ler(cliente: httpx.Client, id_: int) -> dict:
    resposta = cliente.get(f"/api/atividades/{id_}")
    resposta.raise_for_status()
    return resposta.json()


def editar(cliente: httpx.Client, registro: dict, campo: str, valor):
    """Pedido de edição de um campo a partir do registro como a tela o carregou."""
    corpo = {"version": registro["version"], "alteracoes": {campo: {"de": registro[campo], "para": valor}}}
    return lambda: cliente.put(f"/api/atividades/{registro['id']}", json=corpo)


class Placar:
    def __init__(self) -> None:
        self.conflitos = self.sobrescritas = 0
        self.por_registro: Counter = Counter()  # gravações aceitas em cada lançamento (= avisos esperados)
        self.erros: list[str] = []

    def conferir(self, leitor: httpx.Client, envios: list[tuple[int, str, object]],
                 respostas: list[httpx.Response]) -> None:
        """envios[i] = (id, campo, valor) do pedido que gerou respostas[i]. Todo valor aceito (200)
        tem de estar gravado quando o registro é relido."""
        for (id_, campo, valor), resposta in zip(envios, respostas):
            if resposta.status_code == 409:
                self.conflitos += 1
            elif resposta.status_code == 200:
                self.por_registro[id_] += 1
                gravado = ler(leitor, id_)[campo]
                if str(gravado) != str(valor):
                    self.sobrescritas += 1
                    self.erros.append(f"lançamento {id_}, {campo}: aceito {valor!r}, gravado {gravado!r}")
            else:
                self.erros.append(f"resposta inesperada {resposta.status_code}: {resposta.text[:200]}")


def rodada(n: int, clientes: list[httpx.Client], criar, placar: Placar) -> None:
    leitor = clientes[0]

    # 1) cada um no seu registro: as quatro gravações entram
    registros = [criar() for _ in clientes]
    envios = [(r["id"], "observacao", f"rodada {n} usuario {i}") for i, r in enumerate(registros)]
    respostas = disparar([editar(c, r, "observacao", e[2]) for c, r, e in zip(clientes, registros, envios)])
    placar.conferir(leitor, envios, respostas)
    if [r.status_code for r in respostas] != [200] * 4:
        placar.erros.append(f"rodada {n}: registros diferentes deveriam gravar os 4")

    # 2) mesmo registro, campos diferentes: o sistema junta as quatro
    registro = criar()
    campos = [("observacao", f"rodada {n}"), ("valor", f"{n}.50"), ("data_conclusao", "2099-01-15"),
              ("situacao", "CONCLUIDO")]
    respostas = disparar([editar(c, registro, campo, valor) for c, (campo, valor) in zip(clientes, campos)])
    placar.conferir(leitor, [(registro["id"], campo, valor) for campo, valor in campos], respostas)
    if [r.status_code for r in respostas] != [200] * 4:
        placar.erros.append(f"rodada {n}: campos diferentes deveriam ser juntados")

    # 3) mesmo registro, mesmo campo: um grava, os outros três recebem o aviso de conflito
    registro = criar()
    valores = [f"disputa {n} usuario {i}" for i in range(4)]
    respostas = disparar([editar(c, registro, "observacao", v) for c, v in zip(clientes, valores)])
    placar.conferir(leitor, [(registro["id"], "observacao", v) for v in valores], respostas)
    codigos = sorted(r.status_code for r in respostas)
    if codigos != [200, 409, 409, 409]:
        placar.erros.append(f"rodada {n}: mesmo campo deveria dar 1 gravação e 3 conflitos, veio {codigos}")


def limpar(cliente: httpx.Client) -> None:
    """Apaga o que o teste criou (também sobras de uma execução interrompida)."""
    while True:
        itens = cliente.get("/api/atividades", params={"competencia": COMPETENCIA, "por_pagina": 500}).json()["itens"]
        itens = [a for a in itens if a["empresa_nome"] == EMPRESA]
        if not itens:
            break
        for a in itens:
            cliente.delete(f"/api/atividades/{a['id']}", params={"version": a["version"]}).raise_for_status()
    empresas = [e for e in cliente.get("/api/empresas", params={"q": EMPRESA}).json() if e["razao_social"] == EMPRESA]
    for empresa in empresas:
        matriz = cliente.get("/api/matriz", params={"competencia": COMPETENCIA, "regime": "SIMPLES"}).json()
        for linha in matriz["linhas"]:
            if linha["empresa"]["id"] == empresa["id"]:
                cliente.delete(f"/api/carteira/{linha['carteira_id']}").raise_for_status()
        cliente.delete(f"/api/empresas/{empresa['id']}", params={"version": empresa["version"]}).raise_for_status()


def main() -> int:
    argumentos = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    argumentos.add_argument("--url", default="http://127.0.0.1:8000")
    argumentos.add_argument("--rodadas", type=int, default=10)
    argumentos.add_argument("--senha", default=settings.senha_demo)
    opcoes = argumentos.parse_args()

    clientes = [entrar(opcoes.url, login, opcoes.senha) for login in USUARIOS]
    telas = [entrar(opcoes.url, login, opcoes.senha) for login in USUARIOS]
    admin = clientes[0]
    ouvintes = [Ouvinte(c) for c in telas]
    placar = Placar()
    limpar(admin)
    try:
        for ouvinte in ouvintes:
            ouvinte.start()
        if not all(o.pronto.wait(timeout=30) for o in ouvintes):
            print("Não foi possível abrir as 4 conexões de tempo real.")
            return 1

        empresa = admin.post("/api/empresas", json={"razao_social": EMPRESA, "regime_atual": "SIMPLES"})
        empresa.raise_for_status()
        empresa_id = empresa.json()["id"]
        admin.post("/api/carteira", json={"empresa_id": empresa_id, "competencia": COMPETENCIA,
                                          "regime": "SIMPLES"}).raise_for_status()
        tipo_id = next(t["id"] for t in admin.get("/api/tipos").json() if t["regime"] == "SIMPLES")

        def criar() -> dict:
            resposta = admin.post("/api/atividades", json={"empresa_id": empresa_id, "competencia": COMPETENCIA,
                                                           "tipo_obrigacao_id": tipo_id})
            resposta.raise_for_status()
            return resposta.json()

        inicio = time.monotonic()
        for n in range(1, opcoes.rodadas + 1):
            rodada(n, clientes, criar, placar)
        duracao = time.monotonic() - inicio

        def recebidos_por(ouvinte: Ouvinte) -> int:
            return (Counter(ouvinte.eventos) & placar.por_registro).total()

        gravadas = placar.por_registro.total()
        mescladas = gravadas - len(placar.por_registro)  # gravações juntadas num registro já alterado
        limite = time.monotonic() + 15
        while time.monotonic() < limite and any(recebidos_por(o) < gravadas for o in ouvintes):
            time.sleep(0.2)
        total = gravadas * len(ouvintes)
        recebidos = sum(recebidos_por(o) for o in ouvintes)
    finally:
        limpar(admin)
        for cliente in telas + clientes:
            cliente.close()

    print(f"Servidor: {opcoes.url}")
    print(f"Usuários simultâneos: {len(USUARIOS)} | rodadas: {opcoes.rodadas} | tempo: {duracao:.1f} s")
    print(f"gravadas: {gravadas}")
    print(f"mescladas com a gravação de outra pessoa: {mescladas}")
    print(f"conflitos avisados (nada gravado): {placar.conflitos}")
    print(f"sobrescritas silenciosas: {placar.sobrescritas}")
    print(f"eventos em tempo real: {recebidos}/{total}")
    for erro in placar.erros:
        print(f"ERRO: {erro}")
    aprovado = not placar.erros and placar.sobrescritas == 0 and recebidos == total
    print("RESULTADO:", "APROVADO" if aprovado else "REPROVADO")
    return 0 if aprovado else 1


if __name__ == "__main__":
    sys.exit(main())
