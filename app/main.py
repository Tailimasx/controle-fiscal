"""Ponto de entrada da aplicação FastAPI."""
from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from app.config import RAIZ, settings
from app.db import get_db
from app.routers import atividades, auth, competencias, empresas, exportacao, paginas, tipos

app = FastAPI(title="Controle Fiscal Compartilhado")
# Sessão em cookie assinado (12 h). https_only=False: o sistema roda em rede local, sem HTTPS.
app.add_middleware(SessionMiddleware, secret_key=settings.secret_key, https_only=False, max_age=12 * 60 * 60)
for modulo in (auth, empresas, tipos, atividades, competencias, exportacao, paginas):
    app.include_router(modulo.router)
app.mount("/static", StaticFiles(directory=RAIZ / "app" / "static"), name="static")


@app.get("/saude")
def saude(db: Session = Depends(get_db)):
    """Confere se a aplicação está no ar e se o banco responde."""
    try:
        db.execute(text("SELECT 1"))
    except Exception as erro:
        return JSONResponse(status_code=503, content={"status": "erro", "banco": str(erro)})
    return {"status": "ok", "banco": "ok"}
