# Controle Fiscal Compartilhado — Design do MVP

Data: 03/12/2026 · Entrega do teste: 04/12/2026 · Dados fictícios, uso exclusivo para o teste.

## 1. Intenção

O setor fiscal de uma assessoria contábil tem 4 pessoas, cada uma com sua própria planilha mensal de controle
(empresa por empresa: o que foi feito, quando, valor e por onde foi enviado ao cliente). O objetivo é um sistema web
único, com banco PostgreSQL compartilhado, em que as 4 pessoas trabalhem ao mesmo tempo sem atrapalhar umas às outras,
lançando tudo o que hoje vai na planilha, com navegação fácil no dia a dia.

O MVP precisa ser **funcional, confiável e demonstrável** para avaliação de um teste técnico. Não é um produto completo.

### Metas
- Tudo o que a planilha de referência registra pode ser lançado no sistema.
- 4 usuários simultâneos vendo os mesmos dados; alteração de um aparece para os outros sem recarregar a página.
- Nenhuma alteração é sobrescrita em silêncio.
- Aparência de ERP (referência de organização: Sankhya), profissional, para uso diário.
- Importação da planilha de referência e exportação dos dados.

### Fora do escopo (não-metas)
- Importador genérico para outros modelos de planilha.
- Permissões por perfil, histórico detalhado de alterações, relatórios gerenciais, Power BI, Microsoft Graph/OneDrive/SharePoint,
  notificações automáticas (ver seção 9).

### Anti-metas (falharia mesmo "funcionando")
- Perder dados de um usuário porque outro salvou depois.
- Inventar informações que não estão na planilha (ex.: prazos legais de vencimento).
- Modelar a empresa com um único lançamento por mês.
- Copiar elementos visuais proprietários do Sankhya (logo, ícones, telas).

## 2. Restrições

- Stack definida: Python, Pandas, PostgreSQL, FastAPI, SQLAlchemy, VS Code, Git/GitHub.
- Ambiente: Windows 11; Python 3.15.2 instalado (se alguma dependência não tiver suporte, instalar 3.13 via `py install 3.13`);
  PostgreSQL 18 local (usuário `postgres`; senha vai no `.env`, nunca no Git); Node.js **não** é usado.
- Todos os arquivos dentro de `C:\Users\conta\Desktop\testedev`.
- Repositório: https://github.com/Tailimasx/controle-fiscal (vazio). **A usuária faz os commits**; o builder para ao fim
  de cada parte, informa e sugere a mensagem de commit. Nunca rodar `git commit`/`git push`.
- Não versionar: a planilha `.xlsx`, `.env`, dumps do banco.
- Trabalho em partes (seção 8). Cada parte só é dada como concluída depois de testada.
- Manter `CONTEXTO.md` atualizado (decisões aprovadas, estrutura, funcionalidades concluídas, pendências).
- Comentários úteis no código, sobretudo nas partes não óbvias (importação, conflitos, SSE).

## 3. O que a planilha mostra (base da modelagem)

Arquivo: `TESTE DEV - CONTROLE FISCAL.xlsx`.

- 14 abas de competência (`10-2025` … `11-2026`) + aba `Planilha2` (lista de nomes com "OK"; finalidade desconhecida, **não importada**).
- Cada aba de competência tem **dois blocos**, cada um com sua linha de cabeçalho:
  - **Presumido/Real** (cabeçalho na linha 1; ~25 empresas). Colunas cadastrais: EMPRESA, MUNI, COD, CNPJ, Insc. Estadual,
    Insc. Municipal. Colunas de obrigação: Escrita Fiscal, ICMS NORMAL, Entrega ICMS, Sped Fiscal, Sped Contribuições,
    SPED Reinf, Dms, Rest, Issqn, Entrega Issqn, MIT, Pis, Cofins, Irpj, Csll, Protege, Entrega Imp., Parc. Federal,
    Parc. Estadual, Parc. Especial, Parc. Previdenc., Aluguel IR (esta só a partir de 11-2025).
  - **Simples Nacional** (cabeçalho em linha variável: 26, 27, 29 ou 33, começa com "EMPRESAS"; ~50 empresas). Colunas
    cadastrais: EMPRESAS, COD, INSC . ESTD, PERFIL, ANEXO, CNPJ. Colunas de obrigação: DMS, REST, ESCRITA FISCAL, DAS,
    ENTREGA IMPOS., PARC.SIMPLIFICAD., PARC.SIMP NAC, PARC.ESTADUAL, DIVIDA ATIVA, PARCELAMENTO MEI, ISS PF (esta só a partir de 11-2025).
  - O bloco é identificado pela linha de cabeçalho (texto começando com "EMPRESA"), não por número fixo de linha.
