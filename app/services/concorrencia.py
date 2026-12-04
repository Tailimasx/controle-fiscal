"""Controle de concorrência com mescla por campo (seção 5.2 da especificação).

Problema: 4 pessoas podem editar o mesmo lançamento ao mesmo tempo. Sem cuidado, quem salva
por último apaga, sem perceber, o que a outra pessoa gravou.

Solução: cada registro tem um número de versão (`version`). Quem edita informa a versão que abriu
e, para cada campo alterado, o valor que viu na tela (original) e o valor novo. O servidor compara
campo a campo: se a outra pessoa mexeu em campos diferentes, as duas edições são mescladas; se
mexeu no mesmo campo com valores diferentes, é conflito e nada é gravado.
"""
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any

from sqlalchemy.orm import Session

from app.db import Base
from app.models import Atividade, Empresa, Usuario

# Campos que a tela pode alterar. Qualquer outro (id, version, criado_por...) é recusado.
CAMPOS_EDITAVEIS: dict[type, set[str]] = {
    Empresa: {"razao_social", "regime_atual", "codigo", "cnpj", "municipio", "insc_estadual",
              "insc_municipal", "perfil", "anexo", "observacao", "ativo"},
    Atividade: {"situacao", "data_conclusao", "valor", "data_envio", "canal", "observacao",
                "responsavel_id"},
}


class ConflitoEdicao(Exception):
    """Outra pessoa alterou o(s) mesmo(s) campo(s) com outro valor. Nada foi gravado."""

    def __init__(self, atual: dict, campos: list[str], atualizado_por: str | None,
                 atualizado_em: datetime):
        super().__init__(f"Conflito de edição nos campos: {', '.join(campos) or '(registro)'}")
        self.atual = atual                    # registro como está agora no banco (para a tela)
        self.campos = campos                  # campos em conflito
        self.atualizado_por = atualizado_por  # nome de quem gravou por último
        self.atualizado_em = atualizado_em


class RegistroExcluido(Exception):
    """O registro foi excluído por outra pessoa enquanto estava aberto."""

    def __init__(self, id: int):
        super().__init__("Este lançamento foi excluído.")
        self.id = id


@dataclass
class ResultadoEdicao:
    registro: Base
    mesclados: list[str]  # campos que outra pessoa mudou no meio-tempo (só informativo)


def _converter(modelo: type, campo: str, valor: Any) -> Any:
    """Converte o valor para o tipo Python da coluna: "4250.00" → Decimal, "2025-11-17" → date,
    "EMAIL" → Canal.EMAIL. Vazio ("" ou None) vira None. Assim valores iguais em formatos
    diferentes são reconhecidos como iguais."""
    if valor is None or valor == "":
        return None
    tipo = modelo.__table__.c[campo].type.python_type
    if isinstance(valor, tipo):
        return valor
    if tipo is date:
        return date.fromisoformat(str(valor))
    if tipo is Decimal:
        return Decimal(str(valor))
    return tipo(valor)  # Enum, int, str, bool


def _iguais(modelo: type, campo: str, a: Any, b: Any) -> bool:
    return _converter(modelo, campo, a) == _converter(modelo, campo, b)


def _json(valor: Any) -> Any:
    """Valor pronto para JSON: Decimal → texto, data → ISO, Enum → seu valor."""
    if isinstance(valor, Decimal):
        return str(valor)
    if isinstance(valor, (date, datetime)):
        return valor.isoformat()
    if isinstance(valor, Enum):
        return valor.value
    return valor


def _snapshot(registro: Base) -> dict:
    """Campos editáveis + id + version, em formato JSON."""
    dados = {campo: _json(getattr(registro, campo)) for campo in sorted(CAMPOS_EDITAVEIS[type(registro)])}
    dados["id"] = registro.id
    dados["version"] = registro.version
    return dados


def _bloquear(session: Session, modelo: type, id: int) -> Base:
    """SELECT ... FOR UPDATE: trava a linha até o commit/rollback. Outra gravação no mesmo
    registro espera aqui, na fila; gravações em registros diferentes não se atrapalham.
    `populate_existing` garante que lemos o valor mais novo do banco, não o da memória."""
    registro = session.get(modelo, id, with_for_update=True, populate_existing=True)
    if registro is None:
        session.rollback()
        raise RegistroExcluido(id)
    return registro


