# Controle Fiscal Compartilhado

Aplicação web para a equipe acompanhar, em conjunto e em tempo real, as obrigações fiscais
de cada empresa, mês a mês. Feita com Python, FastAPI e PostgreSQL.

## Pré-requisitos

- Python 3.13 ou superior (desenvolvido com 3.15)
- PostgreSQL 18, com os bancos `controle_fiscal` e `controle_fiscal_test`

## Instalação

```powershell
py -3.15 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

Crie o banco (uma vez), pelo `psql` ou pgAdmin:

```sql
CREATE DATABASE controle_fiscal;
CREATE DATABASE controle_fiscal_test;
```

## Configuração (.env)

Copie `.env.example` para `.env` e troque `<senha>` pela senha do seu PostgreSQL.
O `.env` nunca vai para o Git.

## Como rodar

```powershell
.venv\Scripts\python -m uvicorn app.main:app --reload
```

Abra http://127.0.0.1:8000/saude. Deve responder `{"status":"ok","banco":"ok"}`.

## Importar a planilha

Normalmente, pela tela **Importar/Exportar**, com o usuário administrador (`fiscal1`): envie o `.xlsx` da
planilha de referência (até 20 MB). Só funciona com o banco ainda sem dados importados.

Para desenvolvimento (inclusive recriar a base), existe o comando:

```powershell
.venv\Scripts\python -m scripts.importar_planilha "<arquivo.xlsx>" [--recriar]
```

Bancos criados antes da coluna `usuarios.admin` precisam rodar `python -m scripts.criar_banco` e
`python -m scripts.criar_usuarios` (não apagam dados).

## Testes

```powershell
.venv\Scripts\python -m pytest
```

Os testes usam o banco `controle_fiscal_test`, nunca o banco real.
