# 0001. Pipeline da síntese: etapas determinísticas e etapas com LLM, em map-reduce

- **Status:** Aceita (implementada com a síntese; status corrigido na conferência de 2026-12-09)
- **Data:** 2026-12-04
- **Origem:** plano de implementação ([planos/sintese.md](../../planos/sintese.md))

## Contexto
O usuário quer uma síntese cronológica do processo a partir dos documentos que ingeriu. Um
processo pode ter centenas de peças, muito além do contexto de um modelo, e a ordem e a identidade
dos atos precisam ser confiáveis: uma síntese que inverte a ordem de duas decisões ou cita uma peça
inexistente é pior que nenhuma.

## Decisão
- **Map-reduce.** Cada documento (ou trecho de documento longo) vira uma unidade, analisada
  isoladamente pela LLM (MAP, extração estruturada). As extrações são reunidas por fase do processo
  e consolidadas (REDUCE) em estado, delta e narrativa com citações.
- **O que é determinístico não passa pela LLM** (regra R1): fonte dos dados, índice, ordem,
  unidades, fases, vigência, estado, verificação e execução. A LLM só extrai, vincula o que as
  regras não resolvem e redige.
- **A ordem e a identidade vêm dos metadados do tribunal**, nunca de datas extraídas pela LLM.
- **Toda saída é verificada** por regras (citação inexistente, decisão não ingerida, ordem da
  narrativa etc.) e a síntese só vale depois de confirmada pelo dono
  ([0003](0003-confirmacao-como-estado-persistido.md)).

## Alternativas consideradas
- **Mandar o processo inteiro num prompt de contexto longo:** custo alto, sem reaproveitamento entre
  execuções, e a ordem e as citações dependeriam do modelo.
- **RAG (busca por trechos semelhantes):** serve para perguntas pontuais, não para uma narrativa que
  precisa cobrir todos os atos na ordem.
- **Frameworks de agentes:** mais uma camada para operar; o pipeline é fixo e cabe em tarefas do
  Celery (regra R11).

## Consequências
- O pipeline é uma sequência de tarefas do Celery na fila `ia`, com o estado no PostgreSQL
  ([ingestao/0004](../../ingestao/docs/0004-estado-no-postgresql-mensagens-so-com-ids.md)).
- Um teste de arquitetura garante que as etapas determinísticas não importam a camada de LLM.
