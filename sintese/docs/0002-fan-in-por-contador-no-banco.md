# 0002. Fan-in por contador no banco, sem `chord`

- **Status:** Aceita (implementada com a síntese; status corrigido na conferência de 2026-12-09)
- **Data:** 2026-12-04
- **Origem:** plano de implementação ([planos/sintese.md](../../planos/sintese.md))

## Contexto
O MAP dispara uma tarefa por unidade, e a etapa seguinte só pode começar quando todas terminarem
(fan-in). A [ingestao/0002](../../ingestao/docs/0002-execucao-em-segundo-plano-com-celery.md)
citava `chain` e `chord` do Celery para isso. Mas o projeto tem `CELERY_TASK_IGNORE_RESULT = True`:
o estado fica no PostgreSQL
([ingestao/0004](../../ingestao/docs/0004-estado-no-postgresql-mensagens-so-com-ids.md)).

## Decisão
- Cada execução guarda no banco quantas unidades faltam. Ao terminar (com sucesso ou falha
  definitiva), a tarefa de uma unidade decrementa o contador numa transação com
  `select_for_update`; a que levar o contador a zero enfileira a etapa seguinte, em
  `transaction.on_commit`.
- A transição de estado da execução é única: uma restrição no banco impede que duas tarefas
  concorrentes avancem a mesma execução duas vezes.

## Alternativas consideradas
- **`chord`:** exige o backend de resultados do Celery, uma segunda fonte de verdade que a
  ingestao/0004 recusou.
- **`chain`:** passa os resultados pela fila, com a mesma restrição, e não cobre o fan-out.

## Consequências
- Reexecutar uma unidade é atualizar o banco e enfileirar de novo, como na ingestão.
- O modo eager dos testes não reproduz a corrida entre workers: os testes de fan-in simulam a
  concorrência explicitamente.
