# 0025. Ofício na marcação automática da ingestão (EPROC TJTO)

- **Status:** Aceita
- **Data:** 2026-12-18
- **Origem:** escolha do responsável pelo projeto

## Contexto

Na tabela de eventos, vêm marcados para a ingestão os documentos cujo tipo local está na lista do sistema
judicial (`TipoDocumentoMarcado`). O Ofício (tipo local 43 no EPROC TJTO) não estava na lista: só entrava na
ingestão se o usuário o marcasse à mão, e cada nova abertura do processo voltava a deixá-lo de fora. Como a síntese
usa só a última ingestão terminada (sintese/docs/0018), reingerir o processo para acrescentar outro documento
tirava o ofício da síntese seguinte.

## Decisão

Acrescentar o tipo 43 (Ofício) à lista do EPROC TJTO, pela migração `judicial/0026`, que só acrescenta e preserva o
que cada instalação já tirou ou pôs na lista. A Fatura (tipo 174), avaliada junto, continua fora.

## Motivo

O ofício é por onde o juízo requisita informações, cumpre ordens e se comunica com outros órgãos; as peças
seguintes costumam citá-lo, e sem ele a síntese perde o elo. A fatura é prova documental de valor, que a petição e
o cálculo já resumem; marcá-la por padrão aumentaria o volume da ingestão (e o custo da síntese) sem ganho
equivalente.

## Alternativas consideradas

- **Ajustar a lista só no banco, pelo admin:** valeria só para a instalação em que fosse feito. Descartada.
- **Marcar também a Fatura:** descartada pelo motivo acima; continua podendo ser marcada à mão.

## Consequências

- Em todos os processos do EPROC TJTO, os ofícios passam a vir marcados na tabela de eventos.
- A mudança de regra que manteria marcados os documentos já ingeridos ao reabrir o processo é outra decisão,
  independente desta.
