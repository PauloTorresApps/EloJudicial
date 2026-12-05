# 0003. Retrato da configuração do perfil

- **Status:** Aceita
- **Data:** 2026-12-05
- **Origem:** plano da síntese ([planos/sintese.md](../../planos/sintese.md), tarefa S3.1), consequência da
  [0002](0002-perfis-editaveis-guardam-os-prompts.md)

## Contexto
Os perfis são editáveis no admin a qualquer momento (0002). Uma tarefa longa, como a síntese de um
processo, faz dezenas de chamadas: se o perfil mudar no meio, parte delas usaria uma configuração e parte
outra, e quem usa o resultado não saberia qual valeu.

## Decisão
- `servico.retrato(perfil)` devolve a configuração efetiva como dict serializável em JSON: modelo,
  reservas utilizáveis, prompt de sistema, temperatura, `max_tokens`, parâmetros extras e o objeto
  `provider` (com `data_collection` e `zdr`). Sem preços: mudam sem mudar o comportamento.
- `servico.hash_do_retrato(r)`: SHA-256 do JSON canônico, sem o id do perfil. Serve de chave de cache e
  de registro de "com que configuração isto foi feito".
- `servico.completar` aceita o retrato no lugar do perfil. O retrato vale como foi tirado, com uma
  exceção: se a administração bloquear o modelo (ou ele sair do catálogo) depois, a chamada é recusada
  (`PerfilIndisponivel`). A geração continua ligada ao perfil, se ele ainda existir.

## Alternativas consideradas
- **Histórico de versões do perfil** (tabela a cada edição): mais completo, mas é estrutura nova para um
  problema que o retrato guardado por quem usa resolve.
- **Proibir editar perfis em uso:** travaria a administração durante execuções longas.

## Consequências
- Quem usa o retrato guarda o dict e o hash junto do resultado (a síntese, na `Execucao`).
- `montar_corpo` e `completar` aceitam perfil, chave ou retrato.
