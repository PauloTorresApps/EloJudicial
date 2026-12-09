# 0015. Prazo aberto em ordem de vencimento e linha dos prazos sempre âmbar

- **Status:** Aceita (implementada em 2026-12-09: `judicial/avisos.py`, `_avisos_por_tipo.html`,
  `core/static/elojudicial/tema.css`)
- **Data:** 2026-12-09
- **Origem:** pedido do responsável pelo projeto, ao conferir o Painel da
  [0014](0014-painel-em-fila-de-trabalho.md) com o canvas.

## Contexto

- Na etapa "Prazo aberto", a lista de cada tipo seguia a ordem das demais etapas: o processo com o aviso
  disponibilizado mais recentemente primeiro. Para quem trabalha os prazos, o que importa é quando vencem.
  A própria dica da etapa diz "priorize pela data de vencimento".
- A linha "N prazos vencem nos próximos 5 dias" mudava de cor pelo nível do próximo prazo: vermelha para
  hoje ou amanhã, âmbar dentro da janela, verde depois dela. No canvas, ela é sempre âmbar. O vermelho
  fica para os urgentes, logo acima, e as duas linhas competiam.

## Decisão

1. **Prazo aberto em ordem de vencimento** (`agrupar_por_vencimento`, `_por_vencimento`):
   - dentro de cada tipo, o processo com o prazo final mais próximo (`finalPrazo` do tribunal) vem primeiro;
   - dentro do processo, os avisos seguem a mesma ordem;
   - os avisos sem a data do tribunal ficam no fim, do mais recente ao mais antigo.

   As demais etapas continuam do aviso mais recente ao mais antigo.
2. **Linha dos prazos sempre âmbar.** Saem as variações `is-critico` e `is-tranquilo`, e também
   `ResumoDePrazos.nivel`, que só servia a elas. A urgência continua no texto: "O primeiro vence **amanhã**,
   10/12/2026".

## Consequências

- Um prazo que vence hoje não ganha mais destaque em vermelho no Painel. Ele aparece no texto da linha e no
  topo da lista de "Prazo aberto".
