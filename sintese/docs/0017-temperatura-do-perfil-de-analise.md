# 0017. Temperatura e limite de saída do perfil de análise das peças

- **Status:** Aceita e aplicada em 2026-12-10 (perfil `sintese-mapear` no banco de desenvolvimento:
  `temperatura` vazia e `max_tokens` 16 000; `sintese/llm.py`, `LIMITES_PADRAO`, para perfis novos).
- **Data:** 2026-12-10
- **Origem:** falha da execução 11 (processo 5000976-87.2013.8.27.2733) na medição da etapa E2 da Olhadinha
  ([planos/olhadinha.md](../../planos/olhadinha.md), seção 9.1); o responsável pediu o reajuste se a
  temperatura fosse a causa.

## Contexto
Em 2026-12-10 às 14h a temperatura dos quatro perfis da síntese passou de vazia (padrão do provedor) para
0,01 a 0,03. Na execução seguinte do processo 5000976-87.2013.8.27.2733, 7 de 27 unidades foram recusadas: 3 por resposta cortada
no limite de tokens e 4 por trecho que não era cópia literal. A execução 3, do mesmo processo e com o
perfil idêntico salvo a temperatura, tinha passado.

Comparando as gerações do perfil `sintese-mapear` (modelo `deepseek/deepseek-v4-flash-0731`, raciocínio,
`max_tokens` 8 000, `reasoning.max_tokens` 2 000):

| | Execução 3 (temperatura padrão) | Execução 11 (temperatura 0,01) |
|---|---|---|
| Chamadas | 51 para 25 unidades | 49 para 27 unidades |
| Cortadas no limite (`length`) | 2 | 7 |
| Raciocínio que esgotou os 8 000 tokens | 1 | 6 |

## Decisão
O perfil `sintese-mapear` volta à temperatura do provedor (campo vazio) e o limite de saída sobe de 8 000
para 16 000 tokens (decisão do responsável, 2026-12-10), mantido o pedido de 2 000 de raciocínio. Os perfis do Claude Haiku
(`vincular`, `consolidar`, `narrar`) continuam como estão: não tiveram falha.

## Motivo
- A causa direta dos cortes é o **raciocínio**: o modelo ignora o teto de 2 000 tokens pedido e gasta de
  4 000 a 8 000, até sobrar nada para a resposta. Isso já acontecia com a temperatura padrão (execução 3).
- A temperatura quase zero **agrava** o problema: modelos de raciocínio em decodificação quase gulosa
  tendem a repetir o raciocínio sem fechar (seis raciocínios esgotando os 8 000 tokens, contra um antes).
  Os fabricantes desses modelos desaconselham temperatura perto de zero.
- As recusas por trecho não literal também ocorriam antes (a execução 3 já fez cerca de duas chamadas por
  unidade); não há sinal de que dependam da temperatura.
- Com o campo vazio, o retrato do perfil volta a ser o da execução 3, e **o cache das análises anteriores
  volta a valer** (a chave do cache inclui o hash do retrato, [0006](0006-cache-por-usuario-e-retrato-do-perfil.md)).

## Alternativas consideradas
- **Manter 0,01 e só aumentar o limite:** resolveria os cortes, mas pagando raciocínio repetido.
- **Temperatura moderada (0,5 a 0,7):** é a faixa recomendada para modelos de raciocínio, mas invalida o
  cache de novo e não há medição que a prefira ao padrão.

## Consequências
- Com 16 000, o raciocínio que passa do teto ainda deixa espaço para a resposta. Paga-se só o que o
  modelo gera; a **estimativa** mostrada antes da aprovação, que conta o limite inteiro de saída, sobe
  (cerca de US$ 0,0029 para US$ 0,0050 por unidade de 15 mil tokens) e fica mais folgada que o gasto real.
- O retrato do perfil mudou de novo: as análises em cache, inclusive as da execução 3, deixam de valer.
- Não adotado: excluir provedores que não respeitam o teto de raciocínio. Nebius respondeu 25 das 49
  chamadas da execução 11 e concentrou os cortes; fica como alternativa se os cortes continuarem.
- Mudar a temperatura de um perfil invalida o cache das análises (o retrato muda); isso deve ser lembrado
  ao alterar os perfis pelo admin.
