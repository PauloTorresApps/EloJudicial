# Decisões do módulo judicial

Registro das decisões de arquitetura e de produto do módulo `judicial` (ADR), no mesmo formato
das [decisões da ingestão](../../ingestao/docs/README.md): uma decisão registrada não é apagada
nem reescrita. Se mudar, uma nova decisão a substitui.

## Índice

| Nº | Decisão | Status | Data |
|----|---------|--------|------|
| [0001](0001-sincronizacao-dos-processos.md) | Sincronização dos processos (dados básicos, movimentos e documentos, com `consultarAlteracao`) | Aceita (entrada pelos avisos substituída pela 0004) | 2026-11-29 |
| [0002](0002-avisos-urgentes.md) | Reconhecimento dos avisos urgentes (consulta com `tiposAviso=URG` antes da geral) | Aceita | 2026-12-01 |
| [0003](0003-abertura-de-prazo.md) | Abertura de prazo pelo Painel (`consultarTeorComunicacao` do aviso ou de todo o processo, com confirmação) | Aceita | 2026-12-01 |
| [0004](0004-validade-e-fila-de-sincronizacao.md) | Validade de uma hora da sincronização e fila dos processos dos avisos | Aceita | 2026-12-01 |
