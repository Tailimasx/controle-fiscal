"""Ponto de entrada da aplicação FastAPI."""
from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import get_db

app = FastAPI(title="Controle Fiscal Compartilhado")


@app.get("/saude")
def saude(db: Session = Depends(get_db)):
    """Confere se a aplicação está no ar e se o banco responde."""
    try:
        db.execute(text("SELECT 1"))
    except Exception as erro:
        return JSONResponse(status_code=503, content={"status": "erro", "banco": str(erro)})
    return {"status": "ok", "banco": "ok"}
