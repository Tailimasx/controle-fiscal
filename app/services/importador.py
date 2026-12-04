"""Importação da planilha de referência (TESTE DEV - CONTROLE FISCAL.xlsx). Ver seção 3 da especificação.

Como a planilha é organizada:
- cada aba com nome "MM-AAAA" é uma competência (mês); as outras abas (ex.: "Planilha2") são ignoradas;
- cada aba tem dois blocos de empresas, cada um começando numa linha de cabeçalho cuja coluna A
  começa com "EMPRESA". O bloco é Presumido/Real se o cabeçalho tem a coluna "MUNI"; senão, Simples;
- no cabeçalho, as colunas cadastrais (CNPJ, COD...) descrevem a empresa; todas as outras são
  tipos de obrigação, e cada célula preenchida nelas vira uma atividade (lançamento).

A leitura usa openpyxl (e não Pandas) porque precisamos do formato da célula (data × número) e dos
comentários das células, que o Pandas descarta. O Pandas é usado no resumo por aba.
"""
import re
import warnings
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.utils.datetime import from_excel
from sqlalchemy import delete, exists, select
from sqlalchemy.orm import Session

from app.config import RAIZ
from app.models import (Atividade, Canal, Carteira, Empresa, Origem, Regime, Situacao,
                        TipoObrigacao, Usuario)

ABA_COMPETENCIA = re.compile(r"^(\d{2})-(\d{4})$")

# Colunas cadastrais (texto do cabeçalho normalizado -> campo da Empresa).
# A coluna A é sempre o nome da empresa ("EMPRESA", "EMPRESAS", "EMPRESAS - SIMPLES NAC"...).
COLUNAS_CADASTRAIS = {
    "MUNI": "municipio",
    "COD": "codigo",
    "CNPJ": "cnpj",
    "INSC. ESTADUAL": "insc_estadual",
    "INSC . ESTD": "insc_estadual",
    "INSC. MUNICIPAL": "insc_municipal",
    "PERFIL": "perfil",
    "ANEXO": "anexo",
}

# "17/11/2025 Whats", "06/11/2025 email", "13/11/2025 whats/email"
ENVIO = re.compile(r"^(\d{2}/\d{2}/\d{4})\s+(email|whats)(?:\s*/\s*(email|whats))?$", re.IGNORECASE)

TEXTOS_CONHECIDOS = {
    "NADA REC": Situacao.AGUARDANDO_CLIENTE,
    "JÁ PAGO": Situacao.CONCLUIDO,
    "PAGO": Situacao.CONCLUIDO,
    "OK": Situacao.CONCLUIDO,
}


def _sem_movimento(texto: str) -> bool:
    """"Sem movimento" tolerante a erros de digitação.

    Olha só as letras, em maiúsculas: "S/MOVIMENTO" vira "SMOVIMENTO", "S/M" vira "SM".
    Assim também valem S/MOVIMWNTO, S/MOVIMENTI e S/MOV, que aparecem na planilha.
    Regra aprovada: começa com "SMOV" ou é exatamente "SM". Nada além disso é adivinhado.
    """
    letras = re.sub(r"[^A-Z]", "", texto.upper())
    return letras.startswith("SMOV") or letras == "SM"


ARQUIVO_RESUMO = RAIZ / "docs" / "ultima_importacao.md"  # git-ignorado; os testes trocam por um arquivo temporário


class JaImportadoError(Exception):
    """O banco já tem dados importados e não foi pedido --recriar."""


class PlanilhaForaDoModeloError(Exception):
    """O arquivo não é uma planilha no modelo de referência (abas MM-AAAA com blocos "EMPRESA")."""


def ja_importado(session: Session) -> bool:
    return bool(session.scalar(select(exists().where(Atividade.origem == Origem.IMPORTACAO))))


def gravar_resumo(resumo: "ResumoImportacao") -> str:
    """Grava o resumo em docs/ultima_importacao.md (usado pelo script e pela tela) e devolve o texto."""
    texto = resumo.como_markdown()
    ARQUIVO_RESUMO.write_text(texto, encoding="utf-8")
    return texto


def ler_resumo() -> str | None:
    return ARQUIVO_RESUMO.read_text(encoding="utf-8") if ARQUIVO_RESUMO.exists() else None


