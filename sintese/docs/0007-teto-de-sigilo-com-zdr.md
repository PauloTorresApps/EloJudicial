# 0007. Teto de sigilo ≤ 2 só para perfis com ZDR + deny, com falha fechada

- **Status:** Aceita
- **Data:** 2026-12-04
- **Origem:** decisão do responsável pelo projeto (D2 e D12 do [plano](../../planos/sintese.md))

## Contexto
O texto das peças vai ao OpenRouter, que o repassa ao provedor do modelo. Processos criminais e de
família costumam ter nível de sigilo 1 ou 2 (segredo de justiça), e o MNI devolve documentos até o
nível 2. Com teto 0, esses processos ficariam sem análise. O contrato com o OpenRouter (registro do
tratamento de dados, LGPD) foi adiado.

## Decisão
- Teto de envio ao provedor: **`nivel_sigilo` ≤ 2** (`SINTESE['SIGILO_MAXIMO_PROVEDOR']`), **só
  quando o retrato do perfil tiver `somente_zdr` e `negar_coleta_dados` ligados**. Sem os dois, o
  teto efetivo é 0.
- **Falha fechada:** documento acima do teto, ou com nível ausente ou inválido, não vai ao
  provedor e vira lacuna declarada (`bloqueado_por_sigilo`, ou `sigilo_nao_informado` quando o
  tribunal não informa o nível).
- O filtro roda antes de toda chamada, mesmo que hoje nenhum tribunal devolva níveis acima de 2.

## Alternativas consideradas
- **Só `data_collection = deny`:** mais modelos, mas o provedor poderia reter o texto.
- **Teto 0 até o contrato:** mais conservador, mas deixaria sem análise boa parte dos processos.

## Consequências
- Um modelo sem provedor com ZDR não atende documentos sigilosos: é erro de configuração do perfil.
- Revisar a decisão se algum tribunal passar a devolver níveis acima de 2, ou quando o contrato com
  o OpenRouter for feito.
