# Publicação

## A. Rede local (um computador da equipe como servidor)

1. No computador servidor, instale conforme o README e rode:
   `.venv\Scripts\python -m uvicorn app.main:app --host 0.0.0.0 --port 8000`
2. No Firewall do Windows, permita a porta 8000 em redes **privadas**.
3. Descubra o IP com `ipconfig` e, nos outros computadores, abra `http://<IP>:8000`.
4. Antes do uso real, troque `SENHA_DEMO` e `SECRET_KEY` no `.env` (antes de criar os usuários).

Sem HTTPS: use apenas numa rede de confiança.

## B. Nuvem (Render + Neon, planos gratuitos)

O Neon guarda o banco PostgreSQL; o Render roda a aplicação a partir do GitHub.

1. **Neon:** crie um projeto e copie a *connection string* (começa com `postgresql://`), com a opção
   *Connection pooling* **desligada**. Ela contém a senha do
   banco: não envie por mensagem e não grave em arquivo do projeto.
2. **Render:** *New → Web Service*, conecte o repositório, escolha a **mesma região do Neon** (ex.: Ohio) e preencha:

| Campo | Valor |
|---|---|
| Runtime | Python 3 |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `python -m scripts.criar_banco && python -m scripts.criar_usuarios && uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
| Instance Type | Free |

3. Em **Environment**, crie as variáveis **antes do primeiro deploy**:

| Variável | Valor |
|---|---|
| `DATABASE_URL` | a connection string do Neon, colada como veio |
| `SECRET_KEY` | texto longo e aleatório (botão *Generate*) |
| `SENHA_DEMO` | uma senha forte; **não** use a do exemplo num endereço público |
| `PYTHON_VERSION` | `3.13.7` |
| `TZ` | `America/Sao_Paulo` (sem isto, horários e "Atrasado" saem com 3 horas de diferença) |

4. Faça o deploy e abra o endereço `https://….onrender.com`. `…/saude` deve responder `ok`.
5. Entre como `fiscal1` e envie a planilha em **Importar/Exportar** (é ela que cria as obrigações e os meses).

Observações:

- A senha dos usuários é definida na criação. Mudar `SENHA_DEMO` depois não altera usuários já criados.
- No plano gratuito o serviço dorme após um tempo sem uso; o primeiro acesso demora perto de um minuto.
- Rode uma única instância (o tempo real fica na memória do processo).
- O sistema não limita tentativas de login. Com dados reais de clientes num endereço público, use senha forte
  e avalie quem pode receber o link.
- A logo fica fora do Git, então o site publicado mostra o nome em texto.