- Linhas com só o nome preenchido (ex.: "BURITI IGREJA DO", e nomes soltos no fim de algumas abas) existem: importar a
  empresa no cadastro, sem lançamentos.
- **COD não é único** (ex.: 414, 292 e 832 aparecem em empresas diferentes). Identidade da empresa = CNPJ normalizado
  (só dígitos); sem CNPJ (9 casos, nomes consistentes entre abas), nome exato sem espaços extras.
- **A carteira muda mês a mês**: de 25+35 empresas em 10-2025 para 23+65 em 11-2026. **2 CNPJs aparecem nos dois
  regimes** em meses diferentes, e **6 CNPJs aparecem com nomes diferentes** entre abas. Por isso, regime e nome usado
  no mês ficam no vínculo empresa × competência (seção 5.1), não só na empresa.
- Uma linha com o nome "MEI" no bloco Simples (1 aba) parece rótulo de subseção: o importador ignora linhas sem CNPJ e
  sem nenhum outro campo cujo nome seja só "MEI" (registrar no log da importação).
- CNPJ às vezes com formatação diferente (`85 602 202/0001 66`): normalizar para dígitos e exibir formatado.
- Conteúdos encontrados nas células de obrigação:
  | Conteúdo | Significado | Situação no sistema |
  |---|---|---|
  | data (número serial do Excel com formato de data) | feito nessa data | Concluído, `data_conclusao` |
  | número (formato numérico) | valor apurado | Concluído, `valor` |
  | `0` | valor zero | Concluído, `valor = 0` |
  | `S/MOVIMENTO`, `S/M` | sem movimento | Sem movimento |
  | `NADA REC` | nada recebido do cliente | Aguardando cliente |
  | `JÁ PAGO`, `OK`/`ok` | resolvido | Concluído (texto mantido em `texto_original`) |
  | `dd/mm/aaaa email`, `dd/mm/aaaa whats`, `… whats/email` | enviado ao cliente em data e canal | Concluído, `data_envio` + `canal` |
  | vazio | nada lançado | **não cria lançamento** |
  | outro texto | — | Pendente, texto em `observacao` e `texto_original` |
  Número vs. data é decidido pelo **formato da célula** (estilo de data) — a mesma coluna pode ter um ou outro.
- **Comentários de célula** (com autor, ex.: "OMNI: SOMENTE ENTRADA 08/2026") → `observacao` do lançamento, no formato
  `[Autor] texto`. Comentário em célula vazia cria o lançamento como Pendente com a observação. Comentários em células
  de cabeçalho ou cadastrais vão para `observacao` da empresa.
- Anotações no nome ("(VER SE E FATOR R)", "(TEM ISS)") permanecem no nome — não inventar separação.
- Não há prazos de vencimento na planilha.

## 4. Abordagens consideradas e escolhidas

