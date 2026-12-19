# 0027. Reabrir o processo com a última seleção ingerida

- **Status:** Aceita
- **Data:** 2026-12-18
- **Origem:** proposta técnica aceita, a partir de um processo em que um documento marcado à mão ficou fora da nova ingestão

## Contexto

A tabela de eventos marcava os documentos sempre pela regra do sistema: o tipo local (`TipoDocumentoMarcado`) ou,
no processo baixado, o começo e o fim (0021). A síntese usa só a última ingestão (sintese/docs/0018), e cada
ingestão leva a seleção inteira. Assim, quem reabria o processo para acrescentar um documento recebia de novo a
marcação padrão. Tudo o que tinha marcado ou desmarcado à mão se perdia, sem aviso. Um documento marcado à mão na
primeira ingestão (um ofício citado por outra peça) saiu da síntese desse jeito, e o mesmo pode ocorrer em qualquer
processo.

## Decisão

- Ao reabrir um processo que o usuário já ingeriu, vêm marcados os documentos do **lote mais recente** dele para o
  processo, terminado ou não. Nos eventos registrados **depois** da criação do lote, vale a regra de sempre: tipo
  ou processo baixado.
- A seleção sugerida pela síntese (`?marcar=sugestao`, 0019 e 0022) continua com prioridade.
- `?marcar=tipo` volta à regra de sempre. A tela traz o aviso "Marcados os N documentos da sua última ingestão" e o
  botão "Usar a seleção pelo tipo". O "Atualizar" mantém a escolha.
- Lote sem nenhum documento na tabela atual fica sem efeito, e vale a regra de sempre.
- O `judicial` continua sem depender da ingestão. A ingestão registra em `selecao_documentos` a função que informa
  a última seleção (`registrar_selecao_anterior`, em `IngestaoConfig.ready`). A implementação fica em
  `ingestao/selecao.py`.

## Motivo

A última ingestão é a escolha mais recente do usuário para aquele processo. Repeti-la evita que a reingestão
descarte, sem querer, o que ele marcou ou desmarcou. A regra de sempre continua valendo onde o usuário ainda não
escolheu, nos eventos novos. A solução vale para qualquer processo e qualquer tipo de documento, sem acrescentar
tipos à lista padrão.

## Alternativas consideradas

- **Acrescentar à lista padrão o tipo que faltou:** resolve só aquele tipo. Foi o que se fez com o Ofício (0025),
  mas não protege o que for marcado à mão.
- **Lembrar a seleção da tela no cache:** some com o prazo da senha e não reflete o que foi de fato ingerido.
- **Usar o lote vigente da síntese (o último terminado):** com uma ingestão ainda em andamento, a tela voltaria à
  seleção anterior a ela, que o usuário acabou de trocar.
- **Fixar os eventos novos pelo maior evento do lote:** os eventos entre o último documento ingerido e a ingestão,
  que o usuário viu e não quis, voltariam marcados. A data de criação do lote separa melhor o que ele já viu.

## Consequências

- A reingestão para acrescentar um documento passa a ser só marcar o que falta.
- Um evento registrado antes da ingestão, mas que a tela ainda não mostrava (sincronização desatualizada), é tratado
  como já visto: seus documentos vêm desmarcados, e o usuário os marca à mão.
- O lote mais recente com erro de download continua sendo a última escolha: os documentos com erro vêm marcados, e
  a nova ingestão os pede de novo.
