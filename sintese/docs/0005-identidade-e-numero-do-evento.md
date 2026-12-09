# 0005. Identidade pelo `id_documento`; número oficial do evento pelo `idMovimento`

- **Status:** Aceita (implementada com a síntese; status corrigido na conferência de 2026-12-09)
- **Data:** 2026-12-04
- **Origem:** plano de implementação ([planos/sintese.md](../../planos/sintese.md))

## Contexto
O EloJudicial numera os eventos pela posição do movimento ordenado por data
(`judicial/mni/comum.py`, `organizar_processo`). No eproc, o `idMovimento` é o número sequencial
oficial do evento (`SeqEvento`), o que as peças citam ("evento 42"). Se o tribunal excluir um
evento, a posição calculada dos posteriores diminui, e o número oficial não muda.

## Decisão
- **Identidade de um documento = `id_documento`.** Vínculos, citações (`[doc:<id_documento>]`) e
  caches se referem a ele, nunca ao número de exibição.
- **Número exibido = número oficial do evento** (`idMovimento`, quando todos os do processo forem
  inteiros, como no eproc); a posição por data fica como fallback. A mudança é feita em `judicial`,
  com ADR própria (tarefa S1.2 do plano), e vale só para os lotes ingeridos depois dela: nenhum
  arquivo já ingerido é renomeado.

## Alternativas consideradas
- **Número calculado como identidade:** muda se o tribunal excluir um evento, e as citações
  passariam a apontar para a peça errada.

## Consequências
- Divergência entre o número gravado num arquivo antigo e o atual vira o alerta `numeracao_mudou`.