| Tema | Opções | Escolhida | Por quê |
|---|---|---|---|
| Atualização em tempo real | Polling · **SSE** · WebSockets | **SSE** | Envio servidor→navegador é o que falta (gravações já são HTTP). Reconexão nativa do `EventSource` facilita o indicador de conexão. Menos código e menos pontos de falha que WebSockets; sem o atraso e a carga do polling. |
| Edições conflitantes | **Versão por registro com mescla por campo** · Trava pessimista (registro "em edição") | **Versão + mescla por campo** | Ninguém perde trabalho; travas ficam presas se a aba fecha. A mescla por campo atende ao caso pedido pela usuária: alterações em campos diferentes entram as duas. |
| Interface | **HTML + JS servidos pelo FastAPI (Jinja2)** · SPA React/Vite | **HTML + JS no FastAPI** | Um projeto, um comando, sem Node. Prazo curto e usuária iniciante. |
| Identificação | **Login simples (usuário/senha)** · escolher nome sem senha | **Login simples** (decisão do builder, informada) | Responsável confiável em cada lançamento; prepara permissões futuras. |

## 5. Design

### 5.1 Modelo de dados (SQLAlchemy 2, PostgreSQL)

- `usuarios`: id, nome, login (único), senha_hash (PBKDF2 da stdlib), ativo, criado_em.
- `empresas`: id, razao_social (nome mais recente), regime_atual (`PRESUMIDO_REAL` | `SIMPLES`), codigo (não único),
  cnpj (dígitos, único quando presente), municipio, insc_estadual, insc_municipal, perfil, anexo, observacao, ativo,
  `version`, criado_em/por, atualizado_em/por.
- `carteira` (empresa × competência; equivale a "a empresa está na aba do mês"): id, empresa_id, competencia, regime,
  nome_no_mes, ordem (posição da linha na aba); único (empresa_id, competencia). A matriz mensal mostra as empresas da
  carteira da competência no regime escolhido. Ação **"Abrir competência"** cria a carteira do mês copiando a do mês
  anterior (empresas ativas), como hoje se copia a aba. É idempotente: se duas pessoas abrirem o mesmo mês ao mesmo
  tempo, o mês é criado uma vez e as duas caem nele; abrir um mês não bloqueia edição em nenhum mês. Incluir/retirar empresa da carteira do mês pela tela.
  (Decisão do builder, baseada nos dados: a carteira varia por mês e há troca de regime.)
- `tipos_obrigacao`: id, nome (como na planilha), regime, ordem (ordem das colunas na planilha), dia_vencimento (1–31,
  **nulo por padrão**), ativo. Seed a partir dos cabeçalhos da planilha.
- `atividades` (lançamentos): id, empresa_id, competencia (date, dia 1 do mês), tipo_obrigacao_id, situacao
  (`CONCLUIDO` | `SEM_MOVIMENTO` | `PENDENTE` | `AGUARDANDO_CLIENTE`), data_conclusao, valor (numeric 14,2), data_envio,
  canal (`EMAIL` | `WHATSAPP` | `EMAIL_WHATSAPP` | `OUTRO`, nulo), observacao, texto_original (valor bruto da célula
  importada), responsavel_id (quem lançou/é responsável), origem (`IMPORTACAO` | `MANUAL`), origem_celula (ex.: `11-2026!K30`), `version`,
  criado_em/por, atualizado_em/por.
  - **Sem restrição de unicidade** em (empresa, competência, tipo): várias atividades por empresa e por competência,
    inclusive do mesmo tipo (ex.: duas parcelas). A interface avisa quando já existe uma do mesmo tipo.
  - Índices: (competencia, empresa_id), (tipo_obrigacao_id), (situacao), (responsavel_id).
- **Situação exibida** (calculada, não gravada): `ATRASADO` quando situacao ∈ {PENDENTE, AGUARDANDO_CLIENTE}, o tipo tem
  dia_vencimento e hoje > data de vencimento na competência seguinte (obrigações são do mês da competência e vencem no mês
  seguinte — **decisão do builder, editável depois**). Cores: verde concluído, cinza sem movimento, amarelo pendente e
  aguardando cliente (com etiqueta própria), vermelho atrasado/erro.
- Criação de tabelas via `Base.metadata.create_all` em script (`scripts/criar_banco.py`), que também cria o banco
  se não existir. Alembic fica como evolução futura.

### 5.2 Controle de concorrência (mescla por campo)

- Todo registro editável (`empresas`, `atividades`) tem `version` (inteiro, incrementa a cada gravação) e
  `atualizado_por`/`atualizado_em`.
