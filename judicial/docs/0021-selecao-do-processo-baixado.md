# 0021. Processo baixado: vêm marcados os documentos do começo e do fim

- **Status:** Aceita
- **Data:** 2026-12-11
- **Origem:** escolha do responsável pelo projeto. A ideia, os dois critérios (baixa definitiva; o fim começa no
  julgamento) e o limite (só a marcação automática) são dele; os detalhes são uma proposta técnica aceita.

## Contexto
Num processo já baixado, ler todos os documentos custa caro e pouco acrescenta. O que importa é como começou
(inicial, denúncia) e como terminou (sentença, acórdão, extinção, trânsito). Na tela de ingestão, os documentos
vinham marcados só pelo tipo, ao longo do processo inteiro.

## Decisão
1. **Só a marcação automática muda.** A síntese e a ingestão continuam iguais, e o usuário marca ou desmarca o que
   quiser antes de ingerir.
2. **Quando vale:** a situação do processo é "Baixado" e a **última** baixa (TPU 22) é definitiva. Baixa por
   migração (ao SEEU), remessa ou redistribuição não encerra o processo, que continua em outro lugar. Precisa haver
   um julgamento (TPU 193 e descendentes: sentença, acórdão, extinção, com ou sem mérito) antes da baixa.
3. **O que vem marcado:**
   - **começo:** os documentos do primeiro evento com documentos, pelo tipo;
   - **fim:** do **primeiro** julgamento antes da baixa em diante, os documentos marcados pelo tipo e todos os
     documentos dos eventos de julgamento. Começar no primeiro, e não no último, traz a sentença junto com os
     embargos, o recurso e o acórdão que a seguem.
4. **Na tela:** uma linha diz o que veio marcado ("Processo baixado (baixa definitiva no evento N): vêm marcados X
   documentos do começo e Y do fim, do julgamento no evento M em diante. Marque outros, se precisar."). Quando o
   processo está baixado mas a regra não vale, a linha diz por quê, e fica a seleção pelo tipo.
5. A sugestão da atualização da síntese ([0019](0019-selecao-sugerida-para-atualizar-a-sintese.md)) continua tendo
   prioridade.
6. A tabela fica em `judicial/dados/processo_baixado.toml`. A lista de julgamentos foi gerada da árvore da TPU da
   síntese, e um teste confere que ela continua igual. O `judicial` não importa a síntese.

## Motivo
A redução cai onde o custo está, na leitura das peças, sem tirar do usuário a palavra final sobre o que ler.

## Alternativas consideradas
- **A síntese pular documentos sozinha:** descartada pelo responsável. A decisão fica na marcação, à vista do usuário.
- **O fim começar no último julgamento:** descartada. Um acórdão que reforma a sentença ficaria sem ela.
- **Valer para qualquer baixa:** descartada. No 5000976-87.2013.8.27.2733, a baixa do evento 147 foi por migração ao
  SEEU, e o processo foi reativado no 149.
- **O `judicial` ler a árvore da TPU da síntese:** descartada para não inverter a dependência entre os módulos.

## Consequências
- O único processo baixado deste banco (o 5000976-87.2013.8.27.2733) não tem julgamento na própria execução: a
  sentença do evento 1 é uma cópia da ação penal. A tela mantém a seleção pelo tipo e diz o motivo.
- Se a TPU for regerada, a lista de julgamentos precisa ser gerada de novo (o teste avisa).
- A síntese de um processo baixado lida assim terá lacunas no meio. As decisões não lidas aparecem como já aparecem
  hoje para documentos não ingeridos.
