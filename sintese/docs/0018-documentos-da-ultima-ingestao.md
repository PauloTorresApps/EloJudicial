# 0018. A última ingestão terminada define os documentos da síntese

- **Status:** Aceita (implementada em 2026-12-10: `sintese/fonte.py`, `_ocorrencias` e `_lote_vigente`;
  `sintese/execucao.py`, `ingestao_mudou`)
- **Data:** 2026-12-10
- **Origem:** no processo 5000976-87.2013.8.27.2733, o responsável pelo projeto ingeriu 92 documentos
  (20:11), desmarcou 36 e ingeriu de novo (56 documentos, 20:14), e gerou a síntese pelo ponto de vista do
  autor. A execução 12 foi preparada com os 92: os desmarcados continuavam valendo pela ingestão anterior.
  Ele a interrompeu e aprovou a regra abaixo.

## Contexto
Cada ingestão (`ingestao.LoteIngestao`) nasce dos toggles marcados na tabela de eventos. A fonte juntava os
arquivos de **todas** as ingestões do usuário no processo e escolhia, para cada documento, o mais recente com
texto. Desmarcar um documento numa ingestão nova não o tirava da síntese, embora o toggle diga "Remover da
ingestão".

## Decisão
- Os documentos da síntese são os da **última ingestão terminada** do usuário no processo: o lote mais recente
  sem arquivo na fila, baixando ou no OCR (`pendente`, `baixando`, `reconhecendo`). Sem nenhum lote
  terminado, vale o mais recente.
- Para cada um desses documentos, o arquivo continua sendo o concluído mais recente **de qualquer lote**,
  preferindo os com texto. Um documento que falhou na última ingestão usa o arquivo que já tinha vindo bem.
- `ingestao_mudou` compara o conjunto inteiro (documento → arquivo) com o da preparação: documento
  acrescentado, reingerido ou desmarcado deixa a execução PREPARADA desatualizada ([0010](0010-preparada-refeita-apos-nova-ingestao.md)).

## Motivo
- A seleção na tela é o que o usuário quer analisar. A última ingestão é o registro dessa vontade.
- Em todos os lotes do banco de desenvolvimento, cada ingestão repetiu a seleção inteira (por exemplo três
  lotes de 7 e quatro de 6 documentos no mesmo processo): os toggles vêm marcados pelo tipo do documento, não
  pelo que já foi ingerido. Nenhuma ingestão avulsa de um só documento foi feita.
- Aproveitar o arquivo de lotes anteriores evita baixar de novo e evita que uma falha passageira do tribunal
  tire um documento da síntese.
- Enquanto um lote novo baixa, a síntese continua com o anterior, em vez de mudar no meio da ingestão.

## Alternativas consideradas
- **Manter a união de todas as ingestões:** não há como tirar um documento da síntese pela tela.
- **Desmarcar apaga os arquivos anteriores:** perderia cópias que o usuário pode querer de volta e o
  reaproveitamento do OCR.

## Consequências
- Para acrescentar um documento, a nova ingestão precisa levar também os que devem continuar. Uma ingestão
  com um só documento deixa só ele na síntese.
- O cache das análises não é afetado: a chave é o conteúdo da unidade, não o lote.
