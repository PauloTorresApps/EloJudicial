# 0039. Peça sobre ato excluído ou cancelado é contexto, resolvida sem o modelo

- **Status:** Aceita
- **Data:** 2026-12-11
- **Origem:** observação do responsável pelo projeto sobre a execução 38 (5000976-87.2013.8.27.2733). Para ele,
  esses casos nem deveriam chegar a virar alerta. A solução é uma proposta técnica.
- **Complementa:** [0038](0038-peca-que-trata-do-contexto-do-processo.md)

## Contexto
A peça 37.1 diz: "Tendo em vista que o despacho de evento 35 fora anexado por equivoco, excluo dos autos." O
evento 35 ficou no processo sem documento, e o evento 36 registra o cancelamento. A camada 4 só podia escolher
entre os 8 documentos anteriores mais próximos, e nenhum era o do evento 35. O modelo respondeu "indeterminado", e
a peça virou aviso, embora o próprio texto explique tudo e o episódio não afete o rito.

## Decisão
1. **Pelas regras, antes do modelo:** quando o começo de uma peça cita um ou mais eventos anteriores ("evento 35"),
   todos existem no processo e nenhum tem documento, a peça é registrada como "contexto". Ela não vai ao modelo e
   não gera alerta. O motivo gravado diz "Cita o evento 35, sem documento nos autos (excluído ou cancelado);
   resolvida pelas regras". Se algum evento citado tem documento, a escolha continua com o modelo.
2. **No modelo:** o prompt padrão e a descrição do esquema (versão 3) dizem que a peça sobre um ato que não existe
   mais nos autos (excluído, cancelado, juntado por equívoco) é "contexto". O prompt pede que o modelo leia o que a
   peça diz. Isso cobre o caso em que a peça não cita o número do evento.

## Motivo
O texto da peça resolve o caso sozinho. Mandá-lo ao modelo gasta e arrisca um aviso falso. Trocar o modelo não
resolveria tudo, porque o documento certo nem estava entre as opções.

## Alternativas consideradas
- **Só trocar o modelo do perfil `sintese-vincular` por um maior:** não descartada, mas deixada para depois. Encarece
  a etapa, que já é cerca de 40% do custo de uma síntese, e a regra resolve este caso sem custo. Pode ser testada
  depois nas indeterminadas que sobrarem.
- **Ligar a peça ao movimento do evento 35:** descartada por ora. O vínculo hoje é entre documentos, e o ganho para a
  síntese é pequeno.

## Consequências
- Na execução 38, a regra resolveria só a 37.1, sem mudar nenhuma outra peça.
- Vale para as sínteses geradas depois de reiniciar o `worker-ia`. Num perfil ajustado no admin, a regra nova do
  prompt precisa ser acrescentada à mão. O prompt do banco de desenvolvimento foi atualizado.
