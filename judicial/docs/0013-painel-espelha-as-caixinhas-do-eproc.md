# 0013. Painel com as petições à parte e indicadores por processo, como o painel do eproc

- **Status:** Aceita (implementada em 2026-12-09: `judicial/avisos.py`, `_avisos_por_tipo.html`,
  `_grupo_avisos.html`)
- **Nota (2026-12-09):** a forma de exibir dos itens 3 e 5 (faixa de destaques e indicadores
  `elo-kpi`) e a ordem das seções foram substituídas pela [0014](0014-painel-em-fila-de-trabalho.md).
  Continuam valendo os itens 1, 2 e 4 e a contagem por processo do item 3, agora nas abas das etapas.
- **Data:** 2026-12-09
- **Origem:** comparação feita pelo responsável pelo projeto entre as caixinhas do painel do eproc
  (homologação do TJTO, login MP123614) e o Painel do EloJudicial, logo depois de uma consulta.
  Mudança feita com a condição de que todos os avisos devolvidos pelo `consultarAvisosPendentes`
  continuem exibidos e contados.

## Contexto

A comparação (consulta às 09:52 de 2026-12-09, exports do eproc às 09:54) mostrou:

| Caixinha do eproc | eproc | EloJudicial (antes) |
|---|---|---|
| Processos pendentes de citação/intimação | 133 linhas, 132 processos | 132 processos em "Aguardando abertura", misturados a 48 processos de petições |
| Relatório Final - Polícia | 46 | 40 (RELATÓRIO FINAL IPL) + 5 (DILIGÊNCIA CUMPRIDA COTA/MP) |
| Pedidos de Dilação de Prazo Pendentes | 2 | 2 (PEDIDO DE DILAÇÃO DE PRAZO) |
| Pedidos de Apreciação do MP Pendentes | 1 | 1 (APRECIAÇÃO MP) |
| Inquéritos em Tramitação Direta | 116 linhas, 115 processos | 0 |
| Movimentações Pendentes | 7 | 0 |

- Tudo o que o MNI entrega estava no EloJudicial. A única diferença em aberto é um processo da lista
  de "Relatório Final": o eproc conta 46, e 45 foram conferidos.
- **Tramitação direta** (aviso de inquérito novo, com confirmação de visualização) e **movimentações
  pendentes** (minutas preparadas no eproc e ainda não protocoladas) não são comunicações do tribunal.
  Elas não vêm pelo `consultarAvisosPendentes`, e o Painel não tem como mostrá-las pelo MNI.
- As petições (avisos com `outroParametro tipoPeticao`) chegam com a situação "Aguardando Abertura" e
  ficavam na mesma seção das intimações. No eproc, elas ficam em caixinhas próprias.
- O tribunal manda cada petição 2 ou 4 vezes, com `idAviso` diferentes e o mesmo destinatário, evento e
  horário: 98 avisos para 48 processos. As caixinhas do eproc contam processos, e o Painel destacava
  avisos. Por isso os totais pareciam não bater.

## Decisão

1. **Seção "Petições pendentes"** (`PETICOES`), logo depois de "Aguardando abertura". Todo aviso com
   tipo de petição vai para ela, seja qual for a situação (`secao_do_aviso`). As demais seções seguem
   a situação no tribunal, agrupadas por tipo de comunicação.
2. **Cartões iguais às caixinhas do eproc** (`CAIXAS_DE_PETICAO`):
   - "Relatório Final - Polícia": RELATÓRIO FINAL IPL e DILIGÊNCIA CUMPRIDA COTA/MP;
   - "Pedidos de Dilação de Prazo": PEDIDO DE DILAÇÃO DE PRAZO;
   - "Pedidos de Apreciação do MP": APRECIAÇÃO MP.

   Um tipo de petição fora dessa lista ganha cartão próprio, com o nome do tipo. Nenhum aviso fica de
   fora. Dentro do cartão, cada aviso mostra o seu tipo de petição.
3. **Indicadores por processo.** O valor de cada indicador (total, urgentes e seções) é o número de
   processos, como nas caixinhas do eproc. O número de avisos aparece no detalhe. Os cartões já
   mostravam "N processos · N avisos".
4. **Garantia:** com o toggle "Todos os prazos" ligado (o padrão), todo aviso pendente guardado aparece
   em exatamente uma seção e um cartão, e é contado uma vez. Há um teste dessa propriedade
   (`test_todo_aviso_aparece_e_e_contado_uma_vez`), e ela foi conferida com os dados reais da
   homologação: 279 avisos pendentes, 279 exibidos, sem repetição. O bloco "Urgentes" no topo continua
   repetindo os urgentes por destaque (0002). Desligado, o toggle esconde os de prazo aberto (0012).

5. **Destaques lado a lado, no topo do resumo.** Pedido do responsável pelo projeto: urgentes, próximo
   prazo final e audiências precisam ser notados.
   - Três cartões maiores, numa faixa própria (`elo-destaques`), sempre presentes. Sem nada a destacar,
     cada um aparece em estado calmo: "nenhum aviso urgente", "nenhum prazo em curso", "nenhuma
     audiência marcada".
   - **Audiências hoje** substitui o indicador "Aguardando audiência". Mostra quantas audiências há
     hoje e os horários; sem audiência hoje, mostra a próxima. Vários avisos da mesma audiência (mesmo
     processo e horário) contam uma vez (`resumir_audiencias`). A seção "Aguardando audiência"
     continua no corpo do Painel.
   - Os destaques usam todos os avisos pendentes: o toggle "Todos os prazos" não os filtra.
   - Abaixo da faixa ficam os indicadores comuns: total de processos e uma seção por indicador.

## Resultado com os dados da homologação

| Seção / cartão do EloJudicial | Processos | Avisos | eproc |
|---|---|---|---|
| Aguardando abertura | 132 | 133 | citação/intimação: 133 linhas, 132 processos |
| Petições › Relatório Final - Polícia | 45 | 92 | 46 |
| Petições › Pedidos de Dilação de Prazo | 2 | 4 | 2 |
| Petições › Pedidos de Apreciação do MP | 1 | 2 | 1 |
| Intimações com prazo aberto | 13 | 13 | (não comparado) |
| Aguardando audiência | 35 | 35 | (não comparado) |

## Alternativas consideradas

- **Contar uma vez os avisos repetidos de uma petição:** a repetição pode ser só da homologação. Os
  avisos têm identificadores distintos e são gravados como o tribunal os manda. Com os indicadores por
  processo, a repetição não distorce mais os totais.
- **Deixar as petições como cartões dentro de "Aguardando abertura":** a seção não bateria com a
  caixinha de citação/intimação do eproc.

## Consequências

- O mapeamento das caixinhas foi observado na homologação do TJTO. Um tipo de petição novo aparece num
  cartão próprio até ser incluído em `CAIXAS_DE_PETICAO`.
- Fica em aberto a diferença de 1 processo no "Relatório Final - Polícia" (46 no eproc, 45 conferidos).
- Tramitação direta e movimentações pendentes continuam fora do Painel até existir uma fonte além do MNI.
