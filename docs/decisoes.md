# Decisões técnicas

- **Python 3.15.2** (`py -3.15`): todos os pacotes de `requirements.txt` instalaram sem problemas, então não foi preciso usar o 3.13.
- **PostgreSQL 18** local; driver `psycopg` 3 (`postgresql+psycopg://`).
- **pydantic-settings** lê o `.env` da raiz; a senha do banco fica só nele (ignorado pelo Git).
- **openpyxl** é o leitor de `.xlsx` usado pelo Pandas na importação da planilha.
- **Testes** usam o banco separado `controle_fiscal_test`: tabelas criadas uma vez por execução e esvaziadas (`TRUNCATE ... RESTART IDENTITY CASCADE`) entre os testes.
- **pytest.ini** silencia só o aviso de depreciação do TestClient (Starlette sugere `httpx2`); não afeta o funcionamento.
- **`/saude`** devolve o texto do erro do banco no 503; aceitável para a demonstração local.
