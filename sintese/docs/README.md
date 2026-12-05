# Decisões do módulo de síntese

Registro das decisões de arquitetura e de produto do módulo `sintese` (ADR), no mesmo formato
das [decisões da ingestão](../../ingestao/docs/README.md): uma decisão registrada não é apagada
nem reescrita. Se mudar, uma nova decisão a substitui.

O plano de implementação, com os marcos, as regras (R1–R15) e as decisões de produto, está em
[planos/sintese.md](../../planos/sintese.md).

## Índice

| Nº | Decisão | Status | Data |
|----|---------|--------|------|
| [0001](0001-pipeline-da-sintese.md) | Pipeline da síntese: etapas determinísticas e etapas com LLM, em map-reduce | Proposta | 2026-12-04 |
| [0002](0002-fan-in-por-contador-no-banco.md) | Fan-in por contador no banco, sem `chord` | Proposta | 2026-12-04 |
| [0003](0003-confirmacao-como-estado-persistido.md) | Confirmação do dono como estado persistido, sem motor de workflow | Proposta | 2026-12-04 |
| [0004](0004-escopo-ingeridos-mais-metadados.md) | Escopo: documentos ingeridos + metadados completos do processo | Proposta | 2026-12-04 |
| [0005](0005-identidade-e-numero-do-evento.md) | Identidade pelo `id_documento`; número oficial do evento pelo `idMovimento` | Proposta | 2026-12-04 |
| [0006](0006-cache-por-usuario-e-retrato-do-perfil.md) | Cache das extrações por usuário e por retrato do perfil | Proposta | 2026-12-04 |
| [0007](0007-teto-de-sigilo-com-zdr.md) | Teto de sigilo ≤ 2 só para perfis com ZDR + deny, com falha fechada | Aceita | 2026-12-04 |
| [0008](0008-llm-pelo-openrouter-com-perfis-por-etapa.md) | LLM só pelo `openrouter`, um perfil por etapa, esquema de saída fora do prompt | Aceita | 2026-12-04 |

## Decisões em aberto

As decisões de produto pendentes (D3 a D8) estão na seção 9 do
[plano](../../planos/sintese.md). Pontos levantados durante a implementação entram aqui.