- A edição envia: `version` que o usuário abriu, e para cada campo alterado o **valor original** (o que o usuário viu)
  e o **valor novo**.
- No servidor, dentro de uma transação com `SELECT … FOR UPDATE` do registro:
  - se a versão é a mesma → aplica;
  - se mudou, para cada campo enviado: valor atual == original → aplica o novo; valor atual == novo → nada a fazer;
    senão → **conflito naquele campo**.
  - Sem conflito → aplica tudo, `version += 1`, responde 200 com o registro atualizado e a lista de campos que outra
    pessoa mudou nesse meio-tempo (para a tela informar "mesclado com a alteração de Fulana").
  - Com conflito → **não aplica nada**, responde 409 com o registro atual, os campos em conflito e quem/quando alterou.
- A tela de conflito **mantém o que o usuário digitou** e mostra, por campo em conflito, "seu valor" × "valor atual de
  Fulana (14:32)"; o usuário escolhe e salva de novo (com a nova versão).
- Exclusão também envia `version`; se mudou, 409 com o registro atual.
- Edições em registros diferentes nunca conflitam (granularidade = um lançamento, não a planilha inteira).

### 5.3 Tempo real (SSE)

- `GET /api/eventos` (autenticado) com `text/event-stream`. Um broadcaster em memória no processo mantém uma fila por
  conexão. Após cada commit de criação/edição/exclusão, publica `{entidade, id, acao, version, por, em}`.
- Heartbeat a cada 15 s. O cliente usa `EventSource`; ao receber, atualiza só a linha/célula afetada (busca o registro
  pela API) e destaca brevemente a mudança. Se o registro está aberto no formulário de outro usuário, mostra aviso
  "Fulana alterou este lançamento" sem apagar o que ele digitou.
- Indicador no topo: verde "Conectado", amarelo "Reconectando…", vermelho "Sem conexão"; e "Atualizado às hh:mm:ss".
  Ao reconectar, recarrega a tela atual para não perder eventos.
- Limitação conhecida: um único processo uvicorn (suficiente para 4 usuários). Preparado para trocar o broadcaster
  por `LISTEN/NOTIFY` do PostgreSQL se houver mais de um processo.

### 5.4 API (FastAPI) — principais rotas

- Autenticação: `POST /login`, `POST /logout` (sessão por cookie assinado, `SessionMiddleware`).
- Empresas: listar (filtros: texto, regime, ativo), obter, criar, editar (com versão), inativar/excluir.
- Tipos de obrigação: listar, editar `dia_vencimento`/ativo.
- Atividades: listar com filtros (competência, regime, empresa, tipo, situação exibida, responsável, canal, texto),
  paginação e ordenação; obter; criar; editar (com versão); excluir (com versão).
- Matriz mensal: `GET /api/matriz?competencia=AAAA-MM&regime=…` → empresas × tipos com as atividades da célula.
- Exportação (decisão do builder): (a) lista filtrada de lançamentos em `.xlsx`/`.csv`, uma linha por lançamento com
  todos os campos; (b) a matriz mensal da tela em `.xlsx` (empresas × obrigações, texto da célula no estilo da
  planilha, ex.: "17/11/2025 email"). Não reconstruir o arquivo original com todas as abas.
- Importação (decisão do builder): carga inicial por comando `python -m scripts.importar_planilha "<caminho>"`.
  Cada lançamento importado guarda a origem (aba + célula, ex.: `11-2026!K30`). Se o banco já tem dados importados,
  o comando recusa; com `--recriar`, apaga **apenas** dados de origem IMPORTACAO e importa de novo. Sem upload pela web
  no MVP. Ao final imprime um resumo (empresas, carteira, lançamentos por aba, linhas ignoradas) e grava esse resumo
  em `docs/ultima_importacao.md` (fora do Git), que a tela Importar/Exportar exibe.
- Validação: Pydantic (tipos, datas válidas, valor ≥ 0, canal obrigatório quando há data de envio).

