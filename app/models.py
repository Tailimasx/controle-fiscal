"""Tabelas do banco (SQLAlchemy 2). Ver seção 5.1 da especificação."""
from datetime import date, datetime
from decimal import Decimal
from enum import Enum

from sqlalchemy import (Boolean, Date, DateTime, ForeignKey, Index, Integer, Numeric, String,
                        Text, UniqueConstraint, func)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Regime(str, Enum):
    PRESUMIDO_REAL = "PRESUMIDO_REAL"
    SIMPLES = "SIMPLES"


class Situacao(str, Enum):
    # Situação gravada. "ATRASADO" não existe aqui: é calculado na exibição.
    CONCLUIDO = "CONCLUIDO"
    SEM_MOVIMENTO = "SEM_MOVIMENTO"
    PENDENTE = "PENDENTE"
    AGUARDANDO_CLIENTE = "AGUARDANDO_CLIENTE"


class Canal(str, Enum):
    EMAIL = "EMAIL"
    WHATSAPP = "WHATSAPP"
    EMAIL_WHATSAPP = "EMAIL_WHATSAPP"
    OUTRO = "OUTRO"


class Origem(str, Enum):
    IMPORTACAO = "IMPORTACAO"
    MANUAL = "MANUAL"


def _coluna_enum(enum: type[Enum], nome: str) -> SAEnum:
    """Enum nativo do PostgreSQL."""
    return SAEnum(enum, name=nome)


def _agora() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), default=func.now())


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(100))
    login: Mapped[str] = mapped_column(String(50), unique=True)
    senha_hash: Mapped[str] = mapped_column(String(200))
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    admin: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # só o admin importa a planilha
    criado_em: Mapped[datetime] = _agora()


class Empresa(Base):
    __tablename__ = "empresas"

    id: Mapped[int] = mapped_column(primary_key=True)
    razao_social: Mapped[str] = mapped_column(String(200))
    regime_atual: Mapped[Regime] = mapped_column(_coluna_enum(Regime, "regime"))
    codigo: Mapped[str | None] = mapped_column(String(50))  # não é único
    cnpj: Mapped[str | None] = mapped_column(String(14), unique=True)  # só dígitos; vários NULL são permitidos
    municipio: Mapped[str | None] = mapped_column(String(100))
    insc_estadual: Mapped[str | None] = mapped_column(String(50))
    insc_municipal: Mapped[str | None] = mapped_column(String(50))
    perfil: Mapped[str | None] = mapped_column(String(100))
    anexo: Mapped[str | None] = mapped_column(String(50))
    observacao: Mapped[str | None] = mapped_column(Text)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    # Incrementada manualmente pelo serviço de concorrência (não é version_id_col do SQLAlchemy:
    # precisamos comparar campo a campo antes de gravar, para mesclar edições diferentes).
    version: Mapped[int] = mapped_column(Integer, default=1)
    criado_em: Mapped[datetime] = _agora()
    criado_por: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    atualizado_em: Mapped[datetime] = _agora()
    atualizado_por: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))


class Carteira(Base):
    """Empresa presente na aba de uma competência (mês), com o regime e o nome daquele mês."""

    __tablename__ = "carteira"
    __table_args__ = (UniqueConstraint("empresa_id", "competencia"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"))
    competencia: Mapped[date] = mapped_column(Date)  # sempre dia 1
    regime: Mapped[Regime] = mapped_column(_coluna_enum(Regime, "regime"))
    nome_no_mes: Mapped[str | None] = mapped_column(String(200))
    ordem: Mapped[int] = mapped_column(Integer, default=0)  # posição da linha na aba


class TipoObrigacao(Base):
    __tablename__ = "tipos_obrigacao"
    __table_args__ = (UniqueConstraint("nome", "regime"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(200))  # como na planilha
    regime: Mapped[Regime] = mapped_column(_coluna_enum(Regime, "regime"))
    ordem: Mapped[int] = mapped_column(Integer, default=0)  # ordem das colunas na planilha
    dia_vencimento: Mapped[int | None] = mapped_column(Integer)  # 1–31; nulo até a usuária definir
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)


class Atividade(Base):
    """Lançamento de uma obrigação. Sem unicidade: pode haver várias do mesmo tipo no mês."""

    __tablename__ = "atividades"
    __table_args__ = (
        Index("ix_atividades_competencia_empresa", "competencia", "empresa_id"),
        Index("ix_atividades_tipo_obrigacao", "tipo_obrigacao_id"),
        Index("ix_atividades_situacao", "situacao"),
        Index("ix_atividades_responsavel", "responsavel_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"))
    competencia: Mapped[date] = mapped_column(Date)  # sempre dia 1
    tipo_obrigacao_id: Mapped[int] = mapped_column(ForeignKey("tipos_obrigacao.id"))
    situacao: Mapped[Situacao] = mapped_column(_coluna_enum(Situacao, "situacao"))
    data_conclusao: Mapped[date | None] = mapped_column(Date)
    valor: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    data_envio: Mapped[date | None] = mapped_column(Date)
    canal: Mapped[Canal | None] = mapped_column(_coluna_enum(Canal, "canal"))
    observacao: Mapped[str | None] = mapped_column(Text)
    texto_original: Mapped[str | None] = mapped_column(Text)  # valor bruto da célula importada
    responsavel_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    origem: Mapped[Origem] = mapped_column(_coluna_enum(Origem, "origem"), default=Origem.MANUAL)
    origem_celula: Mapped[str | None] = mapped_column(String(50))  # ex.: "11-2026!K30"
    version: Mapped[int] = mapped_column(Integer, default=1)  # incremento manual, como em Empresa
    criado_em: Mapped[datetime] = _agora()
    criado_por: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    atualizado_em: Mapped[datetime] = _agora()
    atualizado_por: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
