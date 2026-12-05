# 0008. LLM só pelo `openrouter`, um perfil por etapa, esquema de saída fora do prompt

- **Status:** Aceita
- **Data:** 2026-12-04
- **Origem:** decisão do responsável pelo projeto (D1 e D9 do [plano](../../planos/sintese.md))

## Contexto
O módulo [`openrouter`](../../openrouter/docs/README.md) já dá acesso aos modelos por perfis de uso
editáveis no admin (modelo, reservas, prompt, parâmetros, roteamento, política de dados) e registra
cada chamada em `Geracao`, sem o conteúdo.

## Decisão
- O módulo chama a LLM **só por `sintese/llm.py`**, que usa `openrouter.servico`. Nenhum outro
  arquivo importa `openrouter`, e nenhum fala HTTP com provedores.
- **Um perfil por etapa:** `sintese-mapear`, `sintese-vincular`, `sintese-consolidar` e
  `sintese-narrar`, criados pelo comando `criar_perfis_sintese`, que não sobrescreve perfis
  existentes. Os prompts vivos ficam nos perfis; os de `prompts_padrao/` são só a semente.
- **O esquema de saída fica no código** (`dataclasses` + JSON Schema em `response_format`,
  revalidado localmente), não no prompt editável. Sem Pydantic e sem dependência nova.
- Cada execução grava o **retrato** da configuração de cada perfil no início e o usa em todas as
  chamadas ([openrouter/0002](../../openrouter/docs/0002-perfis-editaveis-guardam-os-prompts.md)).
- O custo de uma execução é a soma das `Geracao` com `origem` `sintese:<execucao>:<etapa>`.

## Alternativas consideradas
- **Gateway e adaptadores próprios por provedor:** duplicaria o `openrouter`.
- **Prompts versionados no repositório:** cada ajuste exigiria deploy (ver openrouter/0002).
- **Pydantic:** dependência nova, recusada pela openrouter/0001 pelo mesmo motivo.

## Consequências
- Trocar de modelo ou ajustar um prompt é configuração no admin, sem deploy.
- A síntese não roda sem os quatro perfis ativos, com modelo liberado e com suporte a saída
  estruturada: a tela de geração avisa antes de gastar.
