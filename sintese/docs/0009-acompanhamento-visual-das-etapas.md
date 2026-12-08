# 0009. Acompanhamento visual das etapas, peça por peça

- **Status:** Aceita
- **Data:** 2026-12-08
- **Origem:** pedido do responsável pelo projeto

## Contexto
Durante a geração, a tela da execução mostrava só o estado e contadores ("peças analisadas: 17/27",
"fases redigidas: 2/4"). O usuário não via qual peça estava sendo analisada, quais já tinham terminado
nem quais deram problema, e só descobria as falhas na lista de alertas, ao fim.

## Decisão
1. **Etapas em lista** (`sintese/progresso.py`, `templates/sintese/_etapas.html`): Preparação, Análise
   das peças, Ligação entre as peças, Redação das fases e Sua revisão, cada uma concluída, em curso,
   aguardando o usuário, pendente, falhou ou interrompida. A etapa da falha vem da transição para
   FALHOU (ou DESCARTADA).
2. **Um item por peça ou fase** nas etapas que vão ao modelo de IA, com um ícone por situação:
   spinner (em processamento), check (concluída), alerta, erro, círculo vazio (na fila) e "fora da
   análise" (documento formal, fase sem peças). Abaixo do nome vão o evento, o rótulo, os trechos
   (documento grande, em várias unidades) e as observações: o motivo da falha, as páginas sem texto
   aproveitável, o bloqueio por sigilo, o vínculo indeterminado, a narrativa automática.
   - **Análise:** por documento (não por unidade). Erro se alguma unidade falhou; alerta se alguma foi
     bloqueada, tem páginas sem texto ou o documento tem alerta de aviso/erro das regras sobre o texto
     da peça (`ALERTAS_DA_ANALISE`). Os das outras etapas não se repetem aqui.
   - **Ligação:** só as peças que foram ao modelo (camada 4); as da fila não têm identidade até a tarefa
     começar e entram só na contagem ("3 peças na fila").
   - **Redação:** as fases em ordem; como vão uma de cada vez, a primeira sem estado é a da vez.
3. **O que está em processamento fica no cache, não no banco**: as tarefas `mapear_unidade` e
   `vincular_peca` marcam o item (`progresso.processando`) enquanto chamam o modelo, com prazo igual
   ao limite da tarefa (`self.time_limit`), e a marca sai mesmo com erro. Ícone e texto acessível de cada
   situação ficam numa tabela em `progresso.APARENCIA`; o template só os interpola. Uma tarefa esperando nova tentativa (erro
   transitório) volta a aparecer na fila. Os modelos são imutáveis e o desfecho já é gravado ao fim;
   uma coluna de "em processamento" exigiria migração e escrita a mais em cada tarefa.
4. **Mesma atualização de antes**: o fragmento do andamento é consultado a cada 3 s (htmx). As etapas
   abertas ou fechadas pelo usuário e a rolagem de cada lista ficam no `x-data` da seção
   (`etapasDaSintese`, em `sintese/static/sintese/etapas.js`), fora do trecho trocado. A etapa em curso (ou a que falhou) vem aberta; sem rolagem do usuário, a lista acompanha a
   peça em processamento. Os contadores antigos saíram: os resumos das etapas os substituem.
5. **Estilos** em `core/static/elojudicial/tema.css` (`elo-etapa*`, `elo-situacao--*`), com os tokens de
   cor do tema (claro e escuro), como na [judicial/0009](../../judicial/docs/0009-redesenho-da-tela-do-processo.md).

## Consequências
- Cada consulta do andamento lê as unidades, os resíduos e as fases da execução; com centenas de peças,
  é uma consulta por tabela, sem consultas por item.
- Se o worker cair no meio de uma chamada, o spinner some quando a marca vence (até o limite da tarefa).
- Processos muito grandes têm a lista rolável (até 26rem de altura) dentro da etapa.
