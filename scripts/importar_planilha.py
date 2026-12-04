"""Importa a planilha de referência para o banco.

Uso: python -m scripts.importar_planilha "TESTE DEV - CONTROLE FISCAL.xlsx" [--recriar]
--recriar apaga só as atividades importadas antes (as lançadas à mão ficam) e importa de novo.
O resumo é impresso e gravado em docs/ultima_importacao.md.
"""
import argparse
import sys
from pathlib import Path

from app.db import SessionLocal
from app.services.importador import JaImportadoError, PlanilhaForaDoModeloError, gravar_resumo, importar


def main() -> int:
    parser = argparse.ArgumentParser(description="Importa a planilha de controle fiscal.")
    parser.add_argument("caminho", type=Path, help="arquivo .xlsx")
    parser.add_argument("--recriar", action="store_true", help="apaga as atividades importadas e importa de novo")
    args = parser.parse_args()

    if not args.caminho.exists():
        print(f"Arquivo não encontrado: {args.caminho}")
        return 1
    with SessionLocal() as sessao:
        try:
            resumo = importar(sessao, args.caminho, recriar=args.recriar)
        except (JaImportadoError, PlanilhaForaDoModeloError) as erro:
            print(erro)
            return 1

    print(gravar_resumo(resumo))
    print("Resumo gravado em docs/ultima_importacao.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
