# 0002. Perfis editáveis guardam os prompts; conteúdo sigiloso só com ZDR

- **Status:** Aceita
- **Data:** 2026-12-04
- **Origem:** decisão do responsável pelo projeto, ao revisar o plano da síntese de processos
  ([planos/sintese.md](../../planos/sintese.md))

## Contexto

A [0001](0001-integracao-com-o-openrouter.md) criou os perfis de uso: o código pede pelo perfil, e
o perfil define modelo, reservas, parâmetros, roteamento e um prompt de sistema, tudo editável no
admin. O plano da síntese propunha guardar os prompts de cada etapa em arquivos versionados no
repositório (`prompts/<etapa>/vN.md`), para que toda saída da LLM pudesse ser reproduzida e o
cache de extrações não misturasse versões.

As duas abordagens se chocam: ou o prompt é configuração (muda sem deploy) ou é código (muda com
commit).

Os prompts da síntese também levam texto de peças em segredo de justiça (nível de sigilo 1 e 2), e
o OpenRouter repassa esse texto ao provedor do modelo.

## Decisão

1. **Os prompts ficam nos perfis, editáveis no admin.** Ajustar um prompt, trocar de modelo ou
   mudar parâmetros é configuração, sem deploy. O texto inicial de cada prompt pode ficar no
   repositório, mas só como semente do comando que cria o perfil, nunca sobrescrevendo um perfil
   que já existe.
2. **O formato da saída não fica no prompt editável.** Quem precisa de saída estruturada define o
   esquema no código e o envia em `response_format`, revalidando a resposta localmente. Editar o
   prompt não pode quebrar o contrato de saída.
3. **Quem usa um perfil numa tarefa longa tira um retrato da configuração** (modelo, reservas,
   prompt, parâmetros, roteamento e política de dados) no início, guarda o retrato e o seu hash
   junto do resultado e usa o mesmo retrato em todas as chamadas da tarefa. A reprodutibilidade e
   o cache vêm desse retrato, não do histórico do perfil. A função que produz o retrato e a
   aceitação dele por `servico.completar` ainda não existem: entram com a síntese (tarefa S3.1
   do plano, com ADR própria).
4. **Conteúdo com nível de sigilo 1 ou 2 só vai a perfis com `somente_zdr` e
   `negar_coleta_dados` ligados** (provedores sem retenção e que não treinam com os dados). Sem os
   dois, o teto efetivo é 0: o conteúdo sigiloso não sai. A regra é aplicada por quem chama, sobre
   o retrato, antes de cada requisição.

## Alternativas consideradas

- **Prompts versionados no repositório:** reprodutibilidade direta pelo commit, mas cada ajuste de
  redação exigiria deploy, e haveria dois lugares para o prompt (o arquivo e o campo do perfil).
- **Histórico de versões do perfil no próprio `openrouter`** (uma tabela de versões a cada
  edição): mais completo, mas é estrutura nova para um problema que o retrato guardado por quem usa
  já resolve.
- **Sigilo liberado só com `data_collection = deny`:** mais modelos disponíveis, mas o provedor
  poderia reter o texto por algum tempo.
- **Nenhum conteúdo sigiloso até um contrato formal com o OpenRouter:** mais conservador, mas
  deixaria sem análise boa parte dos processos criminais e de família.

## Consequências

- Editar o prompt ou o modelo de um perfil invalida os caches que usam o hash do retrato: a
  próxima execução paga as chamadas de novo.
- Com ZDR, um modelo pode ficar sem provedor que atenda, e a requisição falha. É erro de
  configuração (escolher outro modelo ou reserva), não falha transitória. O botão **Testar perfil**
  mostra isso antes do uso.
- O registro do tratamento de dados (LGPD) com o OpenRouter continua como responsabilidade de
  produto. Ele não bloqueia o teto técnico, que já depende de ZDR + deny.
