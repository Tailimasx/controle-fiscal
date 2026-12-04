# Controle Fiscal Compartilhado

Aplicação web para a equipe fiscal acompanhar junta, em tempo real, as obrigações de cada empresa, mês a mês.
Substitui as planilhas mensais de cada fiscal por uma base única: várias pessoas editam ao mesmo tempo sem apagar
o trabalho umas das outras.
Feita com Python, FastAPI, SQLAlchemy, PostgreSQL, Pandas e HTML + JavaScript (sem Node).

Projeto idealizado e conduzido por Tainá Lima, com o código desenvolvido com o Claude Code. Fiquei responsável
pelos requisitos, decisões, testes de qualidade e publicação.

Versão publicada (dados fictícios; o primeiro acesso pode demorar cerca de um minuto):
https://controle-fiscal-2hw3.onrender.com

## O que o sistema faz

- **Controle mensal:** matriz de empresas × obrigações, por competência e regime, com cores por situação.
  Permite abrir um mês novo (copia a carteira do anterior), incluir e retirar empresas do mês.
- **Edição simultânea segura:** campos diferentes são juntados; no mesmo campo, a segunda pessoa recebe o
  aviso de conflito e escolhe o valor. Em lançamentos e empresas, nada é sobrescrito em silêncio.
- **Tempo real:** mudanças aparecem nas outras telas, com indicador de conexão e aviso "em uso" na célula.
- **Painel, Lançamentos, Empresas e Obrigações:** totais, filtros, cadastros e vencimentos.
- **Importar/Exportar:** carga inicial da planilha (administrador) e exportação em `.xlsx` e `.csv`.

## Instalação do zero (Windows)

Pré-requisitos: Python 3.13 ou superior (desenvolvido com 3.15) e PostgreSQL 18 rodando.

```powershell
git clone https://github.com/Tailimasx/controle-fiscal.git
cd controle-fiscal
py -3.15 -m venv .venv          # ou py -3.13
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
```

Edite o `.env`: troque `<senha>` pela senha do seu PostgreSQL e `SECRET_KEY` por um texto longo e aleatório.
O `.env` nunca vai para o Git.

```powershell
.venv\Scripts\python -m scripts.criar_banco       # cria o banco do DATABASE_URL e as tabelas
.venv\Scripts\python -m scripts.criar_usuarios    # cria os usuários de demonstração
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

Abra http://127.0.0.1:8000. No dia a dia, basta dar dois cliques em `iniciar.bat` (fechar a janela desliga).

A logo da empresa não está no repositório; sem o arquivo em `app/static/img/`, aparece o nome em texto.

## Usuários de demonstração

| Login | Perfil |
|---|---|
| `fiscal1` | administrador (pode importar a planilha) |
| `fiscal2`, `fiscal3`, `fiscal4` | usuário |

Senha inicial: o valor de `SENHA_DEMO` no `.env` (padrão `fiscal123`, só para uso local). Para testar o uso
simultâneo no mesmo computador, use janelas anônimas ou navegadores diferentes.

## Importar a planilha

Entre como `fiscal1`, abra **Importar/Exportar** e envie o `.xlsx` da planilha de referência (até 20 MB).
A importação é a carga inicial: só funciona com o banco sem dados importados. É ela que cria as obrigações e os
meses, então faça-a logo depois de instalar. A planilha não vai para o Git.

Para desenvolvimento (inclusive recriar a base):

```powershell
.venv\Scripts\python -m scripts.importar_planilha "<arquivo.xlsx>" [--recriar]
```

## Testes

Crie o banco de testes uma vez (`CREATE DATABASE controle_fiscal_test;` pelo pgAdmin ou `psql`) e rode:

```powershell
.venv\Scripts\python -m pytest
```

Os testes usam o banco `TEST_DATABASE_URL`, nunca o banco real. Com o sistema no ar, o teste de 4 usuários
gravando ao mesmo tempo é:

```powershell
.venv\Scripts\python -m scripts.teste_simultaneo --url http://127.0.0.1:8000
```

Resultado registrado em [docs/teste_simultaneo.md](docs/teste_simultaneo.md).

## Estrutura de pastas

```
app/
  main.py, config.py, db.py, models.py, schemas.py, auth.py, deps.py
  routers/     rotas da API e das páginas
  services/    concorrência, eventos (tempo real), presença, importação, exportação, consultas, situação
  templates/   telas (Jinja2)
  static/      css, js e imagens
scripts/       criar banco e usuários, importar planilha, teste simultâneo
tests/         testes automáticos (pytest)
docs/          decisões, publicação, teste simultâneo, especificações
```

## Implementado, preparado e futuro

| Implementado | Preparado na arquitetura | Possibilidade futura |
|---|---|---|
| Importação da planilha | Permissões (já há usuários, sessão e administrador) | Relatórios gerenciais e por colaborador |
| Controle mensal e demais telas | Histórico (autor, data e versão em cada registro) | Auditoria avançada |
| Proteção contra edição simultânea e "Atrasado" por dia de vencimento | Alertas (o dia de vencimento já é cadastrado) | Notificações e alertas |
| Tempo real (SSE) e aviso "em uso" | Vários processos (trocar o distribuidor de eventos) | Power BI, OneDrive/SharePoint |
| Exportação `.xlsx` e `.csv` | Migrações de banco (Alembic) | Outros modelos de planilha e integrações |

## Mais informações

- [Publicação (rede local e nuvem)](docs/publicacao.md)
- [Decisões técnicas](docs/decisoes.md)

## Limites conhecidos

- Um único processo do servidor (o tempo real e o aviso "em uso" ficam na memória).
- Na rede local, o navegador limita a 6 conexões por endereço: evite abrir muitas abas do sistema.
- A tela Obrigações não tem aviso de conflito: se duas pessoas mudam o mesmo campo, vale a última gravação.
- O layout no celular precisa melhorar.