### 5.5 Interface (estilo ERP)

Paleta: azul-marinho (barra superior e menu), azul médio (ações primárias, seleção), branco gelo (fundo de trabalho),
cinza claro (bordas, faixas da grade), verde/amarelo/vermelho só para situação. Fonte de sistema, densidade compacta.

```
┌──────────────────────────────────────────────────────────────────────────┐
│ ■ Controle Fiscal          [● Conectado · 14:32:05]     Fulana ▾  Sair    │
├──────────┬───────────────────────────────────────────────────────────────┤
│ Painel   │ Controle mensal  ›  Competência [11/2026 ▾] Regime [Simples ▾] │
│ Controle │ [Empresa…] [Situação ▾] [Responsável ▾]   [Exportar] [+ Novo] │
│  mensal  │ ┌──────────────────┬─────┬──────┬──────┬──────┬─────────────┐  │
│ Lança-   │ │ Empresa          │ DMS │ DAS  │ESCR. │ENTR. │ …           │  │
│  mentos  │ │ INGA CENTRO…     │ 🟢  │🟢4,2k│ 🟡   │🟢 ✉  │             │  │
│ Empresas │ │ BARU LTDA        │ ⚪  │ 🔴   │ 🟢   │      │             │  │
│ Obriga-  │ └──────────────────┴─────┴──────┴──────┴──────┴─────────────┘  │
│  ções    │  Clique na célula → painel lateral de lançamento               │
│ Importar/│                                                                │
│ Exportar │ Rodapé: 52 empresas · 🟢 310 · 🟡 41 · 🔴 3 · ⚪ 120           │
└──────────┴───────────────────────────────────────────────────────────────┘
```

Telas:
1. **Login**.
2. **Controle mensal** (tela principal; equivale a uma aba da planilha): matriz empresas × obrigações para a
   competência e o regime escolhidos; célula colorida pela situação, mostrando valor/ícone de canal; clicar abre o
   **painel lateral de lançamento** (situação, datas, valor, canal, responsável, observação); célula com mais de uma
   atividade mostra contador e lista no painel. Linha e coluna de cabeçalho fixas; barra de totais por situação.
3. **Lançamentos** (consulta): grade com todos os filtros, ordenação, paginação, exportação do resultado filtrado.
4. **Empresas**: grade + formulário de cadastro/edição; aba com os lançamentos da empresa.
5. **Obrigações**: lista de tipos por regime com campo "dia de vencimento" (onde a equipe ativa o vermelho de atrasado).
6. **Importar/Exportar**: instrução e resultado da última importação; botões de exportação.
7. **Painel**: contagens por situação da competência atual e por responsável (simples, sem gráficos obrigatórios).

Padrões emprestados do Sankhya (sem copiar elementos proprietários): menu lateral por módulos, barra de filtros
acima da grade, grade densa com cabeçalho fixo, formulário de detalhe ao lado, barra de ações consistente, cores de
situação. Feedback: toasts para salvo/erro/conflito; botões desabilitados durante gravação.

### 5.6 Estrutura de pastas

```
testedev/
  app/            main.py, config.py, db.py, models.py, schemas.py, auth.py
    routers/      empresas.py, atividades.py, tipos.py, eventos.py, exportacao.py, paginas.py
    services/     concorrencia.py, eventos.py (broadcaster), importador.py, exportador.py, situacao.py
    templates/    base.html + telas
    static/       css/app.css, js/*.js
  scripts/        criar_banco.py, importar_planilha.py, criar_usuarios.py, teste_simultaneo.py
  tests/          test_importador.py, test_concorrencia.py, test_api.py
  docs/           decisoes.md, publicacao.md, superpowers/specs/
  .env.example  .gitignore  requirements.txt  README.md  CONTEXTO.md
```

### 5.7 Testes e verificação

- `pytest` com banco PostgreSQL de teste separado (`controle_fiscal_test`).
- Importador: contagem de empresas e atividades por aba confere com a planilha; mapeamento de cada tipo de conteúdo
  da tabela da seção 3; comentários viram observação; carteira por competência confere com as linhas de cada aba; reexecução sem `--recriar` recusa, com `--recriar` não duplica e preserva lançamentos manuais.
