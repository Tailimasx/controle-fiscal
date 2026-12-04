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
- `app/main.py`: aplicação FastAPI (sessão por cookie, 12 h), com `GET /saude` e os routers da API. No início, encadeia o sinal de parada do uvicorn para encerrar os fluxos SSE (senão o `--reload` trava esperando as conexões) e agenda a limpeza das presenças expiradas.
- `app/routers/eventos.py`: `GET /api/eventos` (SSE: `retry: 3000`, `event: mudanca`, `event: ping` nomeado a cada 15 s, que atualiza o "Atualizado às") e `/api/presenca` (POST entrar/renovar, DELETE ou POST `/{aba_id}/sair` via `sendBeacon`, GET por competência). Os eventos levam `por_id`.
- `app/deps.py`: `usuario_atual` (401 sem sessão) e `usuario_pagina` (páginas: 303 para `/login?volta=<rota>`). `app/schemas.py`: entradas validadas (Pydantic), `FiltroAtividades`, `validar_edicao`.
- `app/routers/`: `auth` (login/logout/me e `GET /api/usuarios`: ativos, sem o técnico `importacao`), `empresas`, `atividades`, `tipos`, `competencias` (competências, carteira, matriz) e `edicao` (tradução dos erros de concorrência em 404/409).
- `app/services/consultas.py`: consulta de atividades com filtros e situação exibida (ATRASADO calculado no banco) e `montar_matriz` (usada pela tela e pela exportação). `app/services/eventos.py`: `broadcaster` (uma fila por conexão SSE, até 100 eventos; fila cheia derruba a conexão, que reconecta e recarrega). `app/services/presenca.py`: aviso "em uso" por célula, em memória (renovação 20 s, expira em 60 s).
- `app/services/exportador.py` e `app/routers/exportacao.py`: `GET /api/exportar/lancamentos?formato=xlsx|csv&<filtros>` e `GET /api/exportar/matriz?competencia=&regime=`, `GET /api/exportar/completa` (um `.xlsx` com uma aba `MM-AAAA` por competência, blocos Presumido/Real e Simples) (Pandas/openpyxl).
- `app/routers/paginas.py`: páginas HTML (Jinja2): `/login`, `/` → `/controle`, e as telas do menu (`MENU`).
- `app/templates/`: `base.html` (barra superior com logo Omni e `#indicador-conexao`, menu lateral, área de trabalho), `login.html` e uma página por tela. `controle.html` + `app/static/js/controle.js`: tela principal (matriz com filtros na URL, abrir competência, painel lateral de lançamento com salvar só o que mudou, conflito, nova atividade e exclusão; `window.controle.recarregarMatriz()` é o ponto de atualização para o tempo real).
- `app/static/css/app.css`: identidade visual Omni (cores só em variáveis `--cor-*` no topo). `app/static/js/api.js`: `api(metodo, url, corpo)` (401 → login guardando formulários `data-preservar`; 409 objeto → `{conflito}`; 404/422 → toast em pt-BR; mensagens padrão em inglês do FastAPI/Pydantic viram pt-BR). `app/static/js/eventos.js` (todas as páginas): `EventSource`, indicador no topo (verde Conectado, amarelo Reconectando…, vermelho Sem conexão após 3 falhas, "Atualizado às"), despacha `mudanca` (com `proprio`) e `recarregar` em `window` (também na primeira conexão, se a tela já carregou: `avisarTelaCarregada()`). A presença não renova com a aba oculta e renova ao voltar a ela. O `controle.js` recarrega a matriz a cada mudança, destaca por 2 s a célula mudada por outra pessoa, mostra a faixa "Fulana alterou/excluiu este lançamento às hh:mm" sem apagar o que foi digitado, e as iniciais de quem está em cada célula. `app/static/js/ui.js`: `toast`, `formatarMoeda`, `lerMoeda`, `formatarData`, `chipSituacao`, `abrirPainelLateral`, `mostrarConflito`.
- `app/models.py`: tabelas (usuarios, empresas, carteira, tipos_obrigacao, atividades) e enums.
- `app/auth.py`: hash e verificação de senha (PBKDF2).
- `scripts/criar_banco.py`: cria o banco e as tabelas (`python -m scripts.criar_banco`).
- `scripts/criar_usuarios.py`: cria fiscal1..fiscal4 e o usuário técnico `importacao` (`python -m scripts.criar_usuarios`); `fiscal1` é o administrador (`usuarios.admin`). `criar_banco` também aplica o `ALTER TABLE ... ADD COLUMN IF NOT EXISTS admin` em bancos existentes (sem ferramenta de migração).
- `app/services/situacao.py`: situação exibida (ATRASADO) e vencimento.
- `app/services/importador.py`: leitura da planilha de referência (openpyxl) e gravação no banco; resumo por aba com Pandas.
- `app/routers/importacao.py`: caminho normal de importação: `POST /api/importar` (upload `.xlsx` até 20 MB, só admin: 403; já importada: 409; fora do modelo: 422; grava `docs/ultima_importacao.md` e publica o evento `importacao`) e `GET /api/importacao` (`ja_importada` + resumo). Tela `importar.html` + `importar.js`.
- `scripts/importar_planilha.py`: uso de desenvolvimento: `python -m scripts.importar_planilha "<arquivo.xlsx>" [--recriar]` (única forma de recriar a base); usa as mesmas funções do importador.
- `tests/conftest.py`: fixtures `db` e `client` (banco `controle_fiscal_test`).
- `tests/fixtures.py`: gera uma planilha mínima para os testes do importador.
- `tests/test_importador.py`: testes do importador (células, carteira, regime, comentários, reimportação). `tests/test_importacao_web.py`: upload (403, 409, 422, importação feliz, evento).
- `tests/test_saude.py`: teste do `/saude`.
- `tests/test_exportacao.py`: testes da exportação (texto das células, xlsx, CSV, matriz).
- `tests/test_paginas.py`: páginas sem login redirecionam; com login abrem com o layout.
- `tests/test_api.py`: testes da API (login, atividades, conflito 409, filtros, carteira, matriz).
- `tests/test_eventos.py`: broadcaster, fluxo SSE, `/api/eventos` e presença.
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
- Telas de lançamentos, empresas, obrigações e painel (Task 7c-2): `lancamentos.html/js` (filtros na URL, ordenação, 50 por página, exportar com os filtros, edição no painel lateral), `empresas.html/js` (cadastro com máscara de CNPJ, inativar/reativar, excluir, lançamentos da empresa com link ao controle), `obrigacoes.html/js` (dia de vencimento e ativa, salvar por linha), `painel.html/js` (cartões por situação e tabela por responsável; `GET /api/painel?competencia=&regime=`, agregado no banco com a mesma regra do ATRASADO). Código compartilhado: `_form_lancamento.html` (formulário), `lancamento.js` (formulário e exclusão do lançamento), `edicao.js` (salvar só o que mudou, mescla e conflito, para lançamento e empresa), `atualizacao.js` (recarrega a lista com os eventos, debounce de 150 ms). Os itens de atividade da API ganharam `empresa_cnpj` e `regime`.
- Tempo real (Task 8): SSE, indicador de conexão, destaque das mudanças e aviso "em uso" por célula.
- Importação pela tela (Task 7c-1, só admin) e botão "Exportar planilha completa".
- Exportação: lançamentos filtrados (xlsx ou CSV) e matriz mensal e planilha completa (xlsx, texto das células como na planilha original).

## Atualização 04/12 (publicação e entrega)

- Controle mensal: "Incluir empresa no mês" e "Retirar" (409 se houver lançamento).
- `scripts/teste_simultaneo.py` (4 usuários), `docs/publicacao.md` (rede local e Render + Neon), `iniciar.bat`.
- `config.py` aceita o endereço `postgresql://` do Neon; `db.py` com `pool_pre_ping`.
- Revisão final feita; publicado em https://controle-fiscal-2hw3.onrender.com (Render + Neon), planilha importada.
- Testes: 123 automatizados aprovados; teste de 4 usuários aprovado local e no site (`docs/teste_simultaneo.md`); roteiro de QA (16 testes) aprovado.
- Documentos finais (apresentação e documentação técnica) gerados fora do repositório.

## Melhorias em aberto

- Formatação visual (cores e títulos) da planilha completa exportada.
- Layout no celular; aviso de conflito na tela Obrigações.
- Gestão de usuários, permissões detalhadas, auditoria, migrações (Alembic).
