# Teste de acesso simultâneo

Executado em 04/12/2026 com `python -m scripts.teste_simultaneo --rodadas 10`, contra um servidor local com um
banco novo (instalado do zero) e a planilha de referência importada.

Cada rodada dispara, ao mesmo tempo, 4 usuários: (1) cada um no seu lançamento; (2) os quatro no mesmo
lançamento, em campos diferentes; (3) os quatro no mesmo campo. Quatro conexões de tempo real contam os avisos.

```
Servidor: http://127.0.0.1:8002
Usuários simultâneos: 4 | rodadas: 10 | tempo: 6.9 s
gravadas: 90
mescladas com a gravação de outra pessoa: 30
conflitos avisados (nada gravado): 30
sobrescritas silenciosas: 0
eventos em tempo real: 360/360
RESULTADO: APROVADO
```

Leitura: nenhuma gravação aceita foi perdida; nas disputas pelo mesmo campo, uma pessoa grava e as outras três
recebem o aviso; as quatro telas receberam todos os avisos.

## No site publicado (Render + Neon)

Executado em 04/12/2026 contra https://controle-fiscal-2hw3.onrender.com, com 5 rodadas.

```
Usuários simultâneos: 4 | rodadas: 5 | tempo: 60.9 s
gravadas: 45
mescladas com a gravação de outra pessoa: 15
conflitos avisados (nada gravado): 15
sobrescritas silenciosas: 0
eventos em tempo real: 180/180
RESULTADO: APROVADO
```
