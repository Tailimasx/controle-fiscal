# Controle Fiscal Compartilhado — Plano de Implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Sistema web em que 4 pessoas do setor fiscal lançam, ao mesmo tempo e sem sobrescrever umas às outras, o controle mensal de obrigações por empresa que hoje vive em planilhas individuais.

**Architecture:** FastAPI serve API JSON e páginas Jinja2 + JS puro (sem Node). PostgreSQL via SQLAlchemy 2 guarda empresas, carteira mensal, tipos de obrigação e atividades com `version` para mescla por campo. Um broadcaster em memória envia eventos por SSE às telas abertas.

**Tech Stack:** Python 3.15 (fallback 3.13), FastAPI, Uvicorn, SQLAlchemy 2, psycopg 3, Pandas, openpyxl, Jinja2, pydantic-settings, itsdangerous, httpx, pytest.

**Spec:** `docs/superpowers/specs/2026-12-03-controle-fiscal-design.md`

## Global Constraints

- Tudo dentro de `C:\Users\conta\Desktop\testedev`. Node.js não é usado.
- **Nunca rodar `git commit` nem `git push`.** Cada passo "Commit" = parar, avisar a usuária que a parte está testada e sugerir a mensagem; ela commita pelo VS Code. Nas 2 primeiras vezes, guiar o passo a passo no painel Controle do Código-Fonte. **Um commit por tarefa (12 no total)**, sempre depois da revisão da tarefa; ao parar, listar os arquivos alterados e o que cada um faz.
- Não versionar: `*.xlsx`, `.env`, `docs/ultima_importacao.md`, `.venv/`, dumps.
- Senha do PostgreSQL só em `.env` (`DATABASE_URL=postgresql+psycopg://postgres:<senha>@localhost:5432/controle_fiscal`). Banco de testes: `controle_fiscal_test`.
- Não inventar dados da planilha; não inventar prazos (`dia_vencimento` nasce nulo).
- Cores (identidade da Omni Assessoria Contábil, pedido da usuária): azul-marinho `#16265F` (topo/menu), azul médio `#1F4EA0` (botões/seleção), azul claro `#3E8FD4` (destaques), texto `#161B26`, branco gelo `#F4F6F8` (fundo), cinza claro `#DDE2E8`; status: verde `#2E9E5B` concluído, amarelo `#E3B341` pendente/aguardando, vermelho `#D64545` atrasado/erro, cinza `#9AA5B1` sem movimento. Logo: `app/static/img/logo-omni-branca.svg` (versão branca, fundo escuro) baixada de omnicontabilidade.xyz/assets/.
- Comentários úteis no código nas partes não óbvias (importação, concorrência, SSE). Sem código desnecessário.
- Manter `CONTEXTO.md` atualizado ao fim de cada parte (decisões aprovadas, estrutura, concluído, pendências). Atualizar o Google Doc "Controle Fiscal Compartilhado – Manual do Sistema" (id `1KwhBZJ8AGc5HNRfx-_zEjDysRt4feNTg1G0Uhc2RVjQ`) em estilo manual ao fim de cada parte.
- Rodar comandos com o Python do venv: `.venv\Scripts\python -m pytest …`.

## Review Focus

1. **Exclusão × edição simultâneas:** quem edita um lançamento que outro acabou de excluir recebe 404 com mensagem "Este lançamento foi excluído por Fulana" — não 500. (Task 5)
2. **Valor digitado no formato brasileiro** (`"1.234,56"`, `"4250"`, `"0,5"`) é aceito pela API e gravado como `Decimal("1234.56")`; texto inválido → 422 com mensagem em português. (Task 5)
3. **Competência sem carteira** (ex.: 12/2026 antes de "Abrir competência"): a matriz responde vazia com `aberta: false`, não erro. (Task 5)
4. **Sessão expirada no meio da edição:** a API responde 401 JSON; a tela leva ao login sem perder o formulário em `sessionStorage`. (Tasks 5 e 7)
5. **Ruído de float do Excel** (`9119.700000000001`) e texto com espaços/maiúsculas (`" 17/11/2025 Whats "`) são normalizados na importação. (Task 3)

---

## PARTE 0 — Ambiente e estrutura

### Task 0: Ambiente, conexão e esqueleto

**Files:**
- Create: `requirements.txt`, `.gitignore`, `.env.example`, `.env`, `README.md`, `CONTEXTO.md`, `docs/decisoes.md`
- Create: `app/__init__.py`, `app/config.py`, `app/db.py`, `app/main.py`
- Create: `tests/__init__.py`, `tests/conftest.py`, `tests/test_saude.py`

