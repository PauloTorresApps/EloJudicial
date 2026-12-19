# Decisões do núcleo e da configuração

Registro das decisões de arquitetura do app `core` e da configuração do projeto (`config/`), no mesmo
formato das [decisões da ingestão](../../ingestao/docs/README.md): uma decisão registrada não é apagada
nem reescrita. Se mudar, uma nova decisão a substitui.

## Índice

| Nº | Decisão | Status | Data |
|----|---------|--------|------|
| [0001](0001-configuracao-falha-fechada.md) | Configuração que falha fechada: sem chave nem depuração de reserva | Aceita | 2026-12-08 |
| [0002](0002-registro-de-logins-recusados-e-alertas.md) | Registro de logins recusados e alerta por e-mail (ADMINS) | Aceita | 2026-12-08 |
| [0003](0003-limite-de-envios-nos-formularios-de-conta.md) | Limite de envios nos formulários de conta, no nginx (10/min por IP) | Aceita | 2026-12-09 |
| [0004](0004-consolidacao-das-migracoes.md) | Uma migração por módulo (consolidada em duas etapas) e nenhum dado de produto em migração | Aceita (etapa 2: ver 0005) | 2026-12-18 |
| [0005](0005-etapa-2-da-consolidacao-antecipada.md) | Etapa 2 da consolidação antes do migrate em todas as instalações; o banco atrasado passa pelo commit 0bad045 | Aceita | 2026-12-18 |
