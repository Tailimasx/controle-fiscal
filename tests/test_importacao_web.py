"""Testes da importação da planilha pela tela (POST /api/importar) e do estado (GET /api/importacao)."""
import pytest
from openpyxl import Workbook
from sqlalchemy import func, select

from app.auth import hash_senha
from app.models import Atividade, Usuario
from app.services import importador
from tests.fixtures import gerar_planilha


@pytest.fixture(autouse=True)
def resumo_temporario(tmp_path, monkeypatch):
    """O resumo vai para um arquivo temporário: o docs/ultima_importacao.md real nunca é tocado."""
    arquivo = tmp_path / "ultima_importacao.md"
    monkeypatch.setattr(importador, "ARQUIVO_RESUMO", arquivo)
    return arquivo


@pytest.fixture
def usuarios(db):
    db.add_all([Usuario(login="importacao", nome="Importação", ativo=False, senha_hash="x"),
                Usuario(login="admin", nome="Admin", senha_hash=hash_senha("segredo"), admin=True),
                Usuario(login="ana", nome="Ana", senha_hash=hash_senha("segredo"))])
    db.commit()


def _entrar(client, login):
    assert client.post("/api/login", json={"login": login, "senha": "segredo"}).status_code == 200


def _enviar(client, caminho, nome=None):
    with open(caminho, "rb") as f:
        return client.post("/api/importar", files={"arquivo": (nome or caminho.name, f)})


def test_me_devolve_admin(client, usuarios):
    _entrar(client, "admin")
    assert client.get("/api/me").json()["admin"] is True
    _entrar(client, "ana")
    assert client.get("/api/me").json()["admin"] is False


def test_importar_exige_login(client, usuarios, tmp_path):
    assert _enviar(client, gerar_planilha(tmp_path)).status_code == 401


def test_nao_admin_recebe_403(client, usuarios, db, tmp_path):
    _entrar(client, "ana")
    resposta = _enviar(client, gerar_planilha(tmp_path))
    assert resposta.status_code == 403
    assert resposta.json() == {"detail": "Somente o administrador pode importar a planilha."}
    assert db.scalar(select(func.count()).select_from(Atividade)) == 0


def test_extensao_errada_422(client, usuarios, tmp_path):
    _entrar(client, "admin")
    texto = tmp_path / "dados.csv"
    texto.write_text("a;b")
    resposta = _enviar(client, texto)
    assert resposta.status_code == 422 and ".xlsx" in resposta.json()["detail"]


def test_arquivo_grande_demais_422(client, usuarios, tmp_path, monkeypatch):
    monkeypatch.setattr("app.routers.importacao.LIMITE_BYTES", 10)
    _entrar(client, "admin")
    resposta = _enviar(client, gerar_planilha(tmp_path))
    assert resposta.status_code == 422 and "20 MB" in resposta.json()["detail"]


def test_fora_do_modelo_422_e_nada_gravado(client, usuarios, db, tmp_path):
    _entrar(client, "admin")
    livro = Workbook()
    livro.active.title = "Planilha1"
    livro.active["A1"] = "EMPRESA"
    fora = tmp_path / "outra.xlsx"
    livro.save(fora)
    resposta = _enviar(client, fora)
    assert resposta.status_code == 422 and "modelo de referência" in resposta.json()["detail"]
    falso = tmp_path / "falso.xlsx"  # extensão .xlsx, mas não é uma planilha
    falso.write_bytes(b"nao e um zip")
    resposta = _enviar(client, falso)
    assert resposta.status_code == 422 and "válida" in resposta.json()["detail"]
    assert db.scalar(select(func.count()).select_from(Atividade)) == 0


def test_importa_grava_resumo_publica_evento_e_recusa_repetir(client, usuarios, db, tmp_path, resumo_temporario,
                                                               monkeypatch):
    eventos = []
    monkeypatch.setattr("app.routers.importacao.broadcaster.publicar", eventos.append)
    _entrar(client, "admin")
    assert client.get("/api/importacao").json() == {"ja_importada": False, "resumo_markdown": None}

    resposta = _enviar(client, gerar_planilha(tmp_path))
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert (corpo["empresas"], corpo["carteira"], corpo["atividades"]) == (5, 8, 10)
    assert corpo["resumo_markdown"].startswith("# Última importação")
    assert resumo_temporario.read_text(encoding="utf-8") == corpo["resumo_markdown"]
    assert len(eventos) == 1
    assert (eventos[0]["entidade"], eventos[0]["acao"], eventos[0]["por"]) == ("importacao", "criado", "Admin")

    estado = client.get("/api/importacao").json()
    assert estado == {"ja_importada": True, "resumo_markdown": corpo["resumo_markdown"]}
    repetida = _enviar(client, gerar_planilha(tmp_path))
    assert repetida.status_code == 409
    assert repetida.json() == {"detail": "A planilha de referência já foi importada."}
    assert len(eventos) == 1


def test_importacao_exige_login(client):
    assert client.get("/api/importacao").status_code == 401