**Interfaces:**
- Produces: `app.config.settings` (`database_url: str`, `test_database_url: str`, `secret_key: str`, `senha_demo: str`); `app.db.Base` (DeclarativeBase), `app.db.engine`, `app.db.SessionLocal`, `app.db.get_db() -> Iterator[Session]`; `app.main.app` (FastAPI) com `GET /saude`; fixture pytest `db` (Session no banco de teste, tabelas recriadas por sessão de teste e `TRUNCATE … RESTART IDENTITY CASCADE` entre testes) e `client` (TestClient com `get_db` sobrescrito).

- [ ] **Step 1: Criar o venv e instalar dependências**

`py -3.15 -m venv .venv` e `.venv\Scripts\python -m pip install -r requirements.txt` com: `fastapi`, `uvicorn[standard]`, `sqlalchemy>=2.0`, `psycopg[binary]`, `pandas`, `openpyxl`, `jinja2`, `python-multipart`, `itsdangerous`, `pydantic-settings`, `httpx`, `pytest`. Se algum pacote falhar por falta de wheel para 3.15: `py install 3.13`, apagar `.venv`, recriar com `py -3.13`. Registrar a versão usada em `docs/decisoes.md`.

- [ ] **Step 2: Confirmar acesso ao PostgreSQL**

Run: `& "C:\Program Files\PostgreSQL\18\bin\psql.exe" -U postgres -h localhost -c "select version();"` (senha via `$env:PGPASSWORD`). Expected: versão 18. Criar os bancos `controle_fiscal` e `controle_fiscal_test` se não existirem.

- [ ] **Step 3: Escrever o teste que falha**

```python
def test_saude_responde_com_banco(client):
    r = client.get("/saude")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "banco": "ok"}
```

- [ ] **Step 4: Rodar e ver falhar** — `.venv\Scripts\python -m pytest tests/test_saude.py -v` → FAIL (módulo `app.main` inexistente).

- [ ] **Step 5: Implementar config, db, main**

`/saude` executa `SELECT 1`; em erro responde 503 `{"status": "erro", "banco": "<mensagem>"}`. `.env.example` com as chaves sem a senha real. `.gitignore` com os itens das Global Constraints + `__pycache__/`, `.pytest_cache/`.

- [ ] **Step 6: Rodar e ver passar** — mesmo comando → PASS. Subir `.venv\Scripts\python -m uvicorn app.main:app --reload` e abrir `http://127.0.0.1:8000/saude`.

- [ ] **Step 7: README e CONTEXTO iniciais**

README: o que é, pré-requisitos (Python, PostgreSQL 18), instalação, `.env`, como rodar. CONTEXTO.md: seções Decisões aprovadas / Estrutura / Concluído / Pendências, preenchidas com o estado atual.

- [ ] **Step 8: Preparar o Git (sem commit)**

`git init -b main` e `git remote add origin https://github.com/Tailimasx/controle-fiscal.git`. Conferir com `git status` que `.env` e o `.xlsx` não aparecem.

- [ ] **Step 9: Commit (usuária)** — guiar o primeiro commit + "Publicar Branch"/push pelo VS Code. Mensagem sugerida: `chore: estrutura inicial, ambiente e conexão com PostgreSQL`.

---

## PARTE 1 — Banco de dados e importação

### Task 1: Modelos, criação do banco e usuários

**Files:**
- Create: `app/models.py`, `app/auth.py`, `scripts/__init__.py`, `scripts/criar_banco.py`, `scripts/criar_usuarios.py`
- Test: `tests/test_modelos.py`, `tests/test_auth.py`

**Interfaces:**
- Consumes: `app.db.Base`, `SessionLocal`.
- Produces:
  - Enums (`str, Enum`): `Regime{PRESUMIDO_REAL, SIMPLES}`, `Situacao{CONCLUIDO, SEM_MOVIMENTO, PENDENTE, AGUARDANDO_CLIENTE}`, `Canal{EMAIL, WHATSAPP, EMAIL_WHATSAPP, OUTRO}`, `Origem{IMPORTACAO, MANUAL}`.
  - Modelos com os campos exatos da spec 5.1: `Usuario`, `Empresa`, `Carteira` (UniqueConstraint `empresa_id, competencia`), `TipoObrigacao` (UniqueConstraint `nome, regime`), `Atividade` (com `origem_celula: str | None`). `Empresa` e `Atividade` usam `version: int` (default 1) — o incremento é manual no serviço de concorrência, **não** `version_id_col` (precisamos comparar campo a campo antes de gravar).
  - `app.auth.hash_senha(senha: str) -> str` (PBKDF2-SHA256, 200 000 iterações, salt aleatório, formato `pbkdf2$<iter>$<salt_hex>$<hash_hex>`); `verificar_senha(senha: str, hash: str) -> bool` (comparação com `hmac.compare_digest`).
  - `scripts.criar_banco.criar_banco(url: str) -> None` (cria o database se faltar, depois `create_all`).
  - `scripts.criar_usuarios.criar_usuarios(session) -> None`: `fiscal1`…`fiscal4` ("Fiscal 1"…), senha `settings.senha_demo` (default `fiscal123`), e usuário técnico `importacao` ("Importação", `ativo=False`, não loga). Idempotente.

