"""Ponto de entrada da aplicação FastAPI."""
import asyncio
import logging
import signal
import threading
from contextlib import asynccontextmanager, suppress

from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from app.config import RAIZ, settings
from app.db import get_db
from app.routers import (atividades, auth, competencias, empresas, eventos, exportacao, importacao, paginas,
                         tipos)
from app.services.eventos import broadcaster
from app.services.presenca import presencas

LIMPEZA_PRESENCA_S = 15


def _encerrar_fluxos_ao_parar() -> None:
    """O uvicorn só termina de parar (inclusive ao recarregar com --reload) depois que todas as conexões
    fecham, e um fluxo SSE nunca fecha sozinho. Por isso, ao receber o sinal de parada, avisamos os fluxos
    para terminarem e repassamos o sinal ao tratador que o uvicorn instalou."""
    if threading.current_thread() is not threading.main_thread():
        return  # sinais só podem ser tratados na thread principal (ex.: TestClient roda em outra)
    sinais = [signal.SIGINT, signal.SIGTERM] + ([signal.SIGBREAK] if hasattr(signal, "SIGBREAK") else [])
    for sinal in sinais:
        anterior = signal.getsignal(sinal)
        if callable(anterior):
            def tratador(numero, quadro, anterior=anterior):
                broadcaster.encerrar()
                anterior(numero, quadro)
            signal.signal(sinal, tratador)


async def _limpar_presencas() -> None:
    """Quem fechou a aba sem avisar (queda de rede) sai após 60 s, mesmo sem ninguém consultar."""
    while True:
        await asyncio.sleep(LIMPEZA_PRESENCA_S)
        presencas.limpar_expiradas()


@asynccontextmanager
async def ciclo_de_vida(_app: FastAPI):
    _encerrar_fluxos_ao_parar()
    limpeza = asyncio.create_task(_limpar_presencas())
    yield
    limpeza.cancel()
    with suppress(asyncio.CancelledError):
        await limpeza


# Sem /docs e /openapi.json: num endereço público eles só descrevem a API para estranhos.
app = FastAPI(title="Controle Fiscal Compartilhado", lifespan=ciclo_de_vida,
              docs_url=None, redoc_url=None, openapi_url=None)
# Sessão em cookie assinado (12 h). https_only=False: o sistema roda em rede local, sem HTTPS.
app.add_middleware(SessionMiddleware, secret_key=settings.secret_key, https_only=False, max_age=12 * 60 * 60)
for modulo in (auth, empresas, tipos, atividades, competencias, eventos, exportacao, importacao, paginas):
    app.include_router(modulo.router)
app.mount("/static", StaticFiles(directory=RAIZ / "app" / "static"), name="static")


@app.get("/saude")
def saude(db: Session = Depends(get_db)):
    """Confere se a aplicação está no ar e se o banco responde."""
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        logging.getLogger("uvicorn.error").exception("Banco indisponível")  # o detalhe fica só no log
        return JSONResponse(status_code=503, content={"status": "erro", "banco": "indisponível"})
    return {"status": "ok", "banco": "ok"}
