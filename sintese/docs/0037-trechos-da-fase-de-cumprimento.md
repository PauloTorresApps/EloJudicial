# 0037. Fase de cumprimento em trechos: marcos da execução penal e divisão por tamanho

- **Status:** Aceita
- **Data:** 2026-12-11
- **Origem:** lista de marcos e as duas regras (extinção como trecho; divisão por tamanho) propostas tecnicamente e
  aprovadas pelo responsável pelo projeto em 2026-12-11.
- **Complementa:** a tabela de fases validada no C3 (`sintese/dados/tpu_fases.toml`)

## Contexto
Na execução penal, o processo fica quase todo na fase "Cumprimento e execução": os acontecimentos que importam
(progressão, regressão, livramento...) são decisões dentro dela, não marcos de outra fase. No
5000976-87.2013.8.27.2733 (execuções 206 e 212, no outro computador), a fase foi do evento 1 ao 146, e a narrativa
de um trecho tão longo omitiu decisões. Além disso, a extinção da pena (código 973 da TPU) fica sob "Julgamento"
na árvore do CNJ e abria um ciclo de julgamento no meio da execução.

## Decisão
1. **Trechos por marco** (tabela `[trechos.cumprimento]`): na fase de cumprimento, o movimento com um destes códigos
   (ou descendente) abre um trecho novo da mesma fase, com estado e redação próprios: progressão de regime (1002),
   regressão (1014), unificação e soma de penas (12144), unificação de execuções (12736), livramento condicional
   concedido (819) e revogado (1004), suspensão condicional da pena concedida (1017) e revogada (1016), prisão
   domiciliar (12148), conversão da pena (821), indulto (11554), comutação (11415) e extinção da pena ou da
   punibilidade (973 e filhos). Ficam dentro do trecho: homologação de cálculo, remição, detração, saídas
   temporárias, trabalho externo, transferências, audiência de justificação e decretação de prisão.
2. **A regra de trecho vem antes da de fase:** a extinção abre trecho do cumprimento, não ciclo de julgamento.
3. **Divisão por tamanho:** um trecho com mais de 40 eventos com peça (documento não formal) é dividido em partes
   iguais ("continuação"), para não sobrar um pedaço de um ou dois eventos antes de um marco.
4. **Registro:** `Fase.trecho` ("desde a progressão de regime, evento 89" ou "continuação"; migração 0017) e as
   origens "marco de trecho" e "divisão por tamanho". O nome da fase em todas as telas e no texto enviado ao modelo
   traz o trecho: "Cumprimento e execução (desde a progressão de regime, evento 89), eventos 89 a 110". O ciclo
   continua contando as voltas à fase (depois de uma reativação), não os trechos.

## Motivo
Cada trecho é redigido com o estado do anterior, como uma fase: com menos eventos, a redação cobre tudo e cita
melhor. Os marcos escolhidos são as decisões que mudam a forma de cumprir a pena; o limite de tamanho cobre o que
nenhum marco divide (o começo da execução, com muitos pedidos e cálculos).

## Alternativas consideradas
- **Só os marcos, sem limite de tamanho:** descartada; no 5000976, o trecho do evento 1 ao 88 continuaria longo.
- **Fases novas (tipos "progressão", "regressão"...):** descartada; a fase continua sendo o cumprimento, e a tabela
  de fases validada no C3 não muda de sentido.
- **Cortar a cada 40 eventos com peça, sem igualar:** descartada; no 5000976 deixava um trecho só com os eventos
  87 e 88.

## Consequências
- No 5000976 (banco de desenvolvimento, sem gerar): trechos 1–43, 44–88 (continuação), 89–110 (progressão), 111–126 e
  127–146 (regressões), depois o encerramento e a reabertura.
- Mais trechos são mais chamadas de consolidação e redação: o custo de uma execução penal longa sobe um pouco, e a
  estimativa mostra isso.
- Vale para sínteses preparadas depois desta mudança. Na atualização (0033), a fase antiga não serve de base para
  trechos novos (a assinatura muda).
- O limite (40) e a lista ficam na tabela e são revistos no C4.
