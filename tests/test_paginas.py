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


# Cada tela carrega o próprio JS e traz os elementos que ele usa.
ELEMENTOS_DAS_TELAS = {
    "/lancamentos": ("lancamentos.js", ("filtros", "filtro-competencia", "filtro-regime", "filtro-q", "filtro-tipo",
                                        "filtro-situacao", "filtro-responsavel", "filtro-canal", "lista", "lista-total",
                                        "pagina-anterior", "pagina-proxima", "exportar-xlsx", "exportar-csv",
                                        "modelo-lancamento", "form-lancamento")),
    "/empresas": ("empresas.js", ("filtro-q", "filtro-regime", "filtro-ativo", "nova-empresa", "lista", "lista-total",
                                  "modelo-empresa", "form-empresa")),
    "/obrigacoes": ("obrigacoes.js", ("filtro-regime", "lista")),
    "/painel": ("painel.js", ("filtro-competencia", "filtro-regime", "cartoes", "por-responsavel")),
}


@pytest.mark.parametrize("rota", ELEMENTOS_DAS_TELAS)
def test_telas_carregam_script_e_elementos(logado, rota):
    script, ids = ELEMENTOS_DAS_TELAS[rota]
    texto = logado.get(rota).text
    assert f'<script type="module" src="/static/js/{script}">' in texto
    for id_ in ids:
        assert f'id="{id_}"' in texto, id_


def test_formulario_do_lancamento_e_compartilhado(logado):
    # o mesmo formulário nas duas telas; "+ Nova atividade" só existe na célula do controle mensal
    assert 'data-acao="nova"' in logado.get("/controle").text
    assert 'data-acao="nova"' not in logado.get("/lancamentos").text
    assert 'name="responsavel_id"' in logado.get("/lancamentos").text


def test_obrigacoes_explica_o_vencimento(logado):
    texto = logado.get("/obrigacoes").text
    assert "O dia de vencimento é o dia do mês seguinte à competência." in texto
    assert "Sem dia definido, a obrigação nunca aparece como atrasada." in texto


def test_arquivos_estaticos(client):
    # a logo fica fora do Git (.gitignore): não entra aqui
    for caminho in ("/static/css/app.css", "/static/js/api.js", "/static/js/ui.js", "/static/js/eventos.js",
                    "/static/js/atualizacao.js", "/static/js/edicao.js", "/static/js/lancamento.js",
                    "/static/js/controle.js", "/static/js/lancamentos.js", "/static/js/empresas.js",
                    "/static/js/obrigacoes.js", "/static/js/painel.js"):
        assert client.get(caminho).status_code == 200, caminho
