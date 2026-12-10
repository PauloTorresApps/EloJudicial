# 0013. Junção das extrações de um documento dividido em faixas de páginas

- **Status:** Aceita (implementada em 2026-12-10: `sintese/juncao.py`; `sintese/vinculos.py`, `Pecas`;
  `sintese/consolidacao.py`, `Contexto._peca` e `ligadas_antes`; `sintese/residuo.py`, `_resumo`;
  `sintese/execucao.py`, `concluir_mapeamento`; `sintese/progresso.py`, `ALERTAS_DA_ANALISE`)
- **Data:** 2026-12-10
- **Origem:** revisão do [fluxo da síntese](fluxo-da-sintese.md), aceita pelo responsável pelo projeto em
  2026-12-10.

## Contexto
Um documento maior que `SINTESE['UNIDADES']['MAX_TOKENS']` (12 000 tokens estimados) vira várias unidades,
em faixas de páginas com uma página repetida entre faixas seguidas (`unidades.faixas`), e cada faixa é
analisada sozinha pelo MAP. Até aqui não havia junção: as extrações ficavam numa lista por documento, e cada
etapa decidia como usá-la. Daí três problemas:

- **Repetição:** os itens e fatos da página repetida iam duas vezes ao `sintese-consolidar`, que podia criar
  dois itens para o mesmo pedido (a conferência do delta barra a chave repetida, não o mesmo pedido descrito
  com outras palavras).
- **Resultado inferido fora do dispositivo:** valia o resultado da última faixa que decidisse algo. Numa
  sentença longa, se a última faixa (a do dispositivo) respondesse `indeterminado` e uma anterior tivesse
  inferido "procedente" do relatório, a inferência valia, e com ela a vigência e a verificação.
- **Resumo do começo:** como peça anterior ligada (consolidação) e como candidato da camada 4, o documento
  levava só o resumo da primeira faixa, o do relatório.

## Decisão
- **Uma extração por documento, montada pelo código** (`juncao.juntar`, sem LLM, regra R1), antes da
  vinculação: `vinculos.Pecas` guarda a extração juntada, e todas as etapas seguintes (vinculação,
  vigência, consolidação, verificação, camada 4) leem dela. As extrações de cada unidade continuam como estão
  no banco e no cache ([0006](0006-cache-por-usuario-e-retrato-do-perfil.md)): nada é reanalisado.
- **Tipo de ato e autor:** os da primeira faixa que os identifica (o cabeçalho fica no começo).
- **Resultado:** o da última faixa que decide algo; a faixa final só com a assinatura (`nao_se_aplica`) não
  apaga o resultado anterior. Duas situações são **divergência**, com o alerta
  `resultado_divergente_entre_trechos` (aviso), gravado ao fim do MAP e mostrado na peça, na etapa "Análise
  das peças":
  - faixas que decidem de modo diferente: vale o da última, onde costuma ficar o dispositivo;
  - a última faixa `indeterminado` depois de outra que decidiu: o resultado fica **indeterminado** (falha
    fechada). Indeterminado não muda a vigência nem dispara `contradicao_resultado`; o usuário confere na
    peça.
- **Fatos e itens:** os de todas as faixas, sem repetir. Repetido é o do mesmo tipo com o mesmo trecho
  literal (um contém o outro, sem diferença de espaços e maiúsculas) ou, só na página repetida entre faixas,
  com o trecho na mesma página e descrições parecidas (Jaccard das palavras ≥ 0,6). Fica a primeira
  ocorrência, completada com o prazo, o destinatário ou a data que só a outra trouxe.
- **Referências** sem repetir documento e relação; **incertezas** sem repetir; **resumo** com os de todas as
  faixas, cada um com o trecho e as páginas ("(trecho 2, p. 10–20) ...").
- Documento numa faixa só passa sem mudança.

## Alternativas consideradas
- **Exigir um trecho literal que sustente o resultado** (campo novo no `ExtracaoPeca`): resolveria a inferência
  pelo relatório na origem, mas muda o esquema (versão 3) e invalida o cache de todas as extrações, que seriam
  pagas de novo. Fica como próximo passo possível, a decidir pelo responsável.
- **Gravar a junção no banco** (campo no `DocumentoAnalisado`): auditável, mas pede migração, e a junção é
  determinística: recalculada, dá sempre o mesmo resultado.
- **Juntar pela LLM** (uma chamada por documento em faixas): mais cara e sem garantia; a regra é simples o
  bastante para o código.
- **Usar só a última faixa para o resultado:** erra quando a última é só a assinatura ou um anexo.

## Consequências
- A consolidação recebe cada item uma vez e o resumo da peça inteira; o resultado incerto vai marcado
  ("atenção: o resultado é incerto, os trechos da peça divergem").
- Uma sentença cuja última faixa ficou indeterminada deixa de reformar ou manter decisões pela vigência: a
  síntese fica menos afirmativa, com o alerta para o usuário conferir.
- A repetição por descrição parecida fora da página repetida não é removida (dois pedidos parecidos em
  partes diferentes da peça podem ser pedidos diferentes). O limiar de 0,6 é provisório até o gabarito (R3).
- Execuções já consolidadas não mudam; a junção vale a partir das próximas execuções (e reaproveita o cache).
