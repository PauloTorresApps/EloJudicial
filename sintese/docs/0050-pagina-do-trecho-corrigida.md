# 0050. Trecho literal em outra página: a página é corrigida, não a resposta recusada

- **Status:** Substituída em parte por [0053](0053-pagina-corrigida-so-para-trecho-unico.md) (trecho repetido em
  várias páginas)
- **Data:** 2026-12-14
- **Origem:** proposta técnica aceita pelo responsável pelo projeto, depois da falha da execução 54 do
  5000976-87.2013.8.27.2733.
- **Complementa:** [0020](0020-citacao-literal-por-letras-e-numeros.md)

## Contexto
Cada fato, item e referência da leitura leva um trecho literal e o número da página de onde ele foi copiado. A
conferência exigia as duas coisas: o trecho na página indicada (ou na virada dela). Na execução 54, a leitura da
sentença 1.6 (6 páginas) foi recusada três vezes, sempre por trechos "que não são cópia literal da página 1". Na
leitura anterior da mesma sentença, que passou, esses mesmos fatos e itens estavam na página 2: a denúncia recebida
em 12/11/2012, as alegações finais, a avaliação do objeto em R$ 350,00. O modelo copiou o texto certo e errou o número
da página. Sem a sentença, a execução falhou (US$ 0,27 gastos), embora o conteúdo estivesse correto.

## Decisão
1. Se o trecho não está na página indicada, mas é cópia literal (pelas letras e números, como na 0020) de outra página
   do texto enviado ao modelo, a conferência corrige o número da página no trecho e aceita a resposta. Havendo mais de
   uma página, fica a mais próxima da indicada.
2. Vale também quando a página indicada está fora das enviadas.
3. Se o trecho não é literal em nenhuma página enviada, continua sendo recusado, com o mesmo erro de antes.
4. Vale para a leitura das peças (`sintese-mapear`) e para o trecho da ligação pela IA (camada 4,
   `sintese-vincular`), pela mesma função (`mapeamento.corrigir_pagina`). A correção fica registrada no log, sem o
   conteúdo.

## Motivo
A exigência que protege a síntese é a fidelidade: o texto citado precisa existir na peça. O número da página é um dado
de localização e pode ser apurado pelo próprio sistema, sem nova chamada. Recusar a leitura inteira por ele custa
novas tentativas e pode derrubar a execução quando a peça é uma sentença ou um acórdão.

## Alternativas consideradas
- **Mais tentativas, mostrando ao modelo a página certa:** custa mais chamadas, e o modelo já tinha errado três vezes.
- **Dispensar o número da página:** a tela usa a página para levar o leitor ao trecho, e o número correto pode ser
  apurado.
- **Aceitar sem corrigir:** gravaria uma página errada, e o link do trecho levaria ao lugar errado.

## Consequências
- O número de página gravado passa a ser o apurado pelo sistema, não o informado pelo modelo.
- Um trecho curto e repetido em várias páginas fica com a mais próxima da indicada, que pode não ser a de onde o
  modelo o tirou. O texto, porém, é o mesmo.
