# 0028. Ajustes da primeira medição da Olhadinha com processos reais

- **Status:** Aceita
- **Data:** 2026-12-10
- **Origem:** etapa E9 da Olhadinha ([planos/olhadinha.md](../../planos/olhadinha.md), seção 9.8), sínteses reais
  autorizadas pelo responsável pelo projeto; os ajustes são proposta técnica aceita na entrega. Ajusta a
  [0024](0024-perguntas-5-e-6-e-recorte-pelo-polo.md) (ordem dos pontos de atenção) e a
  [0026](0026-verificacao-da-olhadinha-e-escore-v4.md) (critério de `polo_incompativel`), sem substituí-las.

## Contexto
Primeiras sínteses geradas depois das E2 a E8 (execuções 210 a 212, em 0016392-33.2024.8.27.2722,
0013563-11.2026.8.27.2722 e 5000976-87.2013.8.27.2733), conferidas com `conferir_olhadinha`
([0027](0027-gabarito-da-olhadinha-fora-do-git.md)).

## Decisão
1. **A situação do processo é o primeiro ponto de atenção** (`processo_suspenso_ou_extinto` no topo de [riscos]).
   No 5000976-87.2013.8.27.2733, arquivado no evento 160, ele era o nono ponto, e o limite de 5 linhas o cortava,
   deixando à vista obrigações "em aberto" de um processo arquivado.
2. **`polo_incompativel` não conta o termo de audiência** como peça "do juízo" para pedidos (`registram_pedidos`
   em `dados/verificacao.toml`): o termo registra o pedido oral da parte. Falso positivo no mesmo processo.

## Motivo
Os dois casos só apareceram com dados reais: os testes montavam poucos pontos e não tinham pedido em audiência.

## Alternativas consideradas
- **Aumentar o limite de linhas da pergunta 6:** descartada; o problema é a ordem, não a quantidade.
- **Retirar `polo_incompativel` dos pedidos:** descartada; pedido de parte atribuído a uma decisão continua sendo
  sinal de leitura errada.

## Consequências
- O alerta `polo_incompativel` já gravado na execução 212 continua lá (os alertas não são recalculados).
- Continua em aberto a audiência designada que não aparece como pendente (plano, seção 9.8).
