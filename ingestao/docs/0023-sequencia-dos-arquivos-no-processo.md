# 0023. Sequência dos arquivos no processo

- **Status:** Aceita (implementada; status corrigido na conferência de 2026-12-09); numeração parcialmente substituída por [judicial/0007](../../judicial/docs/0007-numero-oficial-do-evento-e-ordem-no-evento.md) (lotes novos)
- **Data:** 2026-12-03
- **Origem:** pedido do usuário
- **Complementa:** [0010](0010-metadados-da-tabela-exibida.md)

## Contexto
Os arquivos de um lote eram guardados com o id interno (`<pk>.pdf`) e listados na ordem em que
foram criados. Fora do sistema, não dava para saber a que evento cada arquivo pertence nem em
que ordem foi anexado.

O MNI informa, em cada documento, o movimento (`idMovimento`, ou o movimento que lista o
documento) e a data e hora em que foi anexado (`dataHora`).

## Decisão
- `organizar_processo` (judicial/mni/comum.py), que já numera os eventos (1 = mais antigo), dá
  a cada documento a **sequência no evento**: 1 = o anexado primeiro (`dataHora`). No empate,
  fica a ordem da tabela (os vinculados depois dos principais); documentos sem data vão para o
  fim. A sequência conta todos os documentos do evento, não só os marcados para o lote: o
  `0003_002` é sempre o mesmo documento, mesmo que o `0003_001` não tenha sido ingerido.
- O documento repetido em mais de um evento fica no evento da juntada (o primeiro), como já
  acontecia com o número do evento.
- A sequência vai com os metadados da tabela exibida (cache v3) para `ArquivoIngerido.sequencia`.
- O original é guardado como `evento_sequência_rótulo.ext`, com zeros à esquerda (4 dígitos
  no evento, 3 na sequência; ex.: `0001_001_INIC1.pdf`), com o nome
  limpo por `judicial.arquivos.nome_de_arquivo` (o mesmo do download na tela do processo). O
  download do original e do texto usa o mesmo nome.
- A tela do lote lista os arquivos nessa ordem e mostra `evento_sequência` sem os zeros.

## Consequências
- Com os zeros à esquerda, a ordem pelo nome é a do processo em qualquer programa: nos
  gerenciadores de arquivos e também na ordenação letra por letra (`ls`, `sort`, scripts), em
  que `10_1` viria antes de `2_1` sem eles. Vale até o evento 9999 e a sequência 999; acima
  disso o nome continua único, só sai da ordem.
- Lotes antigos não têm sequência: o original continua com o nome antigo e o download sai
  sem o prefixo. Reingerir os documentos gera os nomes novos.
- Dois arquivos com o mesmo nome no lote (sem evento e com o mesmo rótulo) recebem um sufixo
  do armazenamento.