@dataclass
class ConteudoCelula:
    situacao: Situacao
    data_conclusao: date | None
    valor: Decimal | None
    data_envio: date | None
    canal: Canal | None
    observacao: str | None
    texto_original: str


@dataclass
class ResumoImportacao:
    empresas: int
    carteira: int
    atividades: int
    por_aba: dict[str, dict[str, int]]
    ignoradas: list[str] = field(default_factory=list)

    def como_markdown(self) -> str:
        linhas = ["# Última importação", "",
                  f"- Empresas: {self.empresas}",
                  f"- Carteira (empresa × competência): {self.carteira}",
                  f"- Atividades importadas: {self.atividades}", "",
                  "| Aba | Presumido/Real | Simples | Atividades |", "|---|---:|---:|---:|"]
        for aba, n in self.por_aba.items():
            linhas.append(f"| {aba} | {n['presumido_real']} | {n['simples']} | {n['atividades']} |")
        linhas += ["", f"## Linhas ignoradas ({len(self.ignoradas)})", ""]
        linhas += [f"- {motivo}" for motivo in self.ignoradas] or ["- nenhuma"]
        return "\n".join(linhas) + "\n"


# ---------------------------------------------------------------- funções auxiliares

def normalizar(texto: object) -> str:
    """Texto de cabeçalho para comparação: sem espaços nas pontas, maiúsculas, espaços colapsados."""
    return " ".join(str(texto).split()).upper()


def _texto(valor: object) -> str | None:
    """Valor de célula cadastral como texto (414.0 -> "414"); None se vazia."""
    if valor is None:
        return None
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    texto = " ".join(str(valor).split())
    return texto or None


def _comentario(celula) -> str | None:
    """Comentário da célula no formato "[Autor] texto".

    O Excel costuma repetir o autor no início do texto ("OMNI:\\nnota..."); esse prefixo é retirado.
    """
    if celula.comment is None:
        return None
    autor = (celula.comment.author or "").strip()
    texto = celula.comment.text.strip()
    if autor and texto.startswith(autor + ":"):
        texto = texto[len(autor) + 1:]
    texto = " ".join(texto.split())
    return f"[{autor}] {texto}" if autor else texto


def interpretar_celula(valor: object, formato_data: bool) -> ConteudoCelula | None:
    """Traduz o conteúdo de uma célula de obrigação (tabela da seção 3 da especificação).

    `formato_data` = a célula tem estilo de data: é ele que decide se um número é data ou valor.
    Devolve None para célula vazia (não cria lançamento).
    """
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None

    def conteudo(situacao, original, **campos) -> ConteudoCelula:
        base = dict(data_conclusao=None, valor=None, data_envio=None, canal=None, observacao=None)
        return ConteudoCelula(situacao=situacao, texto_original=original, **(base | campos))

    # Data (o openpyxl já entrega datetime quando a célula tem formato de data)
    if isinstance(valor, (int, float)) and formato_data:
        valor = from_excel(valor)
    if isinstance(valor, datetime):
        return conteudo(Situacao.CONCLUIDO, valor.strftime("%d/%m/%Y"), data_conclusao=valor.date())
    if isinstance(valor, date):
        return conteudo(Situacao.CONCLUIDO, valor.strftime("%d/%m/%Y"), data_conclusao=valor)

    # Número = valor apurado (inclusive 0). round() limpa resíduos como 9119.700000000001.
    if isinstance(valor, (int, float)):
        return conteudo(Situacao.CONCLUIDO, str(valor), valor=Decimal(str(round(valor, 2))))

    texto = str(valor).strip()
    situacao = Situacao.SEM_MOVIMENTO if _sem_movimento(texto) else TEXTOS_CONHECIDOS.get(normalizar(texto))
    if situacao is not None:
        return conteudo(situacao, texto)

    envio = ENVIO.match(texto)
    if envio:
        canais = {envio.group(2).lower(), (envio.group(3) or envio.group(2)).lower()}
        canal = Canal.EMAIL_WHATSAPP if len(canais) == 2 else (
            Canal.EMAIL if "email" in canais else Canal.WHATSAPP)
        try:
            data = datetime.strptime(envio.group(1), "%d/%m/%Y").date()
        except ValueError:  # formato certo, mas data inexistente (ex.: 31/02): cai em "outro texto"
            data = None
        if data is not None:
            return conteudo(Situacao.CONCLUIDO, texto, data_envio=data, canal=canal)

    # Qualquer outro texto: fica pendente, com o texto como observação
    return conteudo(Situacao.PENDENTE, texto, observacao=texto)


