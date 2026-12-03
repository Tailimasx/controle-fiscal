from app.db import get_db
from app.main import app


def test_saude_responde_com_banco(client):
    r = client.get("/saude")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "banco": "ok"}


def test_saude_responde_503_quando_banco_falha(client):
    class SessaoQuebrada:
        def execute(self, *args, **kwargs):
            raise RuntimeError("banco indisponível")

    app.dependency_overrides[get_db] = lambda: SessaoQuebrada()
    r = client.get("/saude")
    assert r.status_code == 503
    assert r.json()["status"] == "erro"
