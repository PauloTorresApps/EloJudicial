# 0024. Captura dos hashes só vale até 2 minutos depois da gravação

- **Status:** Aceita
- **Data:** 2026-12-18
- **Origem:** proposta técnica aceita pelo responsável pelo projeto, a partir de uma revisão de código.
- **Complementa:** [0001](0001-sincronizacao-dos-processos.md)

## Contexto
Na primeira sincronização, o `consultarProcesso` completo não traz os hashes. Por isso, 5 s depois, a tarefa
`judicial.capturar_hashes` faz um `consultarAlteracao` em segundo plano para gravá-los (0001). Essa tarefa espera a
vez do tribunal e cede a vez às telas, então pode demorar minutos. O hash recebido é o do estado atual do processo
no tribunal, mas os dados gravados são do instante da consulta. Um documento juntado nesse meio entrava no hash
sem estar no banco, e os acessos seguintes, vendo o hash igual, nunca o baixavam.

## Decisão
`gravar_hashes` só grava o hash de um conjunto gravado há no máximo `CAPTURA_VALIDADE` (2 minutos). Um hash mais
tardio é descartado e registrado no log, e o próximo acesso ao processo sincroniza de novo por completo. A função
relê o processo com `select_for_update` e não sobrescreve um hash que já foi gravado por uma verificação mais nova.

## Motivo
Um hash que não corresponde aos dados gravados esconde alterações para sempre, até a próxima mudança no processo.
Ficar sem o hash custa só uma consulta completa a mais no próximo acesso.

## Alternativas consideradas
- **Conferir o hash capturado com os dados gravados:** descartada. O algoritmo e o conteúdo do hash são do tribunal,
  e o EloJudicial não consegue recalculá-lo.
- **Capturar os hashes antes do `consultarProcesso`:** descartada. Seriam duas requisições seguidas na mesma tela,
  o que a 0001 evita. Também deixaria a janela inversa, com uma alteração entre as duas consultas.
- **Só registrar o risco:** descartada. O efeito, um documento que nunca aparece, é grave demais para o usuário.

## Consequências
- Ainda resta uma janela de poucos segundos entre a gravação e a captura. Ela é aceita, como na 0001.
- Com o ritmo do tribunal reduzido (0006), a captura pode passar dos 2 minutos com mais frequência. Nesse caso, o
  próximo acesso faz a consulta completa em vez do `consultarAlteracao`.
