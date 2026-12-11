# 0029. Audiência marcada pelas movimentações do tribunal

- **Status:** Aceita
- **Data:** 2026-12-10
- **Origem:** escolha do responsável pelo projeto, a partir do caso 6 da E9 da Olhadinha
  ([planos/olhadinha.md](../../planos/olhadinha.md), seção 9.8): "a determinação do juiz está cumprida, a marcação
  foi realizada, mas a audiência está por acontecer, ainda está pendente de realização". O critério técnico é
  proposta aceita.

## Contexto
No 0013563-11.2026.8.27.2722 (execução 211), a decisão mandou incluir o processo em pauta de audiência de
instrução e julgamento, e o tribunal a designou. A consolidação registrou a ordem como **cumprida**, o que está
certo, mas a audiência, que ainda não aconteceu, não virou item pendente: o estado só tem pedidos, ordens,
medidas, obrigações e questões, e um ato futuro marcado não cabe em nenhuma dessas categorias.

## Decisão
1. **São dois fatos:** a ordem de marcar (cumprida, como o modelo registra) e a audiência (pendente até o tribunal
   registrar que foi realizada, cancelada ou não realizada).
2. **A audiência marcada sai das movimentações, sem IA** (`Quadro.audiencias`, tabela [audiencias] de
   `dados/olhadinha.toml`): o tipo pelo código TPU, descendente de 970 "Audiência" (12750 instrução e
   julgamento, 12742 custódia...); a situação pela palavra da descrição padronizada do movimento ("Audiência - de
   Instrução e Julgamento - designada"). Vale a última movimentação de cada tipo; "designada" e "redesignada"
   ficam pendentes; "realizada", "não-realizada" e "cancelada" encerram.
3. **Onde aparece:** "**Audiência marcada**: Audiência de Instrução e Julgamento, designada no evento 28" no topo
   da pergunta 3, na pergunta 5 de todos os polos e como segundo ponto de atenção da pergunta 6, logo depois da
   situação do processo. A mesma linha em todas as visões.

## Motivo
É o que o leitor precisa saber ("tem audiência marcada?") e a informação já está, padronizada, nas movimentações.
Por código, vale também para as sínteses já geradas e não gasta com o modelo.

## Alternativas consideradas
- **Instruir o modelo a registrar a audiência marcada como item pendente:** descartada; muda o prompt e a versão da
  consolidação, só vale para sínteses novas e depende da leitura do modelo para um dado que o tribunal já dá
  pronto.
- **Deixar como está** (a audiência só aparece na pergunta 4, como ordem cumprida): descartada pelo responsável.
- **Uma linha por movimentação:** descartada; o que importa é a situação atual de cada audiência.

## Consequências
- A data e a hora marcadas não aparecem: o retrato da execução (`MovimentoAnalisado`) não guarda os complementos
  do movimento. A linha cita o evento da designação; sem documento nele, diz que não localizou o documento.
- Duas audiências do mesmo tipo marcadas ao mesmo tempo aparecem como uma (a da última movimentação).
- Perícia e sessão de julgamento seguiriam a mesma ideia; ficam para quando houver caso.
