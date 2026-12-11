# 0045. Temperatura por etapa: zero na extração, ligação e estado; 0,15 na redação

- **Status:** Aceita
- **Data:** 2026-12-11
- **Origem:** tabela de temperaturas do responsável pelo projeto. A leitura do catálogo (que modelo aceita o
  parâmetro) é uma constatação técnica.
- **Complementa:** [0008](0008-llm-pelo-openrouter-com-perfis-por-etapa.md) e [0041](0041-prompt-do-mapear-reescrito.md) a
  [0044](0044-prompt-do-consolidar-reescrito.md)

## Contexto
O responsável definiu a temperatura de cada etapa:
- 0 no `sintese-mapear`, porque é extração literal e qualquer variação aumenta o risco de inferir;
- 0 no `sintese-vincular`, porque é classificação fechada;
- 0 no `sintese-consolidar`, porque é máquina de estados;
- 0,1 a 0,2 no `sintese-narrar`, a única redação corrida, onde uma margem mínima evita frases travadas.

Pelo catálogo do OpenRouter, só o modelo do mapear (DeepSeek V4 Flash) aceita `temperature`. O Claude Haiku 5.5,
usado nas outras três etapas, não aceita o parâmetro, e o OpenRouter o descarta. Os perfis já tinham valores de
0,01 a 0,03 que não chegavam ao modelo.

## Decisão
- Perfis do banco de desenvolvimento: 0 no mapear, no vincular e no consolidar; 0,15 no narrar.
- Os mesmos valores são o padrão dos perfis criados por `criar_perfis_sintese` (`llm.TEMPERATURA_PADRAO`).
- Nos perfis com Haiku 5.5, o valor fica registrado e passa a valer se o modelo for trocado por um que aceite o
  parâmetro.

## Motivo
A tabela segue a natureza de cada tarefa. Registrar o valor mesmo onde hoje é ignorado evita esquecê-lo numa troca
de modelo.

## Alternativas consideradas
- **Deixar vazio nos perfis com Haiku 5.5:** descartada. A troca de modelo levaria a temperatura padrão do
  provedor, alta para extração.

## Consequências
- Temperatura 0 reduz a variação, mas não garante resposta idêntica entre chamadas: o provedor e o raciocínio do
  modelo ainda variam.
- A temperatura entra no hash do perfil. Como os prompts novos (0041 a 0044) já tinham invalidado o que estava
  guardado, a mudança não custa nada a mais.
- Em outro computador, as temperaturas precisam ser ajustadas no admin, se os perfis já existirem.
