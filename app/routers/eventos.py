"""Tempo real: fluxo SSE (`GET /api/eventos`) e aviso "em uso" por célula (`/api/presenca`)."""
import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import usuario_atual
from app.models import Usuario
from app.schemas import Competencia, competencia_texto
from app.services.eventos import broadcaster
from app.services.presenca import Celula, presencas

router = APIRouter(prefix="/api", tags=["tempo real"])

INTERVALO_PING_S = 15
PADRAO_ABA = r"^[A-Za-z0-9_-]{8,64}$"  # identificador aleatório que cada aba gera ao abrir a página


def _usuario_do_fluxo(request: Request, db: Session = Depends(get_db, scope="function")) -> Usuario:
    """Como `usuario_atual`, mas devolve a conexão do banco assim que a rota responde: senão cada
    navegador conectado prenderia uma conexão do pool enquanto o fluxo estivesse aberto."""
    return usuario_atual(request, db)


async def fluxo(fila: asyncio.Queue) -> AsyncIterator[str]:
    """Texto do fluxo SSE de uma conexão. Termina quando o servidor vai parar ou quando a conexão é
    descartada (fila cheia); se o navegador desconectar, o Starlette cancela o fluxo. Em todos os casos
    a fila sai do broadcaster."""
    try:
        yield "retry: 3000\n\n"
        while not broadcaster.encerrando and broadcaster.conectada(fila):
            try:
                evento = await asyncio.wait_for(fila.get(), timeout=INTERVALO_PING_S)
            except TimeoutError:
                yield "event: ping\ndata: {}\n\n"  # nomeado: o JS recebe (comentário não chega) e atualiza o "Atualizado às"
                continue
            if evento is None:  # aviso de encerramento
                break
            yield f"event: mudanca\ndata: {json.dumps(evento, ensure_ascii=False)}\n\n"
    finally:
        broadcaster.desconectar(fila)


@router.get("/eventos")
async def eventos(_: Usuario = Depends(_usuario_do_fluxo)):
    return StreamingResponse(fluxo(broadcaster.conectar()), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class PresencaEntrada(BaseModel):
    aba_id: Annotated[str, Field(pattern=PADRAO_ABA)]
    competencia: Competencia
    empresa_id: int
    tipo_id: int


@router.post("/presenca", status_code=204)
def entrar(corpo: PresencaEntrada, usuario: Usuario = Depends(usuario_atual)):
    """Abriu (ou continua com) o painel de uma célula. O navegador repete a cada 20 s."""
    celula = Celula(competencia_texto(corpo.competencia), corpo.empresa_id, corpo.tipo_id)
    presencas.entrar(corpo.aba_id, usuario.id, usuario.nome, celula)
    return Response(status_code=204)


@router.delete("/presenca/{aba_id}", status_code=204)
@router.post("/presenca/{aba_id}/sair", status_code=204)  # navigator.sendBeacon só faz POST
def sair(aba_id: Annotated[str, Path(pattern=PADRAO_ABA)], usuario: Usuario = Depends(usuario_atual)):
    presencas.sair(aba_id, usuario.id)
    return Response(status_code=204)


@router.get("/presenca", dependencies=[Depends(usuario_atual)])
def listar(competencia: Annotated[Competencia, Query()]):
    return presencas.listar(competencia_texto(competencia))
