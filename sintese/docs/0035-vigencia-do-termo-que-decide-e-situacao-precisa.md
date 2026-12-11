# 0035. Termo de audiência que decide tem vigência, a situação genérica cede à precisa, e regra nova não reaproveita fase

- **Status:** Aceita
- **Data:** 2026-12-11
- **Origem:** proposta técnica aceita pelo responsável depois da primeira avaliação com o modelo de verdade
  ([0034](0034-avaliacao-com-casos-sinteticos.md)), em que 6 dos 8 casos sintéticos conferiram.
- **Complementa:** [0021](0021-vigencia-ampliada-e-situacao-do-processo.md) e [0033](0033-atualizacao-recompondo-da-fase-afetada.md)

## Contexto
Duas falhas de vigência apareceram na avaliação:
1. **Caso 3 (execução #27).** O termo da audiência de custódia concedeu a liberdade provisória, que a decisão da
   preventiva revogou depois. O modelo classificou o termo como `termo_ou_ata`, e só `decisao`, `sentenca` e `acordao`
   tinham vigência: o termo ficou fora do cálculo, o estado mandado ao modelo não o listava entre as decisões, e a
   conferência do delta recusaria um efeito sobre ele ("não é decisão"). Mas a tabela do tribunal já trata TERMO DE
   AUDIÊNCIA como decisório (C3, 2026-12-05: a sentença penal costuma vir no termo).
2. **Caso 5 (execução #29).** O acórdão que absolve foi lido como efeito "substituída" sobre a sentença; o julgamento
   do recurso (acórdão "provido" sobre a apelação) propôs "reformada". As duas são equivalentes, e a leitura tem mais
   confiança que o recurso (0021): ficou o rótulo genérico, que diz menos ao usuário.

E a recomposição (0033) copiaria a fase da execução anterior sem notar que as regras mudaram: a assinatura compara
documentos, análises e vínculos, não as regras.

## Decisão
1. **Ato que decide:** além dos tipos de `decisorios`, têm vigência os tipos de `decisorios_quando_decidem`
   (`termo_ou_ata`, em `sintese/dados/vigencia.toml`) quando a leitura achou um resultado e o tipo do documento no
   tribunal é decisório (`tipos_decisorios.toml`). A regra fica em `vinculos.Pecas.decisorio` e vale no cálculo da
   vigência, na conferência do delta da consolidação e nas regras da verificação (omissão de ato decisório, efeito
   sem amparo).
2. **Situação genérica cede:** quando a proposta escolhida tem situação de `genericas` (`substituida`) e outra fonte
   propõe, no mesmo evento, uma situação equivalente que não é genérica (ex.: `reformada`, pelo julgamento do
   recurso), fica a situação precisa, com a origem da proposta mais confiável. Sem conflito.
3. **Recomposição:** uma fase da base só é copiada se a vigência dela, refeita com as regras de hoje sobre o estado
   gravado, for igual à gravada. Mudou a regra, a fase é redigida de novo.

## Motivo
O tipo de ato lido pelo modelo é uma classificação de forma (termo, ata); o que dá vigência é a peça decidir, e o
resultado da leitura somado à tabela do tribunal dizem isso sem depender de o modelo escolher o rótulo certo. A
ordem de confiança da 0021 continua valendo para decidir *se* a decisão mudou; a precisão do rótulo pode vir de outra
fonte que concorda. Comparar a vigência refeita pega qualquer mudança futura nas tabelas, sem lista de versões.

## Alternativas consideradas
- **Mudar o prompt de mapear para chamar de `decisao` o termo que decide:** descartada; depende do modelo, vale só
  para execuções novas e mistura forma e conteúdo.
- **Pôr `termo_ou_ata` em `decisorios`:** descartada; todo termo (de audiência de instrução que só ouve testemunhas,
  ata de sessão) passaria a ter vigência e a gerar alertas de omissão.
- **Dar ao recurso mais confiança que à leitura:** descartada; a 0021 tem casos em que a leitura acerta e o recurso
  não (liminar cassada no julgamento de recurso não provido).
- **Versão das regras na assinatura da recomposição:** descartada; exigiria lembrar de mudar a versão a cada ajuste
  nas tabelas.

## Consequências
- Sínteses novas de processos com termo de audiência decisório (custódia, sentença oral, homologação de acordo em
  audiência) passam a mostrar a vigência dele e a deixar o modelo registrar o que aconteceu com ele depois.
- Sínteses já gravadas não mudam (a vigência é gravada no fim da consolidação); a próxima geração do mesmo processo
  redige de novo as fases afetadas.
- `decisorios_quando_decidem` e `genericas` são conteúdo novo de tabela validada no C3: provisórios até a revisão.
