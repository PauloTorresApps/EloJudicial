# 0023. Trava do processo com dono e renovada enquanto a sincronização roda

- **Status:** Aceita
- **Data:** 2026-12-18
- **Origem:** proposta técnica aceita pelo responsável pelo projeto, a partir de uma revisão de código.
- **Complementa:** [0004](0004-validade-e-fila-de-sincronizacao.md), [0005](0005-tela-nao-espera-o-tribunal.md) e
  [0006](0006-ritmo-adaptativo-do-limitador.md)

## Contexto
Um processo é sincronizado por uma tela, uma verificação ou a fila de cada vez, com uma trava no cache
(`mni:sincronizando:...`) de 5 minutos. A fila roda em `limitador.segundo_plano()`, que espera até 30 minutos por
requisição, e o ritmo adaptativo (0006) pode impor intervalos de até 1 hora entre as requisições. Nesses casos a
trava expirava no meio da sincronização, e uma tela ou verificação sincronizava o mesmo processo junto, com
requisições duplicadas ao tribunal. Além disso, quem terminava apagava a trava sem conferir de quem era, e podia
liberar a trava que outro tinha pegado depois.

O limitador tinha o mesmo problema com a trava do tribunal: a espera do intervalo acontecia com a trava tomada, e
podia passar dos 5 minutos de validade dela.

## Decisão
- **Trava do processo** (`sincronizacao._trava_processo`): guarda um token. Enquanto o bloco roda, uma thread
  renova a trava a cada `RENOVAR_TRAVA_PROCESSO` (60 s), desde que ela continue nossa. Na saída, só o dono a apaga.
  A validade continua de 5 minutos: se o processo morrer, a trava expira sozinha.
- **Trava do tribunal** (`limitador.vez_do_tribunal`): a espera do intervalo é feita em trechos de até
  `RENOVAR_TRAVA` (60 s), renovando a trava antes de cada um. Se ela tiver sido perdida assim mesmo, a requisição
  desiste com `TribunalOcupado` em vez de sair junto com a de outro processo.
- A marca da última requisição (`mni:ultima`) passa a valer 10 vezes o maior intervalo entre o de antes e o de
  depois da resposta. Antes, um Retry-After longo durava só o que valia o intervalo antigo.

## Motivo
A regra do projeto é nunca disparar requisições juntas ao MNI: o TJTO bloqueia por IP. Uma validade fixa maior
não resolve, porque o tempo da sincronização depende do ritmo do tribunal e não tem um teto seguro. Com uma
validade longa, uma trava de processo morto também prenderia o processo por muito tempo.

## Alternativas consideradas
- **Validade da trava acima do pior caso (30 min por requisição, vezes as requisições):** descartada. A trava de
  um worker morto prenderia o processo por horas, e o pior caso muda com o ritmo adaptativo.
- **Renovar dentro do laço de espera do limitador:** descartada. Acoplaria o limitador às travas da sincronização,
  e não cobriria o tempo da própria requisição.
- **Esperar o intervalo antes de pegar a trava do tribunal:** descartada. Outro processo poderia passar na frente
  e requisitar no meio do intervalo.

## Consequências
- Cada sincronização roda com uma thread de renovação a mais, que acorda uma vez por minuto.
- Uma trava perdida apesar da renovação (ex.: Redis reiniciado) faz a sincronização seguir. O registro no log
  ("Trava ... perdida") mostra quando isso acontece.
