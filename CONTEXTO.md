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
- `app/models.py`: tabelas (usuarios, empresas, carteira, tipos_obrigacao, atividades) e enums.
- `app/auth.py`: hash e verificação de senha (PBKDF2).
- `scripts/criar_banco.py`: cria o banco e as tabelas (`python -m scripts.criar_banco`).
- `scripts/criar_usuarios.py`: cria fiscal1..fiscal4 e o usuário técnico `importacao` (`python -m scripts.criar_usuarios`).
- `app/services/situacao.py`: situação exibida (ATRASADO) e vencimento.
- `app/services/importador.py`: leitura da planilha de referência (openpyxl) e gravação no banco; resumo por aba com Pandas.
- `scripts/importar_planilha.py`: `python -m scripts.importar_planilha "<arquivo.xlsx>" [--recriar]`; grava `docs/ultima_importacao.md`.
- `tests/conftest.py`: fixtures `db` e `client` (banco `controle_fiscal_test`).
- `tests/fixtures.py`: gera uma planilha mínima para os testes do importador.
- `tests/test_importador.py`: testes do importador (células, carteira, regime, comentários, reimportação).
- `tests/test_saude.py`: teste do `/saude`.
- `tests/test_modelos.py`, `tests/test_auth.py`: testes dos modelos, usuários e senhas.
- `docs/decisoes.md`: registro de decisões técnicas.

## Funcionalidades concluídas

- Ambiente (venv, dependências), conexão com o PostgreSQL e rota `GET /saude`.
- Modelos do banco, criação do banco/tabelas e usuários de demonstração (senha padrão `fiscal123`).
- Importação da planilha de referência: 14 competências, 131 empresas, 1056 linhas de carteira, 6105 atividades.
- Proteção contra edição simultânea: mescla por campo, conflito só quando duas pessoas mudam o mesmo campo (serviço `app/services/concorrencia.py`; a API vem depois).

## Pendências

- Login, carteira mensal, edição com controle de versão, tempo real (SSE), cores por status.