def _conflito(session: Session, registro: Base, campos: list[str]) -> ConflitoEdicao:
    """Monta o erro com o registro atual e quem o alterou, e desfaz a transação (solta a trava)."""
    atual = _snapshot(registro)
    autor = session.get(Usuario, registro.atualizado_por) if registro.atualizado_por else None
    erro = ConflitoEdicao(atual, campos, autor.nome if autor else None, registro.atualizado_em)
    session.rollback()
    return erro


def aplicar_edicao(session: Session, modelo: type[Empresa] | type[Atividade], id: int, version: int,
                   alteracoes: dict[str, tuple[Any, Any]], usuario_id: int,
                   vistos: dict[str, Any] | None = None) -> ResultadoEdicao:
    """Grava a edição de um registro sem apagar o que outra pessoa gravou no meio-tempo.

    - `version`: versão que o usuário abriu na tela.
    - `alteracoes[campo] = (valor_original_visto, valor_novo)`: só os campos que ele alterou.
    - `vistos` (opcional): o registro inteiro como o usuário o carregou na tela. Serve só para
      descobrir quais campos *outra pessoa* mudou nesse meio-tempo (lista `mesclados`, para a tela
      avisar "mesclado com a alteração de Fulana"). Sem ele, `mesclados` fica vazio: não guardamos
      histórico, então não há outro jeito de saber.

    Retorna `ResultadoEdicao`; levanta `ConflitoEdicao` (nada gravado) ou `RegistroExcluido`.
    """
    # Passo 0: só aceita campos editáveis (protege id, version, autor...).
    invalidos = set(alteracoes) - CAMPOS_EDITAVEIS[modelo]
    if invalidos:
        raise ValueError(f"Campos não editáveis: {', '.join(sorted(invalidos))}")

    # Passo 1: lê o registro travando a linha (ou descobre que ele foi excluído).
    registro = _bloquear(session, modelo, id)
    mudou_desde_que_abriu = registro.version != version

    # Passo 2: decide, campo a campo, o que fazer com cada alteração enviada.
    conflitos, aplicar = [], {}
    for campo, (original, novo) in alteracoes.items():
        atual = getattr(registro, campo)
        if not mudou_desde_que_abriu or _iguais(modelo, campo, atual, original):
            # Ninguém mexeu neste campo desde que o usuário abriu: aplica o valor novo.
            aplicar[campo] = _converter(modelo, campo, novo)
        elif _iguais(modelo, campo, atual, novo):
            # Outra pessoa já gravou exatamente o mesmo valor: nada a fazer.
            pass
        else:
            # Outra pessoa mudou este campo para outro valor: conflito.
            conflitos.append(campo)

    # Passo 3: com qualquer conflito, não grava NADA (nem os campos sem conflito).
    if conflitos:
        raise _conflito(session, registro, conflitos)

    # Passo 4: campos que outra pessoa mudou e que este usuário não enviou (só informativo).
    # Compara o valor atual com o que o usuário viu ao abrir (`vistos`).
    mesclados = []
    if mudou_desde_que_abriu and vistos:
        mesclados = sorted(
            campo for campo in CAMPOS_EDITAVEIS[modelo] - set(alteracoes)
            if campo in vistos and not _iguais(modelo, campo, getattr(registro, campo), vistos[campo])
        )

    # Passo 5: grava tudo, sobe a versão, registra quem/quando e confirma (solta a trava).
    for campo, valor in aplicar.items():
        setattr(registro, campo, valor)
    registro.version += 1
    registro.atualizado_por = usuario_id
    registro.atualizado_em = datetime.now(timezone.utc)
    session.commit()
    return ResultadoEdicao(registro=registro, mesclados=mesclados)


def excluir_com_versao(session: Session, modelo: type[Empresa] | type[Atividade], id: int, version: int,
                       usuario_id: int) -> dict:
    """Exclui o registro só se ninguém o alterou desde que o usuário o abriu (mesma `version`).

    Retorna como o registro estava (para avisar as outras telas). Se a versão mudou, levanta
    `ConflitoEdicao` com o registro atual; se já foi excluído, `RegistroExcluido`.
    `usuario_id` fica para o aviso em tempo real (a linha excluída não guarda autor).
    """
    registro = _bloquear(session, modelo, id)
    if registro.version != version:
        raise _conflito(session, registro, [])
    snapshot = _snapshot(registro)
    session.delete(registro)
    session.commit()
    return snapshot