def _abrir(caminho: Path):
    """Abre a planilha. data_only=True lê o resultado das fórmulas, não a fórmula.

    A planilha tem validações de dados e filtros que o openpyxl não suporta e avisa a cada aba;
    esses avisos (UserWarning do openpyxl) são silenciados só aqui.
    """
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", category=UserWarning, module=r"openpyxl\.")
        return load_workbook(caminho, data_only=True)


# ---------------------------------------------------------------- importação

class _Importacao:
    """Estado de uma importação: índices de empresas, tipos e carteira já existentes no banco."""

    def __init__(self, session: Session, autor: Usuario):
        self.session = session
        self.autor = autor
        # Chave da empresa: ("cnpj", dígitos) ou, sem CNPJ, ("nome", nome com espaços colapsados).
        self.empresas: dict[tuple[str, str], Empresa] = {}
        for empresa in session.scalars(select(Empresa)):
            chave = ("cnpj", empresa.cnpj) if empresa.cnpj else ("nome", empresa.razao_social)
            self.empresas[chave] = empresa
        self.tipos = {(t.regime, normalizar(t.nome)): t for t in session.scalars(select(TipoObrigacao))}
        self.carteira = {(c.empresa_id, c.competencia): c for c in session.scalars(select(Carteira))}
        self.empresas_vistas: set[int] = set()
        self.registros: list[dict] = []  # uma linha por carteira/atividade importada (resumo)
        self.ignoradas: list[str] = []

    def empresa(self, nome: str, cnpj: str | None, regime: Regime) -> Empresa:
        """Encontra (ou cria) a empresa. Como as abas são lidas da mais antiga para a mais recente,
        o nome e o regime gravados no fim são os da aba mais recente."""
        chave = ("cnpj", cnpj) if cnpj else ("nome", nome)
        empresa = self.empresas.get(chave)
        if empresa is None:
            empresa = Empresa(cnpj=cnpj, criado_por=self.autor.id)
            self.session.add(empresa)
            self.empresas[chave] = empresa
        empresa.razao_social = nome
        empresa.regime_atual = regime
        empresa.atualizado_por = self.autor.id
        return empresa

    def tipo(self, nome: str, regime: Regime, ordem: int) -> TipoObrigacao:
        """Tipo de obrigação de um cabeçalho. Casado pelo texto normalizado; o nome guardado é o
        texto original (sem espaços nas pontas) da aba mais recente em que aparece."""
        chave = (regime, normalizar(nome))
        tipo = self.tipos.get(chave)
        if tipo is None:
            tipo = TipoObrigacao(regime=regime)
            self.session.add(tipo)
            self.tipos[chave] = tipo
        tipo.nome = nome.strip()
        tipo.ordem = ordem
        return tipo

    def importar_aba(self, aba, competencia: date) -> None:
        # Algumas abas têm formatação até a coluna 16384, e o openpyxl cria uma célula para cada
        # posição percorrida: ler o retângulo inteiro esgota a memória. Por isso: 1) acha os
        # cabeçalhos olhando só a coluna A; 2) lê cada bloco só até a última coluna que tem valor
        # de verdade (o openpyxl guarda as células lidas do arquivo em aba._cells).
        ultima_coluna = max((col for (_, col), c in aba._cells.items() if c.value is not None), default=1)
        blocos = []
        for (celula,) in aba.iter_rows(max_col=1):
            if isinstance(celula.value, str) and normalizar(celula.value).startswith("EMPRESA"):
                linha = next(aba.iter_rows(min_row=celula.row, max_row=celula.row, max_col=ultima_coluna))
                cabecalho = [c for c in linha if _texto(c.value) is not None]  # ignora células só com espaços
                # Exige a coluna CNPJ, para não confundir com uma empresa cujo nome comece com "EMPRESA"
                if any(normalizar(c.value) == "CNPJ" for c in cabecalho):
                    blocos.append(cabecalho)
        vistas_na_aba: set[tuple[str, str]] = set()
        # Cada bloco vai da linha após o seu cabeçalho até a linha antes do próximo (ou o fim da aba)
        for n, cabecalho in enumerate(blocos):
            fim = blocos[n + 1][0].row - 1 if n + 1 < len(blocos) else aba.max_row
            linhas = aba.iter_rows(min_row=cabecalho[0].row + 1, max_row=fim,
                                   max_col=max(ultima_coluna, cabecalho[-1].column))
            self.importar_bloco(aba.title, competencia, cabecalho, linhas, vistas_na_aba)

    def importar_bloco(self, nome_aba, competencia, cabecalho, linhas, vistas_na_aba) -> None:
        # cabecalho = células preenchidas da linha de cabeçalho; a 1ª é a coluna A (nome da empresa)
        textos = {c.column: normalizar(c.value) for c in cabecalho[1:]}
        regime = Regime.PRESUMIDO_REAL if "MUNI" in textos.values() else Regime.SIMPLES
        # Mapeia cada coluna (pelo texto do cabeçalho, não pela letra): cadastral ou tipo de obrigação
        cadastrais = {col: COLUNAS_CADASTRAIS[t] for col, t in textos.items() if t in COLUNAS_CADASTRAIS}
        obrigacoes = {c.column: self.tipo(c.value, regime, c.column) for c in cabecalho[1:]
                      if c.column not in cadastrais}

        for linha in linhas:
            nome = _texto(linha[0].value)
            onde = f"{nome_aba}!A{linha[0].row}"
            outros = [c for c in linha[1:] if _texto(c.value) is not None or c.comment is not None]
            if nome is None:
                if outros:  # sem nome não há empresa a quem ligar o dado: registra para conferência
                    valores = ", ".join(f"{c.coordinate}={c.value!r}" for c in outros)
                    self.ignoradas.append(f"{onde} (sem nome de empresa): {valores}")
                continue
            dados = {campo: _texto(linha[col - 1].value) for col, campo in cadastrais.items()}
            cnpj = re.sub(r"\D", "", dados.pop("cnpj") or "") or None
            # Linha "MEI" sem CNPJ e sem nenhuma obrigação preenchida = rótulo de subseção, não empresa.
            # (Na planilha real ela traz "PARCELAMNETO" na coluna COD, que também é parte do rótulo.)
            if nome.upper() == "MEI" and cnpj is None and all(c.column in cadastrais for c in outros):
                rotulo = " ".join(filter(None, [nome] + [_texto(c.value) for c in outros]))
                self.ignoradas.append(f"{onde} \"{rotulo}\": rótulo de subseção, não é empresa")
                continue
            chave = ("cnpj", cnpj) if cnpj else ("nome", nome)
            if chave in vistas_na_aba:
                self.ignoradas.append(f"{onde} \"{nome}\": empresa repetida na mesma aba (mantida a 1ª linha)")
                continue
            vistas_na_aba.add(chave)
            # Valor numa coluna sem cabeçalho: não dá para saber a obrigação; registra para conferência
            for celula in outros:
                if celula.column not in textos:
                    self.ignoradas.append(f"{nome_aba}!{celula.coordinate} (coluna sem cabeçalho, "
                                          f"linha de \"{nome}\"): {celula.value!r}")

            empresa = self.empresa(nome, cnpj, regime)
            for campo, valor in dados.items():
                if valor is not None:  # campo vazio na aba mais recente não apaga o que já se sabia
                    setattr(empresa, campo, valor)
            # Comentários nas células cadastrais vão para a observação da empresa (sem repetir)
            for celula in [linha[0]] + [linha[col - 1] for col in cadastrais]:
                comentario = _comentario(celula)
                if comentario and comentario not in (empresa.observacao or ""):
                    empresa.observacao = "\n".join(filter(None, [empresa.observacao, comentario]))
            self.session.flush()  # garante empresa.id
            self.empresas_vistas.add(empresa.id)

            carteira = self.carteira.get((empresa.id, competencia))
            if carteira is None:
                carteira = Carteira(empresa_id=empresa.id, competencia=competencia)
                self.session.add(carteira)
                self.carteira[(empresa.id, competencia)] = carteira
            carteira.regime, carteira.nome_no_mes, carteira.ordem = regime, nome, linha[0].row
            self.registros.append({"aba": nome_aba, "tipo": _coluna_resumo(regime)})

            for col, tipo in obrigacoes.items():
                self.importar_celula(nome_aba, competencia, empresa, tipo, linha[col - 1])

    def importar_celula(self, nome_aba, competencia, empresa, tipo, celula) -> None:
        conteudo = interpretar_celula(celula.value, celula.is_date)
        comentario = _comentario(celula)
        if conteudo is None and comentario is None:
            return  # célula vazia: não cria lançamento
        if conteudo is None:  # vazia, mas com comentário: pendente com a observação
            conteudo = ConteudoCelula(Situacao.PENDENTE, None, None, None, None, None, "")
        observacao = "\n".join(filter(None, [conteudo.observacao, comentario])) or None
        self.session.add(Atividade(
            empresa_id=empresa.id, competencia=competencia, tipo_obrigacao_id=tipo.id,
            situacao=conteudo.situacao, data_conclusao=conteudo.data_conclusao, valor=conteudo.valor,
            data_envio=conteudo.data_envio, canal=conteudo.canal, observacao=observacao,
            texto_original=conteudo.texto_original or None, responsavel_id=self.autor.id,
            origem=Origem.IMPORTACAO, origem_celula=f"{nome_aba}!{celula.coordinate}",
            criado_por=self.autor.id, atualizado_por=self.autor.id))
        self.registros.append({"aba": nome_aba, "tipo": "atividades"})