- [ ] **Step 1: Testes que falham**

```python
def test_carteira_unica_por_empresa_e_competencia(db): ...  # 2ª inserção igual → IntegrityError
def test_empresa_aceita_varias_atividades_mesma_competencia_e_tipo(db): ...  # 2 atividades iguais gravam
def test_hash_e_verificacao(): assert verificar_senha("x", hash_senha("x")) and not verificar_senha("y", hash_senha("x"))
def test_criar_usuarios_idempotente(db): criar_usuarios(db); criar_usuarios(db); assert db.query(Usuario).count() == 5
```

- [ ] **Step 2: Rodar e ver falhar** — `pytest tests/test_modelos.py tests/test_auth.py -v` → FAIL.
- [ ] **Step 3: Implementar** modelos, auth, scripts (`python -m scripts.criar_banco` e `python -m scripts.criar_usuarios` executáveis).
- [ ] **Step 4: Rodar e ver passar** → PASS. Rodar os dois scripts no banco real; conferir tabelas com `psql \dt`.
- [ ] **Step 5: Commit (usuária, 2ª vez guiada).** Mensagem: `feat: modelo de dados, criação do banco e usuários de demonstração`.

### Task 2: Situação exibida e vencimento

**Files:**
- Create: `app/services/__init__.py`, `app/services/situacao.py`
- Test: `tests/test_situacao.py`

**Interfaces:**
- Produces: `vencimento(competencia: date, dia: int) -> date` (mês seguinte à competência; dia maior que o mês → último dia); `situacao_exibida(situacao: Situacao, dia_vencimento: int | None, competencia: date, hoje: date) -> str` retornando `"CONCLUIDO" | "SEM_MOVIMENTO" | "PENDENTE" | "AGUARDANDO_CLIENTE" | "ATRASADO"`.

- [ ] **Step 1: Testes que falham**

```python
assert vencimento(date(2026,11,1), 20) == date(2026,12,20)
assert vencimento(date(2026,1,1), 31) == date(2026,2,28)
assert situacao_exibida(Situacao.PENDENTE, None, date(2025,10,1), date(2026,12,3)) == "PENDENTE"   # sem prazo nunca atrasa
assert situacao_exibida(Situacao.PENDENTE, 20, date(2026,11,1), date(2026,12,21)) == "ATRASADO"
assert situacao_exibida(Situacao.PENDENTE, 20, date(2026,11,1), date(2026,12,20)) == "PENDENTE"
assert situacao_exibida(Situacao.AGUARDANDO_CLIENTE, 20, date(2026,11,1), date(2026,12,21)) == "ATRASADO"
assert situacao_exibida(Situacao.CONCLUIDO, 20, date(2026,11,1), date(2027,1,1)) == "CONCLUIDO"
```

- [ ] **Step 2–4:** falhar → implementar → passar (`pytest tests/test_situacao.py -v`).
- [ ] **Step 5: Commit (usuária).** Mensagem: `feat: regra de situação e atraso por dia de vencimento`.

### Task 3: Importador da planilha de referência

**Files:**
- Create: `app/services/importador.py`, `scripts/importar_planilha.py`
- Test: `tests/test_importador.py`, `tests/fixtures.py` (gera um .xlsx mínimo com openpyxl em `tmp_path`)

**Interfaces:**
- Consumes: modelos da Task 1.
- Produces:
  - `@dataclass ConteudoCelula(situacao: Situacao, data_conclusao: date|None, valor: Decimal|None, data_envio: date|None, canal: Canal|None, observacao: str|None, texto_original: str)`
  - `interpretar_celula(valor: object, formato_data: bool) -> ConteudoCelula | None` (None = célula vazia).
  - `@dataclass ResumoImportacao(empresas: int, carteira: int, atividades: int, por_aba: dict[str, dict[str,int]], ignoradas: list[str])` com `.como_markdown() -> str`.
  - `importar(session, caminho: Path, recriar: bool = False) -> ResumoImportacao`; levanta `JaImportadoError` se já houver dados de origem IMPORTACAO e `recriar=False`.
  - CLI: `python -m scripts.importar_planilha "<caminho>" [--recriar]` imprime o resumo e grava `docs/ultima_importacao.md`.

