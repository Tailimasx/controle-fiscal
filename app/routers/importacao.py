"""Importação da planilha de referência pela tela (só o administrador) e consulta do último resumo."""
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import administrador, usuario_atual
from app.models import Usuario
from app.services.eventos import broadcaster, montar_evento
from app.services.importador import (JaImportadoError, PlanilhaForaDoModeloError, gravar_resumo, importar,
                                     ja_importado, ler_resumo)

router = APIRouter(prefix="/api", tags=["importacao"])

LIMITE_BYTES = 20 * 1024 * 1024


@router.get("/importacao", dependencies=[Depends(usuario_atual)])
def situacao(db: Session = Depends(get_db)):
    return {"ja_importada": ja_importado(db), "resumo_markdown": ler_resumo()}


@router.post("/importar")
def importar_planilha(arquivo: UploadFile, db: Session = Depends(get_db), usuario: Usuario = Depends(administrador)):
    """Carga inicial: recebe o .xlsx, importa tudo numa transação e avisa os outros navegadores.
    Rota síncrona (roda em thread); pode levar cerca de 1 minuto."""
    if not (arquivo.filename or "").lower().endswith(".xlsx"):
        raise HTTPException(422, "Envie um arquivo no formato .xlsx.")
    if ja_importado(db):
        raise HTTPException(409, "A planilha de referência já foi importada.")
    conteudo = arquivo.file.read(LIMITE_BYTES + 1)
    if len(conteudo) > LIMITE_BYTES:
        raise HTTPException(422, "O arquivo é grande demais (limite de 20 MB).")

    # O openpyxl lê de um caminho; o arquivo temporário é apagado em qualquer resultado.
    with tempfile.TemporaryDirectory() as pasta:
        caminho = Path(pasta) / "planilha.xlsx"
        caminho.write_bytes(conteudo)
        try:
            resumo = importar(db, caminho)
        except JaImportadoError:
            raise HTTPException(409, "A planilha de referência já foi importada.")
        except PlanilhaForaDoModeloError as erro:
            raise HTTPException(422, str(erro))

    texto = gravar_resumo(resumo)
    broadcaster.publicar(montar_evento("importacao", 0, "criado", None, usuario.nome, None, usuario.id))
    return {"resumo_markdown": texto, "empresas": resumo.empresas, "carteira": resumo.carteira,
            "atividades": resumo.atividades, "ignoradas": len(resumo.ignoradas)}
