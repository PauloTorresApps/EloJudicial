# 0004. Escopo: documentos ingeridos + metadados completos do processo

- **Status:** Aceita (implementada com a síntese; status corrigido na conferência de 2026-12-09)
- **Data:** 2026-12-04
- **Origem:** plano de implementação ([planos/sintese.md](../../planos/sintese.md))

## Contexto
O usuário escolhe quais documentos baixar
([ingestao/0001](../../ingestao/docs/0001-o-que-e-ingerido.md)); baixar o processo inteiro gera
carga no tribunal ([ingestao/0016](../../ingestao/docs/0016-uma-requisicao-por-vez-ao-tribunal.md))
e custo. Já os metadados de todos os movimentos e documentos estão no banco, pela sincronização.

## Decisão
- A síntese analisa o texto **só dos documentos ingeridos**, mas monta o retrato com **todos** os
  documentos do processo (os não ingeridos entram só com os metadados).
- Atos decisórios não ingeridos viram o alerta `decisao_nao_ingerida` (erro para sentença e
  acórdão), e a tela de geração oferece o atalho para ingeri-los.

## Alternativas consideradas
- **O processo inteiro:** síntese mais completa, mas com carga no tribunal e custo que o usuário
  não escolheu.
- **Só os ingeridos, sem metadados:** mais simples, mas a síntese pareceria completa quando não é.

## Consequências
- A síntese nunca omite em silêncio uma decisão que o usuário não baixou.
