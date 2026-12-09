# 0012. Avisos guardados espelham a consulta ao tribunal

- **Status:** Aceita (implementada em 2026-12-09: `judicial/avisos.py`, `views_processos.painel_avisos`,
  `views_sistemas.consultar_avisos`, migrações `0024` e `0025`). Substitui o item 2 da 0002 ("uma vez ligada,
  fica ligada").
- **Data:** 2026-12-09
- **Origem:** pedido do responsável pelo projeto. O banco de homologação do TJTO foi atualizado e
  trouxe outros avisos pendentes. Os avisos antigos continuaram no Painel, inclusive como urgentes,
  embora o tribunal já não os devolvesse. A abordagem foi discutida e aprovada nos três pontos abaixo.

## Contexto

Os processos são movimentados no eproc, não só pelo EloJudicial. Um aviso que de manhã é urgente
e aguarda abertura pode, à tarde, estar com o prazo aberto ou já não estar pendente.

O `consultarAvisosPendentes` devolve a situação do momento. Cada aviso volta enquanto estiver
pendente, com a situação atual. A 0002 já tinha registrado que a consulta não consome o aviso.
O código, porém, foi escrito com a premissa contrária, de que o tribunal entrega cada aviso uma
única vez. Isso tinha três efeitos:

- um aviso já guardado nunca era atualizado (`get_or_create` mantinha o registro original);
- nenhum aviso saía do Painel (nada desligava `pendente`);
- a marca de urgente nunca era desligada.

## Decisão

1. **Cada consulta geral concluída com sucesso define o que é exibido.**
   - Aviso novo: é criado.
   - Aviso já guardado que veio de novo: recebe todos os campos da resposta (situação, prazos,
     parâmetros, tipo, movimento, XML). Se tinha saído, volta a ficar pendente.
   - Aviso guardado que não veio: sai do Painel.
   - A consulta de origem (`consulta`) não muda. `visto_em` registra a última consulta em que o
     aviso veio.
2. **Sair do Painel não apaga o aviso.** O aviso recebe `pendente=False` e `encerrado_em`. O
   `ConsultaTeor` (ciência e teor recebido, que o tribunal não entrega de novo) depende do aviso
   por `CASCADE`, e o histórico serve de auditoria.
3. **Só uma resposta completa retira avisos do Painel.** Não retiram nada:
   - uma consulta recusada ou que deu erro;
   - uma resposta acima do tamanho máximo (`RespostaGrandeDemais`);
   - uma resposta com `LIMITE_RETORNO_AVISOS` (20 mil) avisos, que pode ter vindo cortada. Nesse
     caso o Painel mostra um alerta.
4. **A consulta ao tribunal sempre pede `todosPrazos=true`.** Com `false`, os avisos com prazo já
   aberto não vêm, e a ausência deles seria lida como "deixou de estar pendente". O toggle "Todos os
   prazos" passa a filtrar apenas a exibição (`filtrar_por_prazo`). Desligado, ele esconde os avisos
   "Aberto" e a seção de prazos abertos, como faria o tribunal com `todosPrazos=false`. O bloco dos
   urgentes e o indicador do próximo prazo final não são filtrados: o toggle não pode esconder um
   urgente nem um prazo que está acabando. Trocar o
   toggle redesenha a tela sem consultar o tribunal (`?so_filtro=1`). A preferência continua
   guardada.
   - **O toggle vem ligado por padrão**, a pedido do responsável pelo projeto: o Painel mostra tudo o
     que está pendente no tribunal, inclusive os prazos abertos e o próximo prazo final.
   - A migração `0025` liga o toggle para quem já tinha a preferência gravada. O sentido dele mudou
     (antes filtrava a consulta), e as posições desligadas eram, na maioria, o padrão antigo.
5. **Urgente segue a consulta de urgentes** (substitui o item 2 da 0002). Na consulta geral, um aviso
   é urgente se veio na consulta `tiposAviso=URG` feita antes dela ou se tem o tipo `URG`. Fora disso,
   a marca é desligada. No MNI 2.2.2, que não tem esse filtro, vale só o tipo `URG`.
6. **Como um aviso é reconhecido de uma consulta para outra.** Pelo `idAviso`. Sem ele, o que é raro,
   pelo processo, tipo, data de disponibilização e evento. Isso vale também para casar a resposta de
   urgentes com a geral.
6a. **Uma sincronização por vez para cada usuário.** A gravação trava a linha do usuário durante a
   transação. Assim, duas consultas simultâneas (duas abas, ou a consulta automática e o botão) não
   criam o mesmo aviso duas vezes: a segunda espera e já encontra o que a primeira gravou.
6b. **Datas sem fuso** (ex.: `AAAAMMDDHHMMSS` do MNI 2.2.2) são comparadas já no fuso padrão, como o
   Django as grava. Sem isso, todo aviso contaria como "atualizado" a cada consulta.
7. **Resumo no Painel.** Depois de cada consulta completa, o Painel mostra "N novos, N atualizados,
   N saíram" ou "sem alterações". A "Última consulta em" passa a ser a da última consulta geral
   bem-sucedida, ou seja, o momento da situação exibida.
8. A comparação é feita por usuário e ambiente, independentemente do login. Os avisos de um login
   anterior também saem na primeira consulta completa com o login novo.
9. **O processo de um aviso que saiu é sincronizado.** Pedido do responsável pelo projeto na mesma
   discussão: o processo continua guardado e precisa estar de acordo com o eproc, mesmo sem vir mais
   nos avisos.
   - O processo de um aviso que saiu perde a validade da sincronização: `sincronizado_em` fica
     vazio, na mesma transação que retira o aviso do Painel. A saída do aviso indica que algo mudou
     no tribunal depois da última sincronização.
   - Esses processos entram na fila (0004) pela regra de sempre, junto com os dos avisos que vieram.
     Sem a validade, eles não ficam de fora. A fila e a tela do processo não precisam de nenhum caso
     especial, e a tela deixa de mostrar o processo como sincronizado até a fila passar por ele.
   - A sincronização segue o fluxo de sempre: `consultarAlteracao` e só os conjuntos que mudaram.

## Alternativas consideradas

- **Apagar os avisos que não vieram:** perderia, por `CASCADE`, o registro da ciência e o teor
  recebido.
- **Manter `todosPrazos` como filtro da consulta e comparar só os avisos cobertos por ele:**
  dependeria de saber exatamente o que o eproc exclui com `false`. Seria frágil.
- **Manter a marca de urgente permanente (0002):** contraria o objetivo de mostrar a situação real.
  Um aviso que deixou de ser urgente no tribunal continuaria em destaque.

## Consequências

- O Painel reflete a última consulta completa, e não tudo o que já chegou um dia. A lista de
  Processos conta só os avisos pendentes nessa consulta.
- A resposta da consulta geral fica maior, porque sempre traz os prazos abertos.
- Cada aviso que sai gera, em segundo plano, um `consultarAlteracao` do seu processo, além do
  `consultarProcesso` dos conjuntos que mudaram. Isso é espaçado pela fila e pelo limitador.
- A sincronização é feita uma vez só, sobre as duas respostas (urgentes e geral). Os avisos já
  guardados são carregados de uma vez e gravados em lote, porque a resposta pode trazer até 20 mil
  avisos.
- O MNI não aceita mais o parâmetro `todos_prazos`: o envelope 3.0 manda sempre `todosPrazos=true`.
- Abrir o prazo pelo EloJudicial (`consultarTeorComunicacao`) desativa o aviso no eproc (0003). Ele
  aparece como "Aberto" até a próxima consulta e depois sai do Painel, porque o tribunal não o
  devolve mais. A ciência e o teor continuam guardados.
- Quem desligar o toggle deixa de ver os avisos com prazo aberto, inclusive os abertos pelo
  EloJudicial. O indicador do próximo prazo final e o bloco dos urgentes continuam (item 4).
- Para avisos guardados antes desta decisão, `visto_em` fica vazio até a primeira consulta completa.
  Nela, os que não vierem saem do Painel.
