# 0002. A semente da TPU é carregada a cada migrate, não por migração

- **Status:** Aceita
- **Data:** 2026-12-18
- **Origem:** escolha do responsável pelo projeto

## Contexto

A carga inicial da TPU ([0001](0001-sgt-do-cnj-como-repositorio-da-tpu.md)) era a migração `tpu` 0002, que
preenchia as tabelas vazias com os movimentos e as classes de `tpu/dados/semente/`. Na consolidação das migrações
([core/docs/0004](../../core/docs/0004-consolidacao-das-migracoes.md)), dado não entra mais em migração.

## Decisão

A carga passa para `tpu/semente.py` e roda a cada `migrate` (sinal `post_migrate`), com a mesma regra: só preenche
a tabela de movimentos ou de classes que estiver vazia; o que veio do SGT não é tocado.

## Motivo

O banco novo continua saindo com a TPU sem acesso ao CNJ (inclusive nos testes), e o `tpu` fica com uma migração só.

## Alternativas consideradas

- **Manter a migração de carga:** contraria a regra da consolidação. Descartada.
- **Banco novo sem TPU até a primeira atualização pelo admin:** a síntese ficaria sem a árvore até alguém clicar,
  e os testes dependeriam do CNJ. Descartada.

## Consequências

- Se alguém esvaziar a tabela de movimentos ou de classes, o próximo `migrate` a recarrega da semente (versão de
  2026-11-05); o "Atualizar TPU" do admin a deixa na versão atual.
