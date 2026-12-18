# 0054. Nível de esforço do raciocínio no perfil de mapear, no lugar do teto em tokens

- **Status:** Aceita e aplicada em 2026-12-18 (perfil `sintese-mapear` no banco de desenvolvimento;
  `sintese/llm.py`, `LIMITES_PADRAO`, para perfis novos).
- **Data:** 2026-12-18
- **Origem:** escolha do responsável pelo projeto, depois de constatar que o teto de raciocínio era ignorado.
- **Complementa:** [0017](0017-temperatura-do-perfil-de-analise.md) e [0045](0045-temperatura-por-etapa.md)

## Contexto
Os perfis da síntese limitavam o raciocínio com `{"reasoning": {"max_tokens": N}}`. Todos usam o
`anthropic/claude-haiku-5.5`. Segundo a documentação do OpenRouter, no Haiku 5.5 esse teto é aceito mas não é
repassado à Anthropic: a requisição sai com o raciocínio adaptativo, sem limite, no esforço padrão `medium`. O que
o modelo obedece é o nível de esforço (`reasoning.effort`: `low`, `medium`, `high`, `xhigh`, `max`).

As gerações desde 2026-12-11 confirmam isso. O `sintese-mapear`, com teto de 2 000, raciocinou até 10 153 tokens,
e a maior resposta chegou a 15 549 dos 16 000 de `max_tokens`. O `sintese-consolidar`, com teto de 4 000, teve uma
resposta cortada no limite depois de 10 241 tokens de raciocínio.

## Decisão
Começar pelo `sintese-mapear`, porque a qualidade do mapeamento interfere no resultado das etapas seguintes:
- `{"reasoning": {"effort": "high"}}` no lugar do teto em tokens;
- `max_tokens` de 16 000 para 32 000, porque o raciocínio conta dentro dele e passa a ser maior.

`LIMITES_PADRAO` aceita, para cada etapa, um teto em tokens (número) ou um nível de esforço (texto). Os outros
perfis continuam como estão até serem revistos um por um.

## Motivo
- O teto em tokens não tem efeito no modelo em uso, e o esforço é o único controle que ele obedece.
- O mapeamento extrai o que cada peça decide, pede e cita. Erros nessa etapa passam para a vinculação, a
  consolidação e a narrativa.
- Com 16 000, o pico observado já encostava no limite. Com mais raciocínio, a resposta seria cortada mais vezes.

## Alternativas consideradas
- **Manter `medium` declarado no perfil:** descartada. O comportamento seria o de hoje, e o objetivo é melhorar o
  mapeamento.
- **`xhigh` ou `max`:** descartadas por ora. O mapear é a etapa com mais chamadas, e o custo subiria muito sem
  medição antes. Também não permitem desligar o raciocínio.
- **Trocar de modelo para ter raciocínio e temperatura juntos:** adiada. Nenhum modelo de ponta oferece as duas
  coisas de verdade, e o responsável preferiu permanecer no Haiku 5.5 por ora.
- **Mudar todos os perfis de uma vez:** descartada. Mudando um por vez, dá para atribuir a cada um o efeito na
  qualidade e no custo.

## Consequências
- Cada chamada do mapear deve raciocinar mais e custar mais. O efeito deve ser medido com o gabarito
  (`avaliar_sintese`, `conferir_olhadinha`), o que gasta com o modelo e depende de autorização.
- O retrato do perfil mudou: as análises guardadas no cache deixam de valer
  ([0006](0006-cache-por-usuario-e-retrato-do-perfil.md)), e a próxima síntese de cada processo mapeia de novo.
- A temperatura do perfil continua sem efeito no Haiku 5.5 (0045).
- No computador do trabalho, um perfil `sintese-mapear` que já existe não é alterado por `criar_perfis_sintese`:
  o ajuste é feito no admin, campo "outros parâmetros", e no `max_tokens`.
