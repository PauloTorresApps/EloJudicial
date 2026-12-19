# 0058. Na ligação pelo modelo, os documentos do evento citado vêm primeiro

- **Status:** Aceita
- **Data:** 2026-12-18
- **Origem:** proposta técnica aceita pelo responsável pelo projeto (pendência A6, terceira proposta)
- **Complementa:** [0040](0040-documentos-citados-e-nao-ingeridos.md)

## Contexto
A camada 4 da ligação manda ao modelo até 8 candidatos: os propostos pelas regras processuais e os documentos
anteriores mais próximos. A petição 81.1 do 5000976-87.2013.8.27.2733 cita "o cálculo juntado no evento 74". Num
processo longo, o evento citado pode estar além dos 8 mais próximos, e o modelo não tem como escolhê-lo.

## Decisão
`vinculos.candidatos_do_residuo` põe primeiro os documentos não formais anteriores dos eventos que o texto da peça
cita ("evento 74", "eventos 12 e 13"), pela mesma leitura do "evento N" da 0040 (`citados.eventos_citados`).
Depois vêm os propostos pelas regras processuais e os anteriores mais próximos, até o limite de 8.

## Motivo
A citação do evento no texto é a indicação mais forte de a que a peça se refere. Com o documento citado entre os
candidatos, o modelo escolhe pelo texto em vez de responder `indeterminado`.

## Alternativas consideradas
- **Ligar direto ao documento do evento citado, sem o modelo:** a peça pode citar o evento só de passagem (o
  histórico do processo), e o tipo da relação continuaria desconhecido. A escolha fica com o modelo, mas entre os
  candidatos certos.
- **Aumentar o limite de candidatos:** mais custo em toda peça, e o evento citado ainda podia ficar de fora.

## Consequências
- A ligação não tem cache: a nova ordem não refaz nada nem custa mais.
- Um evento citado com muitos documentos pode ocupar todos os 8 lugares. É o caso raro, e os documentos dele são os
  que a peça indicou.