def _coluna_resumo(regime: Regime) -> str:
    return "presumido_real" if regime == Regime.PRESUMIDO_REAL else "simples"


def importar(session: Session, caminho: Path, recriar: bool = False) -> ResumoImportacao:
    """Importa a planilha inteira numa única transação e devolve o resumo."""
    if ja_importado(session) and not recriar:
        raise JaImportadoError("O banco já tem dados importados. Use --recriar para importar de novo.")
    autor = session.scalars(select(Usuario).where(Usuario.login == "importacao")).first()
    if autor is None:
        raise RuntimeError("Usuário 'importacao' não existe. Rode: python -m scripts.criar_usuarios")

    # Reimportação: apaga só as atividades importadas. Lançamentos manuais ficam; empresas, tipos e
    # carteira são reaproveitados (casados de novo pela mesma chave), então os manuais continuam
    # apontando para eles.
    if recriar:
        session.execute(delete(Atividade).where(Atividade.origem == Origem.IMPORTACAO))

    try:
        planilha = _abrir(caminho)
    except Exception as erro:  # não é um .xlsx de verdade (zip quebrado, outro formato...)
        raise PlanilhaForaDoModeloError("O arquivo não é uma planilha .xlsx válida.") from erro
    competencias = {}
    for aba in planilha.worksheets:
        casamento = ABA_COMPETENCIA.match(aba.title)
        if casamento:
            competencias[aba.title] = date(int(casamento.group(2)), int(casamento.group(1)), 1)
    importacao = _Importacao(session, autor)
    # Da aba mais antiga para a mais recente: assim os dados cadastrais finais são os mais recentes
    for nome_aba, competencia in sorted(competencias.items(), key=lambda item: item[1]):
        importacao.importar_aba(planilha[nome_aba], competencia)
    if not importacao.registros:  # nenhuma aba MM-AAAA com bloco "EMPRESA": nada foi importado
        session.rollback()
        raise PlanilhaForaDoModeloError(
            "A planilha não está no modelo de referência: não encontrei abas com nome MM-AAAA (ex.: 10-2025) "
            "com blocos de empresas começando por \"EMPRESA\" na coluna A.")
    session.commit()

    # Resumo por aba com Pandas: conta carteira (por regime) e atividades de cada aba
    tabela = pd.DataFrame(importacao.registros, columns=["aba", "tipo"])
    contagem = (pd.crosstab(tabela["aba"], tabela["tipo"])
                .reindex(index=list(sorted(competencias, key=competencias.get)),
                         columns=["presumido_real", "simples", "atividades"], fill_value=0))
    por_aba = {aba: {k: int(v) for k, v in linha.items()} for aba, linha in contagem.iterrows()}
    return ResumoImportacao(
        empresas=len(importacao.empresas_vistas),
        carteira=int(contagem[["presumido_real", "simples"]].to_numpy().sum()),
        atividades=int(contagem["atividades"].sum()),
        por_aba=por_aba,
        ignoradas=importacao.ignoradas,
    )
