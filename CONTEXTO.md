# Contexto do projeto

Resumo para retomar o trabalho em qualquer conversa. Atualizado ao fim de cada parte.

## Decisões aprovadas

- Stack: Python, Pandas, PostgreSQL, FastAPI e SQLAlchemy.
- Tempo real via SSE (Server-Sent Events).
- Conflitos de edição: versão por registro, com mescla por campo.
- Interface em HTML + JavaScript servida pelo próprio FastAPI (sem Node).
- Login simples.
- Cores por status, com dia de vencimento configurável (começa vazio, sem prazos inventados).
- "Carteira" mensal: empresa x mês.
- Importa apenas a planilha de referência (`TESTE DEV - CONTROLE FISCAL.xlsx`, fora do Git).
- Os commits são feitos pela usuária (pelo VS Code); a IA nunca commita nem dá push.

## Estrutura atual

- `app/config.py`: configurações lidas do `.env`.
- `app/db.py`: conexão com o PostgreSQL (`Base`, `engine`, `SessionLocal`, `get_db`).
- `app/main.py`: aplicação FastAPI, com `GET /saude`.
- `tests/conftest.py`: fixtures `db` e `client` (banco `controle_fiscal_test`).
- `tests/test_saude.py`: teste do `/saude`.
- `docs/decisoes.md`: registro de decisões técnicas.

## Funcionalidades concluídas

- Ambiente (venv, dependências), conexão com o PostgreSQL e rota `GET /saude`.

## Pendências

- Modelos do banco e importação da planilha.
- Login, carteira mensal, edição com controle de versão, tempo real (SSE), cores por status.
