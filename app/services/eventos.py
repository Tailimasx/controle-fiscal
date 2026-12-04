"""Avisos em tempo real: guarda uma fila por conexão aberta (o endpoint SSE vem na Task 8)."""
import asyncio
from datetime import datetime, timezone


class Broadcaster:
    def __init__(self) -> None:
        # fila -> loop do asyncio que a criou (para entregar de forma segura a partir de threads)
        self._filas: dict[asyncio.Queue, asyncio.AbstractEventLoop] = {}

    def conectar(self) -> asyncio.Queue:
        """Registra uma conexão nova. Deve ser chamado de dentro do loop do asyncio."""
        fila: asyncio.Queue = asyncio.Queue()
        self._filas[fila] = asyncio.get_running_loop()
        return fila

    def desconectar(self, fila: asyncio.Queue) -> None:
        self._filas.pop(fila, None)

    def publicar(self, evento: dict) -> None:
        """Entrega o evento a todas as conexões. As rotas síncronas rodam em threads fora do loop;
        `asyncio.Queue` não é thread-safe, por isso a entrega passa por `call_soon_threadsafe`."""
        for fila, loop in list(self._filas.items()):
            try:
                loop.call_soon_threadsafe(fila.put_nowait, evento)
            except RuntimeError:  # loop já encerrado: a conexão morreu
                self._filas.pop(fila, None)


broadcaster = Broadcaster()


def montar_evento(entidade: str, id: int, acao: str, version: int | None, por: str,
                  competencia: str | None = None) -> dict:
    return {"entidade": entidade, "id": id, "acao": acao, "version": version, "por": por,
            "em": datetime.now(timezone.utc).isoformat(), "competencia": competencia}
