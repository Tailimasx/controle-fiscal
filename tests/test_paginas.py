"""Testes das páginas HTML: redirecionamento sem login e layout com login."""
import pytest

from app.auth import hash_senha
from app.models import Usuario

ROTAS = ("/controle", "/lancamentos", "/empresas", "/obrigacoes", "/importar", "/painel")


@pytest.fixture
def logado(client, db):
    db.add(Usuario(nome="Ana", login="ana", senha_hash=hash_senha("segredo")))
    db.commit()
    assert client.post("/api/login", json={"login": "ana", "senha": "segredo"}).status_code == 200
    return client


def test_paginas_sem_login_redirecionam(client):
    for rota in ROTAS:
        resposta = client.get(rota, follow_redirects=False)
        assert resposta.status_code == 303, rota
        assert resposta.headers["location"] == f"/login?volta=%2F{rota[1:]}"
    # a consulta (?…) também volta depois do login
    resposta = client.get("/lancamentos?situacao=ATRASADO", follow_redirects=False)
    assert resposta.headers["location"] == "/login?volta=%2Flancamentos%3Fsituacao%3DATRASADO"
    resposta = client.get("/", follow_redirects=False)
    assert resposta.status_code == 303 and resposta.headers["location"] == "/controle"


def test_login_sem_sessao_200(client):
    resposta = client.get("/login")
    assert resposta.status_code == 200
    assert 'id="form-login"' in resposta.text and 'lang="pt-BR"' in resposta.text


def test_paginas_com_login_200(logado):
    for rota in ROTAS:
        resposta = logado.get(rota)
        assert resposta.status_code == 200, rota
        assert 'id="indicador-conexao"' in resposta.text
        assert f'href="{rota}" aria-current="page"' in resposta.text  # item do menu ativo
        assert "Ana" in resposta.text


def test_controle_carrega_script_e_elementos(logado):
    texto = logado.get("/controle").text
    assert '<script type="module" src="/static/js/controle.js">' in texto
    for id_ in ("filtro-competencia", "filtro-regime", "filtro-empresa", "filtro-situacao", "filtro-responsavel",
                "matriz", "matriz-rodape", "modelo-lancamento", "form-lancamento"):
        assert f'id="{id_}"' in texto, id_
    assert "data-preservar" in texto


def test_arquivos_estaticos(client):
    # a logo fica fora do Git (.gitignore): não entra aqui
    for caminho in ("/static/css/app.css", "/static/js/api.js", "/static/js/ui.js", "/static/js/controle.js"):
        assert client.get(caminho).status_code == 200, caminho