Regras (spec seção 3 — copiar a tabela de mapeamento): leitura com **openpyxl** (`load_workbook(data_only=True)`; Pandas não expõe formato de célula nem comentários) — Pandas é usado no resumo por aba e na exportação. Abas cujo nome casa `^\d{2}-\d{4}$` = competência; `Planilha2` ignorada. Cabeçalho de bloco = célula da coluna A que começa com "EMPRESA"; bloco Presumido/Real se o cabeçalho tem coluna "MUNI", senão Simples. Mapeamento de colunas pelo texto do cabeçalho (`strip()`, maiúsculas, espaços colapsados), não pela letra. Data vs. número: `cell.is_date`. Canal: regex `^(\d{2}/\d{2}/\d{4})\s+(email|whats)(?:\s*/\s*(email|whats))?$` (case-insensitive, após `strip`) → `EMAIL`, `WHATSAPP` ou `EMAIL_WHATSAPP`. Valores: `Decimal(str(round(v, 2)))`. Empresa casada por CNPJ (só dígitos) ou, sem CNPJ, por nome com espaços colapsados; `razao_social`/`regime_atual` = da aba mais recente. Linha com nome "MEI" sem CNPJ nem outros campos → ignorada e listada em `ignoradas`. Mesma empresa repetida na mesma aba → mantém a primeira, lista a repetição em `ignoradas`. Comentários: em célula de obrigação → `observacao` `"[Autor] texto"` (célula vazia + comentário → atividade PENDENTE); em célula cadastral → `observacao` da empresa; comentário da célula de cabeçalho → ignorado. Tipos de obrigação criados a partir dos cabeçalhos, `ordem` = posição da coluna. `origem_celula` = `"<aba>!<coord>"`. Responsável/autor = usuário `importacao`.

- [ ] **Step 1: Testes que falham (unidade)**

```python
assert interpretar_celula(None, False) is None
assert interpretar_celula("S/MOVIMENTO", False).situacao == Situacao.SEM_MOVIMENTO
assert interpretar_celula("S/M", False).situacao == Situacao.SEM_MOVIMENTO
assert interpretar_celula("NADA REC", False).situacao == Situacao.AGUARDANDO_CLIENTE
c = interpretar_celula(" 17/11/2025 Whats ", False); assert (c.data_envio, c.canal, c.situacao) == (date(2025,11,17), Canal.WHATSAPP, Situacao.CONCLUIDO)
assert interpretar_celula("13/11/2025 whats/email", False).canal == Canal.EMAIL_WHATSAPP
assert interpretar_celula(9119.700000000001, False).valor == Decimal("9119.70")
assert interpretar_celula(0, False).valor == Decimal("0")
assert interpretar_celula(datetime(2025,11,4), True).data_conclusao == date(2025,11,4)
assert interpretar_celula("JÁ PAGO", False).situacao == Situacao.CONCLUIDO
c = interpretar_celula("VER COM CLIENTE", False); assert c.situacao == Situacao.PENDENTE and c.observacao == "VER COM CLIENTE"
```

- [ ] **Step 2: Testes que falham (integração com planilha mínima gerada)** — 2 abas (`10-2025`, `11-2025`), cada uma com bloco Presumido (linha 1) e Simples (linha 6), 1 comentário, 1 empresa sem CNPJ, 1 CNPJ que troca de regime entre as abas:
  - `test_importa_carteira_por_competencia`: carteira de cada aba = linhas de empresa da aba.
  - `test_cnpj_troca_regime`: 1 `Empresa`, 2 `Carteira` com regimes diferentes.
  - `test_comentario_vira_observacao`: `"[OMNI] nota de serviço"`.
  - `test_reimportar_sem_recriar_recusa` → `JaImportadoError`.
  - `test_recriar_preserva_manual`: cria 1 atividade MANUAL, `importar(..., recriar=True)` → atividade manual continua; contagem de importadas igual à 1ª importação.

- [ ] **Step 3: Rodar e ver falhar** — `pytest tests/test_importador.py -v`.
- [ ] **Step 4: Implementar** `importador.py` e o CLI.
- [ ] **Step 5: Rodar e ver passar.**
- [ ] **Step 6: Importar a planilha real e conferir**

Run: `.venv\Scripts\python -m scripts.importar_planilha "TESTE DEV - CONTROLE FISCAL.xlsx"`. Expected: 14 competências; por aba, carteira Presumido/Simples = `25/35, 27/37, 26/39, 30/47, 30/51, 24/53, 23/52, 23/52, 23/49, 22/50, 22/56, 23/63, 23/64, 23/65` menos as linhas listadas em `ignoradas` (diferença explicada linha a linha); ~123 empresas com CNPJ + ~8 sem CNPJ. Conferir 3 células por amostragem no banco: `10-2025!P5` (data_envio 06/11/2025, EMAIL), `10-2025!O5` (valor 1725.39), `10-2025!G3` (SEM_MOVIMENTO).

- [ ] **Step 7: Atualizar CONTEXTO.md, docs/decisoes.md (openpyxl × Pandas, carteira mensal, chave de empresa) e o Google Doc.**
- [ ] **Step 8: Commit (usuária).** Mensagem: `feat: importação da planilha de referência`.

---

## PARTE 2 — API

### Task 4: Serviço de concorrência (mescla por campo)

**Files:**
- Create: `app/services/concorrencia.py`
- Test: `tests/test_concorrencia.py`

