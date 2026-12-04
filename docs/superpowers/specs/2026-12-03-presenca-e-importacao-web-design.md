# Complemento de design: aviso "em uso" e importação pela tela

Complementa `2026-12-03-controle-fiscal-design.md`. Data: 03/12/2026.

## Por quê

O objetivo central do teste é que os 4 fiscais trabalhem ao mesmo tempo na mesma competência (ex.: 10-2025),
alterando células diferentes sem bloqueio. Cuidado só é necessário quando duas pessoas estão na mesma célula.
A única fonte de dados é a planilha de referência (um arquivo com 14 abas). A equipe não usa linha de comando.

## 1. Aviso "em uso" (presença por célula)

### Abordagens consideradas
- **A. Só conflito ao salvar** (já existe): ninguém sabe antes que outra pessoa está na célula.
- **B. Aviso "em uso" sem travar** — **escolhida pela usuária**: mostra quem está com a célula aberta; continua
  permitindo editar; a proteção de conflito por campo (spec 5.2) continua valendo.
- **C. Trava a célula**: rígida; célula fica presa se alguém deixa o painel aberto e sai.

### Comportamento
- Ao abrir o painel de uma célula (empresa × obrigação × competência), o navegador avisa o servidor; ao fechar o
  painel, trocar de célula, sair da página ou fechar a aba, avisa que saiu.
- Enquanto o painel está aberto, o navegador renova o aviso a cada 20 s; sem renovação por 60 s, o servidor
  considera que a pessoa saiu (aba fechada, queda de rede).
- Todos os outros navegadores conectados recebem a mudança pelo canal de tempo real (SSE, Task 8) e:
  - a célula mostra uma marca com as iniciais de quem está nela (ex.: "F2"; duas pessoas: "F2 F3"), com
    `title` "Fiscal 2 está editando esta célula";
  - quem abrir essa célula vê no painel, em amarelo: "Fiscal 2 está editando esta célula agora. Você pode
    editar; se os dois alterarem o mesmo campo, o sistema vai avisar antes de gravar."
- A própria pessoa não vê marca de si mesma. Duas abas do mesmo usuário contam como uma presença por aba
  (identificador por aba), mas a marca mostra o nome uma vez só.
- Vale também para célula vazia (criação de nova atividade).
- Ao carregar a tela, o navegador busca quem está em cada célula da competência/regime exibidos.

### Decisões do builder
- Presença guardada em memória no servidor (como o broadcaster). Reiniciar o servidor zera as presenças;
  aceitável. Uma única instância (publicação gratuita roda uma instância).
- Rotas: `POST /api/presenca` `{aba_id, competencia, empresa_id, tipo_id}` (entrar/renovar),
  `DELETE /api/presenca/{aba_id}` (sair; também aceito via `navigator.sendBeacon` em POST
  `/api/presenca/{aba_id}/sair`), `GET /api/presenca?competencia=AAAA-MM`. Evento SSE
  `{"entidade": "presenca", "acao": "entrou"|"saiu", "usuario": {id, nome}, "competencia", "empresa_id", "tipo_id"}`.
- Iniciais: primeira letra do nome + número final, se houver ("Fiscal 2" → "F2"); senão duas primeiras letras.

## 2. Importação da planilha pela tela

### Abordagens consideradas
- Comando em Python (atual): inadequado — a equipe não usa linha de comando.
- **Upload na tela Importar/Exportar, só para a carga inicial** — escolhida: a fonte é só esta planilha.
- Reimportações periódicas com mescla: fora do escopo (não há segunda fonte de dados).

### Comportamento
- Tela Importar/Exportar: botão "Enviar planilha (.xlsx)" que abre o seletor de arquivos do computador.
- Só funciona com o banco sem dados importados. Se já houver: a tela mostra o resumo da última importação e o
  botão fica desativado com o texto "A planilha de referência já foi importada."
- Durante o envio: botão desativado e mensagem "Importando… isso pode levar até um minuto."
- Valida que é o modelo da planilha de referência (abas `MM-AAAA` com blocos que começam por "EMPRESA"); caso
  contrário, mensagem em português explicando. Limite de tamanho: 20 MB; só `.xlsx`.
- Ao terminar: mostra o resumo (empresas, competências, lançamentos por situação, células ignoradas) e publica
  um evento para os outros navegadores recarregarem.
- **Só o administrador importa** (decisão da usuária): um único perfil de administrador, o usuário `fiscal1`
  (Fiscal 1). Para os demais, a área de envio não aparece e a rota responde 403 "Somente o administrador pode
  importar a planilha.". Implementação: coluna `usuarios.admin` (boolean, padrão falso), `fiscal1` com `admin=true`
  pelo `scripts/criar_usuarios.py`; o banco existente recebe a coluna por `ALTER TABLE … ADD COLUMN IF NOT EXISTS`
  no `scripts/criar_banco.py` (sem ferramenta de migração no MVP). `GET /api/me` passa a devolver `admin`.
- O comando `python -m scripts.importar_planilha` continua existindo para desenvolvimento e para recriar a base
  (`--recriar`), mas não aparece mais na tela; fica documentado no README.

### Decisões do builder
- Rota `POST /api/importar` (multipart, `python-multipart` já está nas dependências), reaproveitando
  `app/services/importador.py`; o arquivo é lido em memória/arquivo temporário e descartado.
- O resumo continua sendo gravado em `docs/ultima_importacao.md` e exibido pela tela.

## Fora do escopo
Travar célula; histórico de quem editou cada campo; importar outros modelos de planilha.

## 3. Exportar a planilha completa (aprovado pela usuária)

O sistema substitui o arquivo; o banco é a fonte da verdade e o `.xlsx` original não é alterado. Para ter "a
planilha com os dados atualizados", a tela Importar/Exportar (e o controle mensal) ganha o botão
**"Exportar planilha completa"**: um único `.xlsx` com **uma aba por competência** (nome `MM-AAAA`, da mais antiga
para a mais recente, como no original), cada aba com dois blocos — Lucro Presumido/Real e Simples Nacional —
empresas × obrigações com o texto da célula no estilo da planilha (mesma função `texto_celula` da exportação da
matriz). Nome do arquivo: `controle_fiscal_completo_AAAA-MM-DD.xlsx`. Qualquer usuário logado pode exportar.
Rota: `GET /api/exportar/completa`. Não reproduz formatação/comentários do arquivo original (fora do escopo).
