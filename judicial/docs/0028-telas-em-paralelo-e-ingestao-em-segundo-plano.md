# 0028. Telas em paralelo (gunicorn com threads) e ingestão em segundo plano

- **Status:** Aceita
- **Data:** 2026-12-18
- **Origem:** escolha do responsável pelo projeto, entre as questões em aberto da
  [0004](0004-validade-e-fila-de-sincronizacao.md) (pendência A5)
- **Complementa:** [0004](0004-validade-e-fila-de-sincronizacao.md)

## Contexto
A 0004 deixou quatro questões de infraestrutura em aberto. Perguntado sobre quais incomodam no uso, o responsável
pelo projeto apontou duas:
- **telas que travam juntas:** em produção, o gunicorn tem 3 processos sem threads. Cada tela que espera o tribunal
  prende um processo, e três telas esperando deixam o EloJudicial inteiro sem responder;
- **a ingestão atrapalha as telas:** o download dos documentos disputava a vez do tribunal com as telas em pé de
  igualdade. A fila de sincronização e a captura dos hashes já cediam a vez às telas desde a 0004; a ingestão
  tinha ficado de fora.

As outras duas questões (fila Celery própria para a sincronização e quantas partes mostrar na lista) não
incomodam e ficam como estão.

## Decisão
1. **Gunicorn com threads:** `--workers 3 --threads 8` (`Dockerfile`), 24 requisições ao mesmo tempo. Uma tela
   esperando o tribunal ocupa só uma thread.
2. **Ingestão em segundo plano:** o download (`ingestao.tasks.ingerir_lote`) roda em `limitador.segundo_plano()`,
   como a fila de sincronização. Não pega a vez do tribunal enquanto houver uma tela esperando, e espera pela vez
   até 30 minutos (antes, 3 minutos), para ceder não virar falha.

## Motivo
- O código já guardava as travas e o estado compartilhado no Redis e no banco, sem depender da memória do processo:
  as threads não mudam o comportamento. O Django abre uma conexão ao banco por thread.
- Com threads, o `timeout` do gunicorn deixa de cortar a requisição longa (passa a só conferir se o processo está
  vivo). A espera da tela continua limitada pelo limitador (20 s pela vez do tribunal), pelo tempo de cada
  requisição ao MNI (60 s) e pelo nginx (120 s). Antes, uma tela que passava de 30 s fazia o gunicorn matar o
  processo inteiro, com as outras requisições que ele atendia.
- A prioridade da tela sobre o segundo plano já era a regra da 0004. Quem abre um processo está esperando na
  frente da tela; o download pode esperar alguns segundos a mais.

## Alternativas consideradas
- **Mais processos, sem threads (ex.: `--workers 12`):** cada processo carrega o Django inteiro na memória, e
  ainda bastariam 12 telas esperando para travar o site.
- **Worker assíncrono (gevent, eventlet):** exigiria rever as bibliotecas de rede e banco para a troca de
  contexto cooperativa. As threads resolvem o problema sem isso.
- **Deixar a ingestão disputar a vez:** o usuário que acabou de pedir a ingestão espera o download de qualquer
  jeito. Quem abre um processo fica com a tela parada.

## Consequências
- Verificado com o gunicorn deste projeto: com uma requisição de 3 s em andamento, outra respondeu em 0,17 s com
  threads e em 2,9 s sem elas.
- Em desenvolvimento nada muda nas threads: o `runserver` (`compose.override.yaml`) já atende cada requisição numa
  thread. Lá, o que fazia as telas esperarem juntas era a vez do tribunal, que agora a ingestão cede.
- Até 24 conexões do servidor web ao Postgres (o padrão aceita 100), reaproveitadas por 60 s (`CONN_MAX_AGE`).
- Num período de muitas telas, a ingestão demora mais. Ela só falha se ficar 30 minutos sem a vez.
- Vale em produção depois de reconstruir a imagem do `web` (`docker compose -f compose.yaml up -d --build web`).
