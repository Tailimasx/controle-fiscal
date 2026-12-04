"""Edição e exclusão com controle de versão, compartilhadas por empresas e atividades."""
from typing import Any

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Atividade, Empresa, Usuario
from app.services.concorrencia import (ConflitoEdicao, RegistroExcluido, ResultadoEdicao, aplicar_edicao,
                                       excluir_com_versao)

MSG_EXCLUIDO = {Atividade: "Este lançamento foi excluído.", Empresa: "Esta empresa foi excluída."}


def _conflito_http(erro: ConflitoEdicao, modelo: type) -> HTTPException:
    objeto = "este lançamento" if modelo is Atividade else "este cadastro"
    quem = erro.atualizado_por or "Outra pessoa"
    hora = erro.atualizado_em.astimezone().strftime("%H:%M")
    return HTTPException(409, {"mensagem": f"{quem} alterou {objeto} às {hora}.", "campos": erro.campos,
                               "atual": erro.atual, "atualizado_por": erro.atualizado_por,
                               "atualizado_em": erro.atualizado_em.isoformat()})


def executar_edicao(db: Session, modelo: type, id: int, version: int, alteracoes: dict,
                    vistos: dict[str, Any] | None, usuario: Usuario, msg_integridade: str) -> ResultadoEdicao:
    """Chama o serviço de concorrência e traduz os erros dele em respostas HTTP.
    Os valores já devem ter sido validados (`schemas.validar_edicao`)."""
    try:
        return aplicar_edicao(db, modelo, id, version, alteracoes, usuario.id, vistos)
    except RegistroExcluido:  # o serviço já desfez a transação
        raise HTTPException(404, MSG_EXCLUIDO[modelo]) from None
    except ConflitoEdicao as erro:  # idem: nada foi gravado
        raise _conflito_http(erro, modelo) from None
    except IntegrityError:  # ex.: CNPJ repetido, só detectado no commit; solta a trava
        db.rollback()
        raise HTTPException(409, msg_integridade) from None
    except Exception:
        db.rollback()  # qualquer outra falha não pode deixar a linha travada
        raise


def executar_exclusao(db: Session, modelo: type, id: int, version: int, usuario: Usuario,
                      msg_integridade: str) -> dict:
    try:
        return excluir_com_versao(db, modelo, id, version, usuario.id)
    except RegistroExcluido:
        raise HTTPException(404, MSG_EXCLUIDO[modelo]) from None
    except ConflitoEdicao as erro:
        raise _conflito_http(erro, modelo) from None
    except IntegrityError:  # chave estrangeira: surgiu um vínculo entre a conferência e a exclusão
        db.rollback()
        raise HTTPException(409, msg_integridade) from None
    except Exception:
        db.rollback()
        raise
