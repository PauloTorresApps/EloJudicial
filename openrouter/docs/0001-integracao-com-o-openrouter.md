# 0001. Integração com o OpenRouter: catálogo, perfis de uso e registro das gerações

- **Status:** Aceita (implementada em 2026-12-04; status corrigido na conferência de 2026-12-09)
- **Data:** 2026-12-04
- **Origem:** pedido do usuário (módulo para consumir as APIs do OpenRouter e gerenciar os modelos)

## Contexto

O EloJudicial vai usar modelos de linguagem (resumo de peças, classificação, os "agentes de IA"
previstos em `config/celery.py`). O OpenRouter dá acesso a centenas de modelos, de vários
provedores, por uma única API compatível com a da OpenAI, e informa preço, contexto e
parâmetros de cada modelo.

Os prompts vão levar dados de processos. A chave da API dá acesso a créditos pagos.

## Decisão

1. **App próprio, `openrouter`**, com um cliente só de transporte (`openrouter/cliente.py`), sobre
   `urllib` da biblioteca padrão, como `judicial/http.py`: nenhuma dependência nova. Recursos da API
   usados: `GET /models`, `GET /embeddings/models`, `GET /models/{id}/endpoints`, `GET /providers`,
   `GET /key`, `GET /credits`, `GET /generation`, `POST /chat/completions` e `POST /embeddings`.
2. **A chave fica só na variável de ambiente** `OPENROUTER_API_KEY`, nunca no banco nem no admin
   (o mesmo princípio das senhas do MNI). A chave de gestão (`OPENROUTER_CHAVE_GESTAO`) é opcional e
   serve só para ver os créditos da conta. Sem chave, nenhuma requisição sai.
3. **Catálogo local (`Modelo`)**, copiado do `GET /models` pelo botão "Sincronizar catálogo" do admin
   ou por `manage.py sincronizar_modelos_openrouter`. A sincronização não libera nem bloqueia nada:
   **só modelos liberados pela administração** (`habilitado`) podem ser usados. Os que saem do
   catálogo do OpenRouter ficam marcados (`disponivel = False`), não são apagados, e o admin avisa
   quais perfis ativos dependiam deles.
4. **O código pede pelo perfil, não pelo modelo** (`openrouter.servico.completar('resumo', ...)`). O
   `Perfil` define o modelo principal, os modelos reserva (parâmetro `models` do OpenRouter, tentados
   em ordem se o principal falhar), o prompt de sistema, temperatura, máximo de tokens, outros
   parâmetros em JSON e o roteamento entre provedores (`provider`: ordenação, preferidos,
   excluídos, `allow_fallbacks`). Trocar de modelo é configuração, sem deploy.
5. **Por padrão, só provedores que não treinam com os dados** (`provider.data_collection = deny`).
   O perfil pode exigir ainda provedores sem retenção (ZDR).
6. **Cada chamada fica em `Geracao`** (perfil, usuário, origem, modelo usado, provedor, tokens, custo
   em USD, duração, erro), **sem o prompt nem a resposta**. O custo vem do `usage` da resposta; o
   botão "Atualizar pelo OpenRouter" completa com o `GET /generation`. O log tem uma linha por
   requisição (método, caminho, status, tempo), nunca o corpo nem a chave.
7. **Admin:** modelos (filtros por preço, autor, modalidade; liberar/bloquear; provedores de cada
   modelo; situação da chave e dos créditos), perfis (com o botão "Testar perfil", que faz uma
   requisição mínima) e gerações (só leitura, com resumo de uso do dia e dos 30 dias).

## Alternativas consideradas

- **SDK da OpenAI apontado para o OpenRouter:** traria dependências (httpx, pydantic) para o que
  são poucas chamadas JSON; e as extensões do OpenRouter (`models`, `provider`, custo) ficariam
  fora da tipagem do SDK.
- **Chave no banco, editável no admin:** mais cômodo, mas exporia um segredo com valor financeiro
  a quem tem acesso ao admin e aos backups do banco.
- **Chamar o modelo direto no código:** cada troca de modelo exigiria deploy, e não haveria um
  lugar único para a política de dados dos provedores.

## Consequências

- Uma chamada pode levar minutos (`OPENROUTER_TIMEOUT`, 180 s): em telas, deve ser feita numa
  tarefa do Celery, como a ingestão (ingestao/docs/0002).
- O OpenRouter não é tribunal: não passa pelo limitador do MNI. Os limites de requisições são os da
  própria chave (consultáveis em "Situação da conta").
- ~~Ainda não há uso do módulo pelo restante do sistema~~ A síntese usa o módulo desde a
  [sintese/0008](../../sintese/docs/0008-llm-pelo-openrouter-com-perfis-por-etapa.md). Os perfis serão criados conforme as
  funcionalidades de IA forem implementadas.
- A sincronização do catálogo é manual (não há Celery beat). Se for preciso, uma tarefa periódica
  pode chamar `catalogo.sincronizar_modelos()`.
