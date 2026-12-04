"""Aviso "em uso": quem está com o painel de cada célula aberto (em memória; reiniciar o servidor zera).

Cada aba do navegador tem um identificador próprio. A aba renova a presença a cada 20 s; sem renovação
por 60 s, ela é dada como saída (aba fechada, queda de rede). Os eventos "entrou"/"saiu" são por pessoa e
célula: duas abas da mesma pessoa na mesma célula geram um "entrou" só, e "saiu" só quando a última sai.
"""
import threading
import time
from dataclasses import dataclass

from app.services.eventos import broadcaster

VALIDADE_S = 60


@dataclass(frozen=True)
class Celula:
    competencia: str  # "AAAA-MM"
    empresa_id: int
    tipo_id: int


@dataclass
class _Aba:
    usuario_id: int
    nome: str
    celula: Celula
    expira: float


class Presencas:
    def __init__(self, relogio=time.monotonic) -> None:
        self._abas: dict[str, _Aba] = {}
        # as rotas síncronas rodam em várias threads ao mesmo tempo, e a limpeza periódica no loop
        self._trava = threading.Lock()
        self._relogio = relogio

    def entrar(self, aba_id: str, usuario_id: int, nome: str, celula: Celula) -> None:
        """Entra numa célula ou renova a presença (trocar de célula = sair da anterior)."""
        with self._trava:
            eventos = self._remover_expiradas()
            anterior = self._abas.get(aba_id)
            nova = anterior is None or anterior.celula != celula or anterior.usuario_id != usuario_id
            if anterior is not None and nova:
                eventos += self._sair(aba_id)
            if nova and not self._pessoa_na_celula(usuario_id, celula):
                eventos.append(_evento("entrou", usuario_id, nome, celula))
            self._abas[aba_id] = _Aba(usuario_id, nome, celula, self._relogio() + VALIDADE_S)
        _publicar(eventos)

    def sair(self, aba_id: str, usuario_id: int) -> None:
        """A aba fechou o painel. Só a própria pessoa tira a presença da aba dela."""
        with self._trava:
            eventos = self._remover_expiradas()
            aba = self._abas.get(aba_id)
            if aba is not None and aba.usuario_id == usuario_id:
                eventos += self._sair(aba_id)
        _publicar(eventos)

    def listar(self, competencia: str) -> list[dict]:
        """Quem está em cada célula da competência (uma vez por pessoa e célula)."""
        with self._trava:
            eventos = self._remover_expiradas()
            vistos = {(a.usuario_id, a.nome, a.celula) for a in self._abas.values()
                      if a.celula.competencia == competencia}
        _publicar(eventos)
        return [{"usuario": {"id": uid, "nome": nome}, "empresa_id": c.empresa_id, "tipo_id": c.tipo_id}
                for uid, nome, c in sorted(vistos, key=lambda v: (v[2].empresa_id, v[2].tipo_id, v[1]))]

    def limpar_expiradas(self) -> None:
        with self._trava:
            eventos = self._remover_expiradas()
        _publicar(eventos)

    # --- internos: chamados com a trava; devolvem os eventos, publicados fora dela ---

    def _pessoa_na_celula(self, usuario_id: int, celula: Celula) -> bool:
        return any(a.usuario_id == usuario_id and a.celula == celula for a in self._abas.values())

    def _sair(self, aba_id: str) -> list[dict]:
        aba = self._abas.pop(aba_id)
        if self._pessoa_na_celula(aba.usuario_id, aba.celula):
            return []  # outra aba da mesma pessoa continua na célula
        return [_evento("saiu", aba.usuario_id, aba.nome, aba.celula)]

    def _remover_expiradas(self) -> list[dict]:
        agora = self._relogio()
        eventos: list[dict] = []
        for aba_id in [i for i, a in self._abas.items() if a.expira <= agora]:
            eventos += self._sair(aba_id)
        return eventos


def _evento(acao: str, usuario_id: int, nome: str, celula: Celula) -> dict:
    return {"entidade": "presenca", "acao": acao, "usuario": {"id": usuario_id, "nome": nome},
            "competencia": celula.competencia, "empresa_id": celula.empresa_id, "tipo_id": celula.tipo_id}


def _publicar(eventos: list[dict]) -> None:
    for evento in eventos:
        broadcaster.publicar(evento)


presencas = Presencas()
