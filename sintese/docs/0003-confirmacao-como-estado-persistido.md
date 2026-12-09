# 0003. Confirmação do dono como estado persistido, sem motor de workflow

- **Status:** Aceita (implementada com a síntese; status corrigido na conferência de 2026-12-09)
- **Data:** 2026-12-04
- **Origem:** plano de implementação ([planos/sintese.md](../../planos/sintese.md))

## Contexto
A síntese só pode ser usada depois que o dono a revisa e confirma. A
[ingestao/0002](../../ingestao/docs/0002-execucao-em-segundo-plano-com-celery.md) sugeria avaliar
um motor de workflow (Temporal) se houvesse "aprovação humana entre etapas".

## Decisão
- A espera pela confirmação é um estado da execução no banco. A decisão do dono (confirmar,
  editar, rejeitar com comentário ou descartar) é gravada, imutável, e, quando for o caso, enfileira
  a etapa seguinte.
- A confirmação automática nunca é ligada pelo agente que implementa o módulo (regra R10).

## Alternativas consideradas
- **Temporal:** resolveria esperas longas e retomadas, mas é mais um serviço para operar, para uma
  espera que cabe numa linha do banco.

## Consequências
- Sem beat, uma execução parada é detectada pela tela de acompanhamento e ao gerar de novo
  (decisão D6 do plano, em aberto).
