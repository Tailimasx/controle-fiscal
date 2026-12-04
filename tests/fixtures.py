"""Gera uma planilha mínima, no mesmo formato da planilha de referência, para os testes do importador."""
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.comments import Comment

CABECALHO_PRESUMIDO = ["EMPRESA", "MUNI", "COD", "CNPJ", "Insc. Estadual", "Insc. Municipal",
                       "Escrita Fiscal", "ICMS NORMAL", "Sped Fiscal"]
CABECALHO_SIMPLES = ["EMPRESAS ", "COD", "INSC . ESTD", "PERFIL", "ANEXO", "CNPJ", "DMS", "DAS"]


def _linha(aba, numero: int, valores: list) -> None:
    for coluna, valor in enumerate(valores, start=1):
        if valor is not None:
            aba.cell(row=numero, column=coluna, value=valor)


def gerar_planilha(pasta: Path) -> Path:
    """Duas competências (10-2025 e 11-2025), cada uma com bloco Presumido (linha 1) e Simples (linha 6).

    Casos cobertos: comentário em célula vazia, empresa sem CNPJ, CNPJ que muda de regime
    (GAMA: Simples em 10-2025, Presumido em 11-2025), rótulo "MEI", linha sem nome com dado,
    valor em coluna sem cabeçalho e empresa repetida na mesma aba.
    """
    wb = Workbook()
    wb.remove(wb.active)

    # ----- 10-2025 -----
    aba = wb.create_sheet("10-2025")
    _linha(aba, 1, CABECALHO_PRESUMIDO)
    _linha(aba, 2, ["ALFA LTDA", "SBC", 10, "11.111.111/0001-11", "123", "456",
                    datetime(2025, 11, 4), 1725.39, "06/11/2025 email"])
    aba["G2"].number_format = "dd/mm/yyyy"
    _linha(aba, 3, ["BETA SA", "SP", 20, "22 222 222/0001 22", None, None, "S/MOVIMENTO"])
    # Comentário numa célula vazia: vira atividade PENDENTE com a observação
    aba["H3"].comment = Comment("OMNI:\nnota de serviço", "OMNI")
    _linha(aba, 6, CABECALHO_SIMPLES)
    _linha(aba, 7, ["GAMA ME", 30, None, "COMÉRCIO", "I", "33.333.333/0001-33", "NADA REC", 0])
    _linha(aba, 8, ["PADARIA  SEM CNPJ"])  # só o nome (com espaço duplo)
    _linha(aba, 9, ["   MEI", "PARCELAMNETO "])  # rótulo de subseção (como na planilha real): ignorado
    _linha(aba, 10, [None, "C"])  # dado solto, sem nome de empresa: ignorado e registrado

    # ----- 11-2025 -----
    aba = wb.create_sheet("11-2025")
    _linha(aba, 1, CABECALHO_PRESUMIDO)
    _linha(aba, 2, ["ALFA LTDA", "SBC", 10, "11.111.111/0001-11", "123", "456", None, 99.5])
    _linha(aba, 3, ["GAMA LTDA", "SP", 30, "33333333000133", None, None, "OK"])
    _linha(aba, 6, CABECALHO_SIMPLES)
    _linha(aba, 7, ["PADARIA SEM CNPJ"])
    aba["K7"] = 182874813  # valor numa coluna sem cabeçalho: registrado em "ignoradas"
    _linha(aba, 8, ["DELTA ME", 40, None, None, None, "44.444.444/0001-44", "17/11/2025 Whats"])
    _linha(aba, 9, ["DELTA ME", 40, None, None, None, "44.444.444/0001-44", "S/M"])  # repetida

    wb.create_sheet("Planilha2")["A1"] = "NÃO IMPORTAR"
    caminho = pasta / "planilha_teste.xlsx"
    wb.save(caminho)
    return caminho
