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
- `app/main.py`: aplicação FastAPI (sessão por cookie, 12 h), com `GET /saude` e os routers da API.
- `app/deps.py`: `usuario_atual` (401 sem sessão) e `usuario_pagina` (páginas: 303 para `/login?volta=<rota>`). `app/schemas.py`: entradas validadas (Pydantic), `FiltroAtividades`, `validar_edicao`.
- `app/routers/`: `auth` (login/logout/me e `GET /api/usuarios`: ativos, sem o técnico `importacao`), `empresas`, `atividades`, `tipos`, `competencias` (competências, carteira, matriz) e `edicao` (tradução dos erros de concorrência em 404/409).
- `app/services/consultas.py`: consulta de atividades com filtros e situação exibida (ATRASADO calculado no banco) e `montar_matriz` (usada pela tela e pela exportação). `app/services/eventos.py`: `broadcaster` (filas em memória; o SSE vem depois).
- `app/services/exportador.py` e `app/routers/exportacao.py`: `GET /api/exportar/lancamentos?formato=xlsx|csv&<filtros>` e `GET /api/exportar/matriz?competencia=&regime=` (Pandas).
- `app/routers/paginas.py`: páginas HTML (Jinja2): `/login`, `/` → `/controle`, e as telas do menu (`MENU`).
- `app/templates/`: `base.html` (barra superior com logo Omni e `#indicador-conexao`, menu lateral, área de trabalho), `login.html` e uma página por tela. `controle.html` + `app/static/js/controle.js`: tela principal (matriz com filtros na URL, abrir competência, painel lateral de lançamento com salvar só o que mudou, conflito, nova atividade e exclusão; `window.controle.recarregarMatriz()` é o ponto de atualização para o tempo real).
- `app/static/css/app.css`: identidade visual Omni (cores só em variáveis `--cor-*` no topo). `app/static/js/api.js`: `api(metodo, url, corpo)` (401 → login guardando formulários `data-preservar`; 409 objeto → `{conflito}`; 404/422 → toast em pt-BR; mensagens padrão em inglês do FastAPI/Pydantic viram pt-BR). `app/static/js/ui.js`: `toast`, `formatarMoeda`, `lerMoeda`, `formatarData`, `chipSituacao`, `abrirPainelLateral`, `mostrarConflito`.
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
- `tests/test_exportacao.py`: testes da exportação (texto das células, xlsx, CSV, matriz).
- `tests/test_paginas.py`: páginas sem login redirecionam; com login abrem com o layout.
- `tests/test_api.py`: testes da API (login, atividades, conflito 409, filtros, carteira, matriz).
- `tests/test_modelos.py`, `tests/test_auth.py`: testes dos modelos, usuários e senhas.
- `docs/decisoes.md`: registro de decisões técnicas.

## Funcionalidades concluídas

- Ambiente (venv, dependências), conexão com o PostgreSQL e rota `GET /saude`.
- Modelos do banco, criação do banco/tabelas e usuários de demonstração (senha padrão `fiscal123`).
- Importação da planilha de referência: 14 competências, 131 empresas, 1056 linhas de carteira, 6105 atividades.
- Proteção contra edição simultânea: mescla por campo, conflito só quando duas pessoas mudam o mesmo campo (serviço `app/services/concorrencia.py`; a API vem depois).
- API REST: login por sessão, empresas, tipos, atividades (com 409/404 de conflito), competências (abrir mês idempotente), carteira e matriz mensal. Eventos são publicados após cada gravação (SSE na Task 8).
- Interface inicial (Task 7a): login, layout com menu e barra superior, páginas vazias, CSS e JS compartilhados.
- Tela principal Controle mensal (Task 7b).
- Exportação: lançamentos filtrados (xlsx ou CSV) e matriz mensal (xlsx, texto das células como na planilha original).

## Pendências

- Conteúdo das telas (7c: lançamentos, empresas, obrigações, importar, painel) e tempo real (SSE).