**Interfaces:**
- Produces:
  - `class ConflitoEdicao(Exception)`: `atual: dict`, `campos: list[str]`, `atualizado_por: str`, `atualizado_em: datetime`.
  - `class RegistroExcluido(Exception)`: `id: int`.
  - `@dataclass ResultadoEdicao(registro: Base, mesclados: list[str])`.
  - `aplicar_edicao(session, modelo: type[Empresa|Atividade], id: int, version: int, alteracoes: dict[str, tuple[Any, Any]], usuario_id: int) -> ResultadoEdicao` — `alteracoes[campo] = (valor_original_visto, valor_novo)`.
  - `excluir_com_versao(session, modelo, id: int, version: int, usuario_id: int) -> dict` (retorna snapshot do excluído).
  - `CAMPOS_EDITAVEIS: dict[type, set[str]]` — campo fora da lista → `ValueError`.

Algoritmo (comentar no código):

```
registro = SELECT ... WHERE id = :id FOR UPDATE   # serializa gravações no mesmo registro
se não existe: raise RegistroExcluido
conflitos, mesclados = [], []
para campo, (original, novo) em alteracoes:
    atual = getattr(registro, campo)
    se registro.version == version ou atual == original: aplicar novo
        (se registro.version != version: mesclados.append(campo) quando outro campo mudou)
    senão se atual == novo: nada
    senão: conflitos.append(campo)
se conflitos: rollback; raise ConflitoEdicao(...)
registro.version += 1; atualizado_por/em = usuário/agora; commit
mesclados = campos que outra pessoa mudou entre `version` e agora e que o usuário não enviou → informativo
```

Comparar valores normalizados (Decimal/date/Enum via `str`), para `"4250.00"` == `Decimal("4250")`.

- [ ] **Step 1: Testes que falham**
  - `test_mesma_versao_aplica`: version 1 → grava, version vira 2.
  - `test_campos_diferentes_mesclam`: A grava `valor` (v1→v2); B envia `canal` com version 1 → 200, ambos os campos gravados, version 3, `mesclados == ["valor"]`.
  - `test_mesmo_campo_conflita_sem_aplicar_nada`: A grava `valor=10`; B envia `valor` (original None → 20) e `canal` com version 1 → `ConflitoEdicao(campos=["valor"])`, `canal` **não** gravado.
  - `test_mesmo_valor_nao_conflita`: B envia o mesmo `valor` que A gravou → sem conflito.
  - `test_exclusao_versao_antiga_conflita` e `test_editar_excluido_levanta_registro_excluido`.
  - `test_threads_simultaneas_nao_perdem_gravacao`: 2 threads com sessões próprias editando campos diferentes da mesma atividade com version 1 → ambas gravadas, version final 3.
- [ ] **Step 2–4:** falhar → implementar → passar.
- [ ] **Step 5: Commit (usuária).** Mensagem: `feat: proteção contra edição conflitante com mescla por campo`.

### Task 5: Autenticação, schemas e rotas da API

**Files:**
- Create: `app/schemas.py`, `app/deps.py`, `app/services/eventos.py`, `app/routers/__init__.py`, `app/routers/auth.py`, `app/routers/empresas.py`, `app/routers/atividades.py`, `app/routers/tipos.py`, `app/routers/competencias.py`
- Modify: `app/main.py` (SessionMiddleware com `settings.secret_key`, `https_only=False`, `max_age=12h`; incluir routers)
- Test: `tests/test_api.py`

