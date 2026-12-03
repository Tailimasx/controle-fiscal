from datetime import date

import pytest
from sqlalchemy.exc import IntegrityError

from app.models import Atividade, Carteira, Empresa, Regime, Situacao, TipoObrigacao, Usuario
from scripts.criar_usuarios import criar_usuarios

COMPETENCIA = date(2026, 11, 1)


def _empresa(db) -> Empresa:
    empresa = Empresa(razao_social="Empresa Teste", regime_atual=Regime.SIMPLES)
    db.add(empresa)
    db.commit()
    return empresa


def test_carteira_unica_por_empresa_e_competencia(db):
    empresa = _empresa(db)
    db.add(Carteira(empresa_id=empresa.id, competencia=COMPETENCIA, regime=Regime.SIMPLES, ordem=1))
    db.commit()
    db.add(Carteira(empresa_id=empresa.id, competencia=COMPETENCIA, regime=Regime.SIMPLES, ordem=2))
    with pytest.raises(IntegrityError):
        db.commit()


def test_empresa_aceita_varias_atividades_mesma_competencia_e_tipo(db):
    empresa = _empresa(db)
    tipo = TipoObrigacao(nome="DAS", regime=Regime.SIMPLES, ordem=1)
    db.add(tipo)
    db.commit()
    for _ in range(2):
        db.add(Atividade(empresa_id=empresa.id, competencia=COMPETENCIA, tipo_obrigacao_id=tipo.id,
                         situacao=Situacao.PENDENTE))
    db.commit()
    assert db.query(Atividade).count() == 2
    assert db.query(Atividade).first().version == 1


def test_criar_usuarios_idempotente(db):
    criar_usuarios(db)
    criar_usuarios(db)
    assert db.query(Usuario).count() == 5
    assert db.query(Usuario).filter_by(login="importacao").one().ativo is False
