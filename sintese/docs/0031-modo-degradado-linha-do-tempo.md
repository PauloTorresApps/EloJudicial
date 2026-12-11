# 0031. Modo degradado: a linha do tempo sem IA, por escolha e como reserva

- **Status:** Aceita
- **Data:** 2026-12-11
- **Origem:** escolha do responsável pelo projeto entre as opções da S10.4
  ([planos/sintese.md](../../planos/sintese.md)), "modo degradado com a linha do tempo determinística"; o conteúdo
  da linha do tempo e o comportamento nas fases já redigidas são proposta técnica aceita.

## Contexto
O plano pedia um modo degradado, sem detalhar quando ele entra nem o que mostra. Até aqui, qualquer falha na
redação de uma fase (IA fora do ar, orçamento esgotado, resposta fora do esquema três vezes, tempo esgotado) levava a
execução a FALHOU e perdia o que já tinha sido pago e calculado. E quem só queria a sequência dos atos tinha de
pagar a geração inteira.

## Decisão
1. **Duas entradas.** (a) **Por escolha:** na execução PREPARADA, ao lado de "Aprovar e gerar", o botão "Só a
   linha do tempo, sem IA", sem custo: PREPARADA → CONSOLIDANDO direto (transição com o autor), sem análise das
   peças nem ligação pela IA; alerta `modo_degradado` de informação. (b) **Como reserva:** quando a redação de uma
   fase falha por qualquer motivo, a execução não vai para FALHOU; daquela fase em diante, vira linha do tempo, com
   o alerta `modo_degradado` de **erro** (pesa no escore) trazendo o motivo da falha.
2. **O que é a linha do tempo de uma fase** (`linha_do_tempo.texto`): cada evento, com a data e a descrição do
   movimento, e os documentos juntados nele, com as citações (convertidas para "[evento N.S, arquivo]");
   documento não ingerido marcado; evento acima do teto de sigilo só como "evento sigiloso", como no índice.
   Gravada como `NarrativaFase` de origem `linha_do_tempo`.
3. **Estado das fases sem IA** (`EstadoFase` de situação `sem_ia`): o estado anterior com a vigência recalculada
   pelos movimentos e pelos recursos (`estado.com_vigencia`); na escolha, os vínculos são só os das regras
   (camadas 1–3, sem a IA). Nenhum item novo.
4. **O que a síntese mostra** (`Execucao.sem_ia_desde_fase`: 1 na escolha, N na reserva): o aviso no topo do
   texto e da Olhadinha; a "Situação atual" traz só a situação do processo e a vigência das decisões, **sem** a
   lista de pedidos, determinações e obrigações (na reserva, ela pararia na fase anterior à falha e enganaria);
   as narrativas das fases já redigidas pela IA ficam. A verificação, a Olhadinha e a revisão do dono seguem
   iguais: a síntese degradada também espera a confirmação.
5. Erro ao montar a própria linha do tempo (tarefa `montar_linha_do_tempo`) leva a FALHOU, como antes.

## Motivo
A linha do tempo vem só de dados que o sistema já tem e não depende do modelo: é a melhor resposta possível quando
a IA não responde, e é útil por si (de graça) para quem só quer a sequência dos atos. Aproveitar as fases já
redigidas evita perder o gasto feito; esconder os itens do estado evita mostrar uma situação velha como atual.

## Alternativas consideradas
- **Só como reserva** ou **só como opção do usuário:** descartadas pelo responsável em favor das duas.
- **Situação atual com os itens até a fase anterior à falha:** descartada; pedidos dados como pendentes podem ter
  sido decididos nas fases seguintes.
- **Na reserva, refazer a síntese inteira como linha do tempo:** descartada; jogaria fora as narrativas pagas e
  conferidas das fases anteriores.
- **Estado novo da execução (ex.: DEGRADADA):** descartado; a execução degradada passa pelos mesmos estados e pela
  mesma revisão. O campo `sem_ia_desde_fase` basta para a montagem, a Olhadinha e o acompanhamento.

## Consequências
- Migração `0014_modo_degradado`: o campo `Execucao.sem_ia_desde_fase` e as situações `sem_ia` (estado da fase) e
  `linha_do_tempo` (narrativa).
- A falha da análise das peças (MAP) continua levando a FALHOU (peça essencial sem análise, nenhuma analisada); o
  usuário pode gerar de novo e escolher só a linha do tempo.
- Sem a leitura das peças, a vigência trata como decisão o que a tabela de tipos chama de decisório (despachos e
  termos de audiência aparecem como "vigente"), como já acontecia com as peças não analisadas.
- Mudança no código da síntese só vale nos workers depois de `docker compose restart worker-ia`.
