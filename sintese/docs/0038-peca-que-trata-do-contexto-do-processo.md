# 0038. Peça que trata do contexto do processo não é ligação indeterminada

- **Status:** Aceita
- **Data:** 2026-12-11
- **Origem:** observação do responsável pelo projeto sobre a execução 37 (5000976-87.2013.8.27.2733); a solução é
  uma proposta técnica.
- **Complementa:** a camada 4 da vinculação (resíduo por LLM, `sintese/residuo.py`)

## Contexto
Na camada 4, o modelo dizia a que peça anterior uma peça responde. Podia responder "vinculado", "sem_vinculo"
(a peça não se refere a nada anterior, como a petição inicial) ou "indeterminado". Na execução 37, 22 peças
ficaram "indeterminadas", e cada uma virou o aviso "o modelo de IA não conseguiu dizer a que peça anterior ela se
refere". Esse aviso tira 5 pontos do escore e soa como falha da síntese.

Conferindo as peças, o responsável viu que muitas não respondem a uma peça. Elas tratam da situação geral do
processo:
- as decisões e a sentença da ação penal copiadas no evento 1;
- os despachos que só impulsionam o processo;
- a petição do evento 148, que comunica a prisão em cumprimento de um mandado. Os mandados (eventos 20, 39 e 98)
  nem foram lidos, mas o fato já estava nos autos.

Nenhuma das três respostas servia, e o modelo escolhia "indeterminado".

## Decisão
1. Nova resposta **"contexto"**: a peça trata da situação geral do processo ou de um fato já registrado nos autos,
   sem responder a uma peça específica entre os candidatos. Ela fica registrada (`ResiduoVinculo.Situacao.CONTEXTO`,
   migração 0018), não gera alerta, e a tela de progresso mostra "Trata da situação do processo, sem responder a
   uma peça específica".
2. **"indeterminado" fica só para a dúvida de verdade**: a peça responde a uma peça específica, mas não dá para
   dizer qual. O aviso passa a dizer isso ("ela responde a uma peça anterior, mas o modelo de IA não conseguiu dizer
   qual entre as mais próximas; confira a que ela se refere").
3. O esquema (versão 2 da resposta) e o prompt padrão do perfil `sintese-vincular` explicam a nova resposta com
   exemplos. No banco de desenvolvimento, o prompt do perfil ainda era o padrão e foi atualizado. Num perfil já
   ajustado no admin, a regra precisa ser acrescentada à mão. A descrição do esquema, enviada em toda chamada, já
   explica a resposta.

## Motivo
O aviso deve apontar o que o leitor precisa conferir. Uma peça que trata do contexto não tem nada a conferir.
Tratá-la como falha poluía a lista de alertas e zerava o escore de processos longos.

## Alternativas consideradas
- **Rebaixar todo "indeterminado" a informação, sem resposta nova:** descartada. Esconderia também as dúvidas reais
  (uma resposta que não diz a qual peça responde).
- **Usar "sem_vinculo" para esses casos:** descartada. Misturaria "não há nada antes" (a inicial) com "há um
  contexto, mas não uma peça".
- **Pôr mais candidatos, ou incluir os documentos não lidos (como os mandados):** descartada por ora. Encarece toda
  ligação, e o documento não lido não tem resumo para o modelo escolher.

## Consequências
- Vale para as sínteses geradas depois da mudança (reiniciar o `worker-ia`). As já geradas mantêm os avisos.
- O peso do aviso no escore (5 pontos) continua até o C4.
