# Decisões técnicas

- **Python 3.15.2** (`py -3.15`): todos os pacotes de `requirements.txt` instalaram sem problemas, então não foi preciso usar o 3.13.
- **PostgreSQL 18** local; driver `psycopg` 3 (`postgresql+psycopg://`).
- **pydantic-settings** lê o `.env` da raiz; a senha do banco fica só nele (ignorado pelo Git).
- **openpyxl × Pandas na importação**: a planilha é lida célula a célula com openpyxl, porque só ele informa o formato da célula (data × número) e os comentários; o Pandas só monta o resumo por aba. Avisos do openpyxl sobre validações/filtros da planilha são silenciados na leitura. Cada bloco é lido só até a última coluna que tem valor de verdade, descoberta em `aba._cells` (atributo interno do openpyxl com as células lidas do arquivo): algumas abas têm formatação até a coluna 16384 e percorrer o retângulo inteiro cria uma célula por posição e esgota a memória. Por usar esse atributo interno, o openpyxl está fixado em `requirements.txt` (3.1.5).
- **Carteira mensal**: a empresa entra na carteira de cada aba em que aparece, com o regime e o nome daquele mês; nome e regime atuais da empresa vêm da aba mais recente.
- **Chave da empresa**: CNPJ só com dígitos; sem CNPJ, o nome com espaços colapsados. O COD não serve (repete entre empresas).
- **Linhas ignoradas na importação**: a linha "MEI" (com "PARCELAMNETO" na coluna COD, sem CNPJ e sem obrigações) é rótulo de subseção; linhas sem nome de empresa são registradas no resumo; empresa repetida na mesma aba mantém a 1ª linha.
- **Reimportação** (`--recriar`): apaga só as atividades de origem IMPORTACAO; empresas, tipos e carteira são reaproveitados pela mesma chave, para os lançamentos manuais continuarem válidos. Os campos de empresa e carteira são sobrescritos com os valores da planilha: edições manuais nesses cadastros são desfeitas (o comando é para a carga inicial).
- **Testes** usam o banco separado `controle_fiscal_test`: tabelas criadas uma vez por execução e esvaziadas (`TRUNCATE ... RESTART IDENTITY CASCADE`) entre os testes.
- **pytest.ini** silencia só o aviso de depreciação do TestClient (Starlette sugere `httpx2`); não afeta o funcionamento.
- **`/saude`** devolve o texto do erro do banco no 503; aceitável para a demonstração local.
- **"Sem movimento" tolerante**: na célula de obrigação, texto cujas letras (maiúsculas) começam com "SMOV" ou são "SM" vira Sem movimento (cobre S/MOVIMWNTO, S/MOVIMENTI); "PAGO" vira Concluído. O resto não reconhecido fica Pendente, com o texto original guardado.
- **Valor em coluna sem cabeçalho** (ex.: `02-2026!S34`) não é importado; aparece na lista de ignoradas do resumo.
- **`--recriar` não remove** empresas nem linhas de carteira que deixarem de existir numa versão nova da planilha (aceito: a planilha de referência é fixa).
- **CNPJ com 12 dígitos** (`188704000130`, IGOR CARDIM PRADO - ME) é gravado como está na planilha (aceito).
- **Concorrência sem histórico**: `aplicar_edicao` recebe, opcionalmente, `vistos` (o registro como a tela o carregou) só para listar os campos que outra pessoa mudou no meio-tempo (`mesclados`); sem ele a lista fica vazia. Valores são comparados já convertidos ao tipo da coluna ("4250.00" = 4250; "" = vazio). Edição de registro excluído responde "Este lançamento foi excluído.".
