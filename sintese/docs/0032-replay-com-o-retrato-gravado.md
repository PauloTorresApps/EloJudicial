# 0032. Replay de uma execução com o retrato gravado dos perfis

- **Status:** Aceita
- **Data:** 2026-12-11
- **Origem:** escolha do responsável pelo projeto entre as opções da S10.3
  ([planos/sintese.md](../../planos/sintese.md)), "`replay_sintese` (reexecuta com o retrato gravado, não com o
  perfil atual)"; o registro da origem (`replay_de`) e o descarte sem aprovação são proposta técnica aceita.

## Contexto
O retrato dos perfis gravado em cada execução ([0006](0006-cache-por-usuario-e-retrato-do-perfil.md),
`openrouter/docs/0003`) serve para que a execução não mude se o admin editar um perfil no meio. O plano pede também
refazer uma execução com aquele retrato, para comparar o efeito de uma mudança no código (fases, vigência,
verificação, montagem) sem que a troca de prompt ou de modelo entre na comparação. Faltava decidir o que reaproveitar
da execução original e como aprovar o custo, já que o comando roda no terminal, fora da tela do dono.

## Decisão
1. **`manage.py replay_sintese <execução> [--sim]`** cria uma nova execução da mesma síntese (dono e processo),
   com a mesma perspectiva, **o retrato dos perfis e o teto de sigilo da original** e o campo `replay_de` apontando
   para ela (`execucao.nova_reexecucao`).
2. **Documentos de hoje:** a preparação lê o processo como está (`fonte.ler`), não copia o retrato dos documentos
   da original. Se o índice mudou (outro SHA-256), o comando avisa que a comparação não é exata.
3. **Custo aprovado no terminal:** o comando mostra a estimativa e pergunta antes de gastar; `--sim` aprova sem
   perguntar. Aprovado, PREPARADA → MAPEANDO sem autor, com o motivo "replay da execução #N"; não aprovado, a
   execução é descartada. O gasto entra no orçamento do dono (por execução e no mês), como qualquer geração.
4. **Recusa** quando a original não tem o retrato (execuções anteriores à S3) ou quando a síntese tem outra execução
   em andamento.
5. O histórico da síntese mostra "replay da #N".

## Motivo
Com os documentos de hoje, o replay reaproveita o pipeline inteiro sem caminho paralelo, e as análises das peças que
não mudaram saem do cache do dono (mesmo texto, mesmo retrato): o custo fica na ligação e na redação. Perguntar
antes de gastar mantém a regra de sempre mostrar a estimativa (D5), mesmo fora da tela.

## Alternativas consideradas
- **Só preparar e deixar a aprovação para o dono na tela:** descartada pelo responsável; o replay é ferramenta de
  quem desenvolve e avalia, e a execução ficaria parada esperando.
- **Cópia fiel do retrato da original** (documentos, eventos, fases, unidades e índice, sem reler o processo):
  descartada pelo responsável; reprodução exata, mas com um segundo caminho de preparação para manter e sem testar
  as mudanças nas regras de fases e de unidades, que são justamente o que se quer comparar.
- **Usar a decisão do dono (`DecisaoGate`) para registrar a aprovação:** descartada; atribuiria ao dono uma
  aprovação que ele não deu. A transição sem autor diz que foi o sistema.

## Consequências
- Migração `0015_replay_de`.
- Comparar original e replay é olhar as duas na tela ou nas estatísticas; a avaliação automática é da S11
  (`avaliar_sintese`).
- O retrato guarda o identificador do modelo: se ele sair do catálogo ou perder os provedores com ZDR, o replay
  falha como uma geração normal (erro de configuração do perfil).
