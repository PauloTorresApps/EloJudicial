# 0002. Reconhecimento dos avisos urgentes

- **Status:** Aceita (implementada em 2026-12-01: `judicial/avisos.py`, `judicial/mni/`,
  migração `0020`). O item 2, "uma vez ligada, fica ligada", foi substituído pela
  [0012](0012-sincronizacao-dos-avisos-com-o-tribunal.md). Também pela 0012, o último subitem do item 1
  ("as duas levam o mesmo `todosPrazos` do Painel") não vale mais: as duas consultas sempre pedem
  `todosPrazos=true`. Pela [0013](0013-painel-espelha-as-caixinhas-do-eproc.md), o indicador de urgentes
  do resumo (item 3) conta processos, com o número de avisos no detalhe.
- **Data:** 2026-12-01
- **Origem:** pedido do responsável pelo projeto (os urgentes são os avisos mais sensíveis e
  precisam do maior destaque); abordagem proposta pela análise e aprovada

## Contexto

Os avisos urgentes precisam de destaque máximo, mas nem todos chegam com `tipoComunicacao` = `URG`.
No eproc (`MniTiposRN::getModalidadeTipoComunicacao`), o MNI 3.0 é consultado com "separar
audiência" ligado, e o tipo da resposta vem:

- de `IAD`, quando o aviso tem audiência;
- senão, do tipo cadastrado para o **evento** que gerou o aviso (`EventoJudicialMniTipoComunicacao`),
  por exemplo `IDC` ou `IST`.

O tipo real do aviso (código 5, "Urgente") fica oculto. Já o filtro `tiposAviso` da requisição
(`MniConsultarAvisosPendentesRN`) filtra pelo tipo real. Ou seja, só a consulta com
`<tip:tiposAviso>URG</tip:tiposAviso>` diz com certeza quais avisos são urgentes.

Dois fatos do eproc pesam na decisão:

- a consulta não "consome" o aviso: ele volta enquanto estiver pendente;
- a resposta traz até 20 mil avisos (`LIMITE_RETORNO_AVISOS`).

## Decisão

1. **Duas requisições em sequência a cada consulta de avisos**, nunca em paralelo: primeiro só os
   urgentes (`tiposAviso=URG`), depois todos. O limitador (`judicial/limitador.py`) espaça as duas.
   - Os urgentes vêm primeiro para ficarem gravados mesmo que a consulta geral falhe ou passe do
     limite de tamanho.
   - Se a consulta de urgentes não der certo (por exemplo, senha recusada), a geral não é feita.
   - As duas levam o mesmo `todosPrazos` do Painel.
2. **Marca própria no aviso guardado** (`AvisoPendente.urgente`), independente do tipo. Ela é ligada
   quando o aviso vem na consulta de urgentes ou chega com o tipo `URG`. Uma vez ligada, fica ligada,
   inclusive para um aviso já guardado que só depois é reconhecido como urgente. Cada resposta
   guardada (`ConsultaAvisos.tipos_aviso`) registra o filtro pedido.
3. **Destaque:**
   - no Painel, um bloco "Urgentes" no topo, acima das seções, sempre aberto, em vermelho e com o
     tipo de cada aviso;
   - nas seções, o aviso também fica no grupo do seu tipo, com a etiqueta "urgente";
   - no resumo, o total de urgentes;
   - na lista de Processos, a etiqueta "urgente".
4. **MNI 2.2.2** (PJe, e-SAJ, Projudi): o `tipoConsultarAvisosPendentes` não tem `tiposAviso`, então
   só a consulta geral é feita (`ClienteMNI.FILTRA_TIPOS_AVISO`). O cliente recusa pedir um tipo nessa
   versão, porque sem o filtro o tribunal devolveria todos os avisos. Nesses sistemas, só o tipo
   `URG` da resposta marca o aviso como urgente. No próprio eproc, a versão 2.2 devolve as intimações
   como `INT`.

A migração `0020` marca como urgentes os avisos já guardados com o tipo `URG`.

## Alternativas consideradas

- **Uma consulta por tipo de aviso** (CIT, INT, IDC…): cerca de 12 requisições por consulta,
  contra a regra de não fazer rajadas ao tribunal.
- **Confiar só no `tipoComunicacao` = `URG`:** não é confiável, pelo motivo do contexto.
- **Consulta geral sem os urgentes:** o MNI não tem filtro de exclusão. Listar todos os outros tipos
  não economiza requisição e perderia avisos de tipos novos.

## Consequências

- Cada consulta de avisos passa a fazer uma requisição a mais. Ela é pequena, porque só traz
  urgentes, e sai espaçada pelo limitador.
- No Painel, o urgente aparece duas vezes: no bloco do topo e no grupo do seu tipo.
- Em ambientes MNI 2.2.2, urgentes enviados com outro tipo continuam sem ser reconhecidos.
