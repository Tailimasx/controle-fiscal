"""Formatos de entrada da API (Pydantic) e conversão dos registros em JSON."""
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any

from fastapi import HTTPException
from pydantic import (AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, StrictBool,
                      TypeAdapter, ValidationError, field_validator, model_validator)

from app.models import Atividade, Canal, Empresa, Regime, Situacao
# Mesma conversão que o serviço de concorrência fará depois de travar a linha: usada só para
# conferir, antes da trava, se os valores "de"/"vistos" enviados pela tela não vão estourar lá.
from app.services.concorrencia import CAMPOS_EDITAVEIS, _converter as converter_valor


# ---------- tipos reutilizáveis ----------

def _vazio_none(v: Any) -> Any:
    """Texto em branco vira nulo (campo limpo na tela)."""
    return None if isinstance(v, str) and not v.strip() else v


def _nao_vazio(v: str) -> str:
    if not v.strip():
        raise ValueError("Campo obrigatório.")
    return v


def _competencia(v: Any) -> Any:
    """"2026-11" vira 2026-11-01."""
    if isinstance(v, str) and re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", v):
        return date(int(v[:4]), int(v[5:]), 1)
    return v


def _dia_um(v: date) -> date:
    if v.day != 1:
        raise ValueError("A competência deve ser um mês no formato AAAA-MM.")
    return v


def _cnpj(v: Any) -> Any:
    """Guarda só os dígitos (como na importação)."""
    return re.sub(r"\D", "", v) if isinstance(v, str) else v