**Interfaces:**
- Consumes: Tasks 1, 2, 4.
- Produces:
  - `app.deps.usuario_atual(request, db) -> Usuario` → 401 `{"detail": "Sessão expirada. Entre novamente."}`.
  - `app.services.eventos.broadcaster` com `publicar(evento: dict) -> None` (seguro de chamar em rota síncrona; nesta task só guarda/repassa, o SSE vem na Task 8), `conectar() -> asyncio.Queue`, `desconectar(q) -> None`. Evento: `{"entidade": "atividade"|"empresa"|"carteira"|"tipo", "id": int, "acao": "criado"|"alterado"|"excluido", "version": int|None, "por": str, "em": iso8601, "competencia": "AAAA-MM"|None}`. Publicar **após** o commit.
  - Corpo de edição: `{"version": int, "alteracoes": {"campo": {"de": any, "para": any}}}`. Exclusão: `DELETE …?version=N`.
  - 409: `{"detail": {"mensagem": "Fulana alterou este lançamento às 14:32.", "campos": [...], "atual": {...}, "atualizado_por": "Fulana", "atualizado_em": iso}}`. 404 de excluído: `{"detail": "Este lançamento foi excluído."}`.
  - Rotas: `POST /api/login {login, senha}`, `POST /api/logout`, `GET /api/me`; `GET|POST /api/empresas`, `GET|PUT|DELETE /api/empresas/{id}`; `GET /api/tipos?regime=`, `PUT /api/tipos/{id}` (`dia_vencimento` 1–31 ou null, `ativo`); `GET|POST /api/atividades`, `GET|PUT|DELETE /api/atividades/{id}`; `GET /api/competencias` (lista `AAAA-MM` com carteira); `POST /api/competencias/{AAAA-MM}/abrir` (copia carteira do mês anterior com empresas ativas; **idempotente**: se já aberta — inclusive dois cliques simultâneos — responde 200 com `ja_existia: true` e a carteira existente, sem duplicar; corrida resolvida com `INSERT … ON CONFLICT (empresa_id, competencia) DO NOTHING`. Abrir um mês não bloqueia edições em nenhum mês); `POST /api/carteira {empresa_id, competencia, regime}`, `DELETE /api/carteira/{id}`; `GET /api/matriz?competencia=AAAA-MM&regime=SIMPLES`.
  - `GET /api/atividades` filtros: `competencia`, `regime`, `empresa_id`, `tipo_id`, `situacao` (exibida, inclui ATRASADO), `responsavel_id`, `canal`, `q` (ILIKE em razão social, CNPJ, observação), `ordem`, `pagina`, `por_pagina` (default 50) → `{"itens": [...], "total": int}`; cada item com `situacao_exibida`, nome da empresa, nome do tipo, nome do responsável.
  - Matriz: `{"competencia", "regime", "aberta": bool, "tipos": [{id, nome}], "linhas": [{"carteira_id", "empresa": {...}, "celulas": {"<tipo_id>": [atividade, ...]}}], "totais": {"CONCLUIDO": n, ...}}`, linhas ordenadas por `carteira.ordem`, depois nome.
  - `AtividadeEntrada` aceita `valor` como número ou string BR (`"1.234,56"`).

- [ ] **Step 1: Testes que falham**
  - `test_sem_login_401`, `test_login_ok_e_me`, `test_login_senha_errada_401`, `test_usuario_importacao_nao_loga`.
  - `test_criar_atividade_registra_responsavel` (criado_por = usuário logado; `origem == "MANUAL"`).
  - `test_put_conflito_409_formato` (corpo com `mensagem`, `campos`, `atual`).
  - `test_put_excluido_404_mensagem`.
  - `test_valor_formato_brasileiro`: `"1.234,56"` → `1234.56`; `"abc"` → 422.
  - `test_filtros_atividades` (competência + situação ATRASADO com tipo que tem `dia_vencimento`).
  - `test_matriz_competencia_sem_carteira`: `aberta is False`, `linhas == []`.
  - `test_abrir_competencia_copia_carteira` e `test_abrir_competencia_duas_vezes_nao_duplica` (2ª chamada → 200, `ja_existia is True`, mesma contagem de carteira; também com 2 threads simultâneas).
  - `test_evento_publicado_apos_gravar` (monkeypatch em `broadcaster.publicar`, checar `acao == "alterado"`).
- [ ] **Step 2–4:** falhar → implementar → passar (`pytest -v`, suíte inteira).
- [ ] **Step 5: Commit (usuária).** Mensagem: `feat: API com login, empresas, carteira, atividades e matriz mensal`.

### Task 6: Exportação

**Files:**
- Create: `app/services/exportador.py`, `app/routers/exportacao.py`
- Test: `tests/test_exportacao.py`

**Interfaces:**
- Produces: `exportar_lancamentos(session, filtros: FiltroAtividades, formato: Literal["xlsx","csv"]) -> bytes`; `exportar_matriz(session, competencia: date, regime: Regime) -> bytes` (xlsx); `texto_celula(atividades: list[Atividade]) -> str` (inverso da importação: data → `dd/mm/aaaa`, valor → `1.234,56`, envio → `dd/mm/aaaa email|whats|whats/email`, SEM_MOVIMENTO → `S/MOVIMENTO`, AGUARDANDO_CLIENTE → `NADA REC`; várias atividades separadas por ` | `). Rotas: `GET /api/exportar/lancamentos?formato=xlsx|csv&<filtros>`, `GET /api/exportar/matriz?competencia=&regime=`. CSV com `;` e BOM UTF-8 (abre certo no Excel BR). Montagem com Pandas DataFrame → `to_excel`/`to_csv`.

- [ ] **Step 1: Testes que falham** — `test_texto_celula_envio` (`"17/11/2025 whats"`), `test_texto_celula_valor` (`"1.725,39"`), `test_exporta_xlsx_abre_com_pandas` (`pd.read_excel(BytesIO(...))` tem colunas `Empresa`, `CNPJ`, `Competência`, `Obrigação`, `Situação`, `Data conclusão`, `Valor`, `Data envio`, `Canal`, `Responsável`, `Observação`), `test_csv_bom_e_ponto_e_virgula`.
- [ ] **Step 2–4:** falhar → implementar → passar.
- [ ] **Step 5: Atualizar CONTEXTO.md, docs/decisoes.md e Google Doc.**
- [ ] **Step 6: Commit (usuária).** Mensagem: `feat: exportação de lançamentos e da matriz mensal`.

