# 0047. Cache das análises sem validade por tempo

- **Status:** Aceita
- **Data:** 2026-12-14
- **Origem:** escolha do responsável pelo projeto. Ele pediu uma validade de 2 horas para o cache das análises,
  configurável no admin, e reconsiderou no mesmo dia: "os arquivos já lidos são imutáveis, a única possibilidade seria
  de mudança no modelo (trocar, mudança de temperatura, etc.)".
- **Confirma:** [0006](0006-cache-por-usuario-e-retrato-do-perfil.md)

## Contexto
Depois de uma geração do 5000976-87.2013.8.27.2733 que reaproveitou leituras feitas por outro modelo, surgiu a
preocupação de o sistema "ficar viciado em análises antigas". Chegaram a ser implementadas, sem ir para o git, uma
validade de 2 horas no admin e, para não perder a economia da atualização (0033), uma pergunta na estimativa:
reaproveitar a síntese pronta ou gerar desde o início, com o custo de cada opção.

A conferência mostrou que a leitura de outro modelo era legítima: o perfil usava esse modelo quando a execução foi
criada. A troca de modelo, feita depois, já tinha invalidado o cache, e a execução seguinte releu todas as peças.

## Decisão
O cache das análises continua sem prazo, como na 0006. A chave já cobre o que muda o resultado:
- o texto da peça, pelo SHA-256 da unidade (o arquivo lido é imutável);
- a configuração do perfil, pelo hash do retrato: modelo, modelos de reserva, prompt, temperatura, limite de tokens,
  parâmetros extras e preferências de provedor;
- a versão do esquema de saída;
- o dono.

A análise que falhou continua fora do cache: só a resposta que passa na conferência é gravada, e a peça que falhou
é refeita na próxima execução.

## Motivo
Uma validade por tempo faria pagar de novo leituras idênticas, com o mesmo texto e a mesma configuração, e
obrigaria a perguntar ao dono, a cada atualização, se quer reaproveitar a síntese pronta. O que ela cobriria a mais
é pouco e raro.

## Alternativas consideradas
- **Validade de 2 horas, configurável no admin, com a pergunta na atualização:** implementada e desfeita no mesmo
  dia, pelo motivo acima.
- **Validade valendo também na atualização, sem perguntar:** cada atualização feita depois do prazo custaria quase
  uma síntese nova.

## Consequências
- Nada muda no código.
- Fica descoberto o caso de o fornecedor alterar o modelo sem trocar o identificador. Se isso acontecer, mudar
  qualquer parâmetro do perfil, ou o prompt, invalida o cache.
- Também fica descoberto voltar a uma configuração usada antes: as análises feitas com ela voltam a valer. É o
  comportamento esperado, porque a configuração é a mesma.