- Concorrência: mesma versão aplica; campos diferentes mesclam; mesmo campo → 409 sem aplicar nada; exclusão com versão antiga → 409.
- `scripts/teste_simultaneo.py`: 4 usuários (threads/httpx) editando ao mesmo tempo registros iguais e diferentes;
  relatório final mostra zero sobrescritas silenciosas. Também conecta ao SSE e confere o recebimento dos eventos.
- Verificação manual: duas janelas lado a lado (usuários diferentes) — edição aparece na outra; conflito exibido.

## 6. Usuários de demonstração

`scripts/criar_usuarios.py` cria 4 usuários genéricos (`fiscal1` … `fiscal4`, nomes "Fiscal 1" … "Fiscal 4") com
senha de demonstração documentada no README. Lançamentos importados recebem como responsável/autor um usuário
técnico "Importação". (Decisão do builder: a planilha não traz nomes de pessoas da equipe.)

## 7. Deixado ao builder

Detalhes de layout/CSS, nomes internos, bibliotecas pequenas de apoio (sem frameworks de front), formato exato das
mensagens, paginação, ordem das rotas, e qualquer escolha que não mude o que foi descrito acima. Escolhas relevantes
vão para `docs/decisoes.md` e `CONTEXTO.md`.

## 8. Partes (cada uma termina testada; a usuária faz o commit)

| Parte | Entrega | Verificação antes do commit |
|---|---|---|
| 0 | venv, `requirements.txt`, `.env`/`.env.example`, `.gitignore`, estrutura, conexão com o PostgreSQL, README e CONTEXTO.md iniciais, `git init -b main` + remote | app sobe e `/saude` responde com o banco conectado |
| 1 | modelos, `criar_banco.py`, `criar_usuarios.py`, importador | testes do importador; contagens conferidas |
| 2 | API, login, concorrência, exportação | testes de API e concorrência |
| 3 | interface ERP (todas as telas) | navegação manual completa |
| 4 | SSE + indicadores + avisos na tela | duas janelas; evento chega; reconexão |
| 5 | teste simultâneo, `docs/decisoes.md`, `docs/publicacao.md`, README final | script de 4 usuários passa; leitura do README do zero |

### 8.1 Prioridade se o tempo apertar (aprovada pela usuária)

Intocável: importação, Controle mensal, edição com proteção contra conflito, tempo real com indicador.
Cortar nesta ordem, só se necessário: (1) Painel → vira item futuro; (2) tela Lançamentos → versão simples com filtros
básicos e exportação; (3) guia de nuvem → só rede local + um parágrafo sobre nuvem; (4) `teste_simultaneo.py` →
roteiro de teste manual com 2–4 janelas.

## 9. Implementado × preparado × futuro

- **Implementado no MVP**: tudo das seções 5.1–5.7.
- **Preparado na arquitetura**: permissões (tabela de usuários + sessão; falta papel/regra), histórico (campos
  criado/atualizado por/em + `version`; falta tabela de auditoria), vencimentos (campo `dia_vencimento`), múltiplos
  processos (broadcaster substituível por LISTEN/NOTIFY), migrações (estrutura pronta para Alembic), importadores
  (serviço de importação isolado).
- **Possibilidade futura**: relatórios gerenciais e por colaborador com acesso restrito, Power BI (via visão/consulta
  agregada somente leitura), Microsoft Graph/OneDrive/SharePoint, importação de outros modelos com mapeamento de colunas,
  integrações com outros sistemas, notificações e alertas, auditoria avançada.

## 10. Publicação

MVP roda localmente; instruções em `docs/publicacao.md` para (a) uso na rede local (uvicorn `--host 0.0.0.0`, os 4
acessam pelo IP da máquina) e (b) hospedagem em nuvem com PostgreSQL gerenciado. Se haverá um link público para o
avaliador é decisão da usuária, na Parte 5.