def _valor(v: Any) -> Decimal | None:
    """Aceita número ou texto: "1234.56" ou "1.234,56" (formato brasileiro, quando há vírgula)."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, bool):
        raise ValueError("Valor inválido.")
    try:
        if isinstance(v, str):
            texto = v.strip()
            if "," in texto:
                texto = texto.replace(".", "").replace(",", ".")
            numero = Decimal(texto)
        else:
            numero = Decimal(str(v))
    except (InvalidOperation, ValueError):
        raise ValueError("Valor inválido. Use 1234.56 ou 1.234,56.") from None
    if not numero.is_finite():
        raise ValueError("Valor inválido.")
    if numero < 0:
        raise ValueError("O valor não pode ser negativo.")
    if numero != numero.quantize(Decimal("0.01")):
        raise ValueError("Use no máximo 2 casas decimais.")
    if numero >= Decimal(10) ** 12:
        raise ValueError("Valor grande demais.")
    return numero


def _texto(tamanho: int | None = None):
    """Texto opcional; em branco vira nulo."""
    base = Annotated[str, Field(max_length=tamanho)] if tamanho else str
    return Annotated[base | None, BeforeValidator(_vazio_none)]


Competencia = Annotated[date, BeforeValidator(_competencia), AfterValidator(_dia_um)]
RazaoSocial = Annotated[str, AfterValidator(_nao_vazio), Field(max_length=200)]
Cnpj = Annotated[Annotated[str, Field(max_length=14)] | None, BeforeValidator(_vazio_none), BeforeValidator(_cnpj)]  # _cnpj roda 1º
Data = Annotated[date | None, BeforeValidator(_vazio_none)]
CanalOpcional = Annotated[Canal | None, BeforeValidator(_vazio_none)]
IdOpcional = Annotated[int | None, BeforeValidator(_vazio_none)]
Valor = Annotated[Decimal | None, BeforeValidator(_valor)]


def competencia_texto(d: date) -> str:
    return d.strftime("%Y-%m")


# ---------- entradas ----------

class EmpresaEntrada(BaseModel):
    model_config = ConfigDict(extra="forbid")

    razao_social: RazaoSocial
    regime_atual: Regime
    codigo: _texto(50) = None
    cnpj: Cnpj = None
    municipio: _texto(100) = None
    insc_estadual: _texto(50) = None
    insc_municipal: _texto(50) = None
    perfil: _texto(100) = None
    anexo: _texto(50) = None
    observacao: _texto() = None
    ativo: StrictBool = True  # só booleano de verdade: "false" (texto) seria aceito como verdadeiro


class AtividadeEntrada(BaseModel):
    model_config = ConfigDict(extra="forbid")

    empresa_id: int
    competencia: Competencia
    tipo_obrigacao_id: int
    situacao: Situacao = Situacao.PENDENTE
    data_conclusao: Data = None
    valor: Valor = None
    data_envio: Data = None
    canal: CanalOpcional = None
    observacao: _texto() = None
    responsavel_id: IdOpcional = None  # sem valor: a pessoa logada

    @model_validator(mode="after")
    def _canal_com_envio(self):
        if self.data_envio and not self.canal:
            raise ValueError("Informe o canal quando há data de envio.")
        return self


class TipoEdicao(BaseModel):
    """Só os campos enviados são alterados (dia_vencimento null = sem vencimento)."""
    model_config = ConfigDict(extra="forbid")

    dia_vencimento: Annotated[int | None, Field(ge=1, le=31)] = None
    ativo: StrictBool = True


class CarteiraEntrada(BaseModel):
    model_config = ConfigDict(extra="forbid")

    empresa_id: int
    competencia: Competencia
    regime: Regime


class Troca(BaseModel):
    """Um campo editado: o valor que a pessoa viu (`de`) e o novo (`para`)."""
    model_config = ConfigDict(extra="forbid")

    de: Any
    para: Any


class EdicaoEntrada(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int
    alteracoes: dict[str, Troca]
    vistos: dict[str, Any] | None = None  # o registro como a tela o carregou (para `mesclados`)


# Validadores por campo editável, reaproveitando os tipos das entradas acima.
def _adaptadores(entrada: type[BaseModel], modelo: type) -> dict[str, TypeAdapter]:
    return {campo: TypeAdapter(Annotated[info.annotation, *info.metadata] if info.metadata else info.annotation)
            for campo, info in entrada.model_fields.items() if campo in CAMPOS_EDITAVEIS[modelo]}


_ADAPTADORES = {Empresa: _adaptadores(EmpresaEntrada, Empresa),
                Atividade: _adaptadores(AtividadeEntrada, Atividade)}


def _conferir_visto(modelo: type, campo: str, valor: Any) -> str | None:
    """Mensagem de erro se o valor visto não puder ser comparado pelo serviço de concorrência."""
    if valor is not None and modelo.__table__.c[campo].type.python_type is bool and not isinstance(valor, bool):
        return "Esperado verdadeiro ou falso."
    try:
        convertido = converter_valor(modelo, campo, valor)
    except (ValueError, TypeError, ArithmeticError):
        return "Valor inválido."
    if isinstance(convertido, Decimal) and not convertido.is_finite():
        return "Valor inválido."
    return None


def validar_edicao(modelo: type, corpo: EdicaoEntrada) -> tuple[dict[str, tuple], dict[str, Any] | None]:
    """Valida e converte tudo ANTES de o serviço travar a linha (assim ele nunca trava e falha depois).
    Retorna (alteracoes {campo: (de, para_convertido)}, vistos). Erro → 422."""
    adaptadores = _ADAPTADORES[modelo]
    erros: list[dict] = []
    alteracoes: dict[str, tuple] = {}
    if not corpo.alteracoes:
        erros.append({"campo": "alteracoes", "mensagem": "Nenhuma alteração enviada."})
    for campo, troca in corpo.alteracoes.items():
        if campo not in adaptadores:
            erros.append({"campo": campo, "mensagem": "Campo não editável."})
            continue
        try:
            para = adaptadores[campo].validate_python(troca.para)
        except ValidationError as erro:
            erros.append({"campo": campo, "mensagem": erro.errors()[0]["msg"]})
            continue
        if (mensagem := _conferir_visto(modelo, campo, troca.de)):
            erros.append({"campo": f"{campo}.de", "mensagem": mensagem})
        alteracoes[campo] = (troca.de, para)
    vistos = None
    if corpo.vistos is not None:
        vistos = {c: v for c, v in corpo.vistos.items() if c in adaptadores}  # ignora id, version...
        for campo, valor in vistos.items():
            if (mensagem := _conferir_visto(modelo, campo, valor)):
                erros.append({"campo": f"vistos.{campo}", "mensagem": mensagem})
    if erros:
        raise HTTPException(422, erros)
    return alteracoes, vistos


# ---------- filtro de GET /api/atividades (reaproveitado pela exportação) ----------

ORDENS = ("competencia", "empresa", "tipo", "situacao", "valor", "atualizado_em")


class FiltroAtividades(BaseModel):
    model_config = ConfigDict(extra="forbid")

    competencia: Competencia | None = None
    regime: Regime | None = None
    empresa_id: int | None = None
    tipo_id: int | None = None
    situacao: str | None = None  # situação exibida: as 4 gravadas ou ATRASADO
    responsavel_id: int | None = None
    canal: Canal | None = None
    q: str | None = None  # razão social, CNPJ ou observação
    ordem: str | None = None  # um de ORDENS; prefixo "-" = decrescente
    pagina: int = Field(1, ge=1)
    por_pagina: int = Field(50, ge=1, le=500)

    @model_validator(mode="before")
    @classmethod
    def _vazio_vira_nulo(cls, dados: Any) -> Any:
        """Filtro em branco na tela (?q=&canal=) significa "sem filtro"."""
        if isinstance(dados, dict):
            return {k: (None if v == "" else v) for k, v in dados.items()}
        return dados

    @field_validator("situacao")
    @classmethod
    def _situacao_valida(cls, v: str | None) -> str | None:
        if v is not None and v not in {s.value for s in Situacao} | {"ATRASADO"}:
            raise ValueError("Situação inválida.")
        return v

    @field_validator("ordem")
    @classmethod
    def _ordem_valida(cls, v: str | None) -> str | None:
        if v is not None and v.lstrip("-") not in ORDENS:
            raise ValueError(f"Ordem inválida. Use uma de: {', '.join(ORDENS)} (prefixo - = decrescente).")
        return v


# ---------- saídas ----------

def empresa_dict(e: Empresa) -> dict:
    return {"id": e.id, "razao_social": e.razao_social, "regime_atual": e.regime_atual.value,
            "codigo": e.codigo, "cnpj": e.cnpj, "municipio": e.municipio,
            "insc_estadual": e.insc_estadual, "insc_municipal": e.insc_municipal,
            "perfil": e.perfil, "anexo": e.anexo, "observacao": e.observacao,
            "ativo": e.ativo, "version": e.version}
