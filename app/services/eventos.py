"""Avisos em tempo real: uma fila por conexão SSE aberta (`GET /api/eventos`)."""
import asyncio
from datetime import datetime, timezone

TAMANHO_FILA = 100  # eventos pendentes por conexão; acima disso a conexão é descartada (o navegador reconecta e recarrega)


class Broadcaster:
    def __init__(self) -> None:
        # fila -> loop do asyncio que a criou (para entregar de forma segura a partir de threads)
        self._filas: dict[asyncio.Queue, asyncio.AbstractEventLoop] = {}
        self.encerrando = False  # o servidor vai parar: os fluxos SSE terminam (ver app.main)

    def conectar(self) -> asyncio.Queue:
        """Registra uma conexão nova. Deve ser chamado de dentro do loop do asyncio."""
        fila: asyncio.Queue = asyncio.Queue(maxsize=TAMANHO_FILA)
        self._filas[fila] = asyncio.get_running_loop()
        return fila

    def desconectar(self, fila: asyncio.Queue) -> None:
        self._filas.pop(fila, None)

    def conectada(self, fila: asyncio.Queue) -> bool:
        return fila in self._filas

    def publicar(self, evento: dict | None) -> None:
        """Entrega o evento a todas as conexões (None = aviso de encerramento). As rotas síncronas rodam em
        threads fora do loop e `asyncio.Queue` não é thread-safe, por isso a entrega é agendada no loop da
        conexão com `call_soon_threadsafe` (que também pode ser chamado de dentro do próprio loop)."""
        for fila, loop in list(self._filas.items()):
            try:
                loop.call_soon_threadsafe(self._entregar, fila, evento)
            except RuntimeError:  # loop já encerrado: a conexão morreu
                self._filas.pop(fila, None)

    def _entregar(self, fila: asyncio.Queue, evento: dict | None) -> None:
        """Roda no loop. Fila cheia = cliente que não está lendo: sai da lista e o fluxo dele termina."""
        if not self.conectada(fila):
            return
        try:
            fila.put_nowait(evento)
        except asyncio.QueueFull:
            self.desconectar(fila)

    def encerrar(self) -> None:
        """Avisa todos os fluxos para terminarem. Pode ser chamado de um tratador de sinal."""
        self.encerrando = True
        self.publicar(None)


broadcaster = Broadcaster()


def montar_evento(entidade: str, id: int, acao: str, version: int | None, por: str,
                  competencia: str | None = None, por_id: int | None = None) -> dict:
    return {"entidade": entidade, "id": id, "acao": acao, "version": version, "por": por, "por_id": por_id,
            "em": datetime.now(timezone.utc).isoformat(), "competencia": competencia}