---

## PARTE 3 — Interface

### Task 7: Telas estilo ERP (três entregas: 7a, 7b, 7c — cada uma com teste, revisão e commit)

- **7a — Interface inicial:** `paginas.py`, `base.html`, `login.html`, `app.css`, `api.js`, `ui.js`, páginas vazias com layout; testes de redirect/200.
- **7b — Tela principal:** `controle.html` + `controle.js` (matriz, painel lateral, conflito, abrir competência).
- **7c — Demais telas:** lançamentos, empresas, obrigações, importar, painel.

**Files:**
- Create: `app/routers/paginas.py`, `app/templates/base.html`, `login.html`, `controle.html`, `lancamentos.html`, `empresas.html`, `obrigacoes.html`, `importar.html`, `painel.html`
- Create: `app/static/css/app.css`, `app/static/js/api.js`, `app/static/js/ui.js`, `app/static/js/controle.js`, `app/static/js/lancamentos.js`, `app/static/js/empresas.js`, `app/static/js/obrigacoes.js`, `app/static/js/painel.js`
- Modify: `app/main.py` (montar `/static`, router de páginas)
- Test: `tests/test_paginas.py`

**Interfaces:**
- Consumes: rotas da Task 5/6.
- Produces: páginas `GET /login`, `/` (redireciona para `/controle`), `/controle`, `/lancamentos`, `/empresas`, `/obrigacoes`, `/importar`, `/painel`; sem sessão → redirect 303 para `/login`. `api.js`: `api(metodo, url, corpo?) -> Promise<any>` que trata 401 (salva formulário aberto em `sessionStorage` e vai a `/login?volta=<url>`), 409 (rejeita com `{conflito: detail}`), 404/422 (toast com a mensagem). `ui.js`: `toast(tipo, texto)`, `formatarMoeda`, `lerMoeda("1.234,56") -> number`, `formatarData`, `chipSituacao(situacao_exibida) -> HTMLElement`, `abrirPainelLateral(conteudo)`, `mostrarConflito(detail, meusValores) -> Promise<escolhas>` (tabela "seu valor × valor atual de Fulana (hh:mm)" com botões por campo).

Layout e telas conforme spec 5.5 (desenho ASCII): barra superior azul-marinho com nome do sistema, espaço do indicador de conexão (`#indicador-conexao`, preenchido na Task 8) e usuário/sair; menu lateral; área de trabalho branco gelo. Controle mensal: seletores de competência (de `/api/competencias`, mais recente por padrão) e regime, filtros por empresa/situação/responsável, botão "Abrir competência" quando `aberta=false`, matriz com coluna de empresa e cabeçalho fixos (`position: sticky`), célula = chip colorido + valor ou ícone de canal (✉ email, ☎ whats) + contador se >1 atividade; clique abre painel lateral com o formulário (situação, data conclusão, valor, data envio, canal, responsável, observação; "+ Nova atividade" na mesma célula; excluir com confirmação). Lançamentos: grade com filtros da API, paginação, exportar. Empresas: grade + formulário; aba "Lançamentos da empresa". Obrigações: lista por regime com `dia_vencimento` editável. Importar: mostra `docs/ultima_importacao.md` (se existir) e botões de exportação. Painel: totais por situação da competência atual e por responsável (primeiro corte se faltar tempo). Salvar envia só os campos alterados, com `de` = valor carregado. Botão salvar desabilitado durante a gravação. Rodapé da matriz com totais.

- [ ] **Step 1: Testes que falham** — `test_paginas_sem_login_redirecionam` (cada rota → 303 `/login`), `test_paginas_com_login_200` (cada rota contém `id="indicador-conexao"`).
- [ ] **Step 2–4:** falhar → implementar → passar.
- [ ] **Step 5: Verificação manual** — subir o servidor, entrar como `fiscal1`, percorrer: controle 11/2026 Simples → editar célula → salvar → recarregar e conferir; criar 2ª atividade na mesma célula; filtrar lançamentos ATRASADO depois de pôr `dia_vencimento` num tipo; cadastrar empresa; exportar matriz e abrir no Excel. Duas abas anônimas (fiscal1 e fiscal2) editando o mesmo campo → tela de conflito aparece e mantém o valor digitado.
- [ ] **Step 6: Atualizar CONTEXTO.md e Google Doc (manual de uso das telas).**
- [ ] **Step 7: Commits (usuária), um ao fim de cada entrega:** 7a `feat: interface inicial com login, menu e barra superior`; 7b `feat: tela principal de controle mensal`; 7c `feat: telas de lançamentos, empresas, obrigações e painel`.

---

## PARTE 4 — Tempo real

### Task 8: SSE, indicador de conexão e avisos

**Files:**
- Create: `app/routers/eventos.py`, `app/static/js/eventos.js`
- Modify: `app/services/eventos.py` (fila por conexão, `loop.call_soon_threadsafe` ao publicar de thread de rota síncrona; fila cheia (maxsize 100) → descarta a conexão), `app/main.py`, `app/templates/base.html`, `app/static/js/controle.js`, `app/static/js/lancamentos.js`
- Test: `tests/test_eventos.py`

**Interfaces:**
- Consumes: `broadcaster` da Task 5.
- Produces: `GET /api/eventos` (`text/event-stream`, exige sessão; envia `event: mudanca` com o JSON do evento; `: ping` a cada 15 s; `retry: 3000`). `eventos.js`: abre `EventSource`, atualiza `#indicador-conexao` (verde "Conectado", amarelo "Reconectando…", vermelho "Sem conexão" após 3 falhas seguidas) e "Atualizado às hh:mm:ss"; despacha `window.dispatchEvent(new CustomEvent("mudanca", {detail}))`; após reconectar, dispara `"recarregar"`. Telas escutam: controle recarrega só a célula/linha afetada (GET da atividade) e destaca por 2 s; se o painel lateral está aberto no mesmo registro e o evento é de outro usuário → faixa amarela "Fulana alterou este lançamento às hh:mm" sem apagar o que foi digitado.

- [ ] **Step 1: Testes que falham** — `test_broadcaster_entrega_a_todas_as_conexoes` (3 filas recebem o mesmo evento), `test_publicar_de_outra_thread` (publicar via `threading.Thread` chega na fila do loop), `test_eventos_exige_login` (401).
- [ ] **Step 2–4:** falhar → implementar → passar.
- [ ] **Step 5: Verificação manual** — duas janelas (fiscal1/fiscal2) no mesmo controle mensal: edição numa aparece na outra em < 2 s; parar o servidor → indicador amarelo/vermelho; subir de novo → verde e tela recarregada.
- [ ] **Step 6: Atualizar CONTEXTO.md e Google Doc.**
- [ ] **Step 7: Commit (usuária).** Mensagem: `feat: atualização em tempo real via SSE com indicador de conexão`.

---

## PARTE 5 — Teste simultâneo e entrega

### Task 9: Teste de 4 usuários, documentação e publicação

**Files:**
- Create: `scripts/teste_simultaneo.py`, `docs/publicacao.md`, `docs/teste_simultaneo.md`
- Modify: `README.md`, `CONTEXTO.md`, `docs/decisoes.md`

**Interfaces:**
- Consumes: API rodando em `--url` (default `http://127.0.0.1:8000`), usuários `fiscal1..4`.
- Produces: `python -m scripts.teste_simultaneo --url … --rodadas 10` → cria (via API) atividades de teste numa competência isolada `2099-01` (carteira própria, removida no final), roda 4 clientes `httpx` em threads com barreira (`threading.Barrier(4)`) para disparos simultâneos nos cenários: registros diferentes, mesmo registro/campos diferentes, mesmo campo; 4 conexões SSE contam eventos recebidos. Ao final relê cada registro e **confere que todo valor aceito (200) está gravado ou foi superado por gravação posterior registrada**. Imprime o relatório (gravadas, mescladas, conflitos, sobrescritas silenciosas = 0, eventos recebidos/esperados) e sai com código 1 se houver sobrescrita silenciosa ou evento perdido.

- [ ] **Step 1: Escrever o script** e rodá-lo contra o servidor local. Expected: `sobrescritas silenciosas: 0` e eventos `N/N`; código de saída 0. Salvar a saída em `docs/teste_simultaneo.md`.
- [ ] **Step 2: `docs/publicacao.md`** — (a) rede local: `uvicorn app.main:app --host 0.0.0.0 --port 8000`, liberar porta no firewall do Windows, acessar `http://<IP>:8000`; (b) nuvem (um parágrafo + passos): serviço web Python + PostgreSQL gerenciado, variáveis de ambiente, `criar_banco`/`criar_usuarios`/importação. Link público para o avaliador: decisão da usuária nesta parte.
- [ ] **Step 3: README final** — instalação do zero, criar banco, usuários de demonstração e senha, importar, rodar, testar, estrutura de pastas, tabela **Implementado × Preparado × Futuro** (spec seção 9), link para `docs/decisoes.md`.
- [ ] **Step 4: Teste do README do zero** — banco novo (`controle_fiscal_demo`), seguir o README literalmente até abrir a tela; corrigir o que faltar.
- [ ] **Step 5: Suíte completa** — `.venv\Scripts\python -m pytest -v` → tudo PASS.
- [ ] **Step 6: CONTEXTO.md e Google Doc finais;** preparar com a usuária a seção de apresentação em primeira pessoa (fora deste plano).
- [ ] **Step 7: Commit (usuária).** Mensagem: `docs: teste de acesso simultâneo, instruções de publicação e README final`.
