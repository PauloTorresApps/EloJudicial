# 0014. Painel em "Precisa da sua atenção", audiências de hoje e Fila de trabalho por etapa

- **Status:** Aceita (implementada em 2026-12-09: `judicial/avisos.py`, `judicial/views_processos.py`,
  `_avisos_por_tipo.html`, `_audiencia.html`, `core/static/elojudicial/tema.css`)
- **Data:** 2026-12-09
- **Origem:** novo layout proposto pelo responsável pelo projeto num canvas de design ("Fila de
  trabalho"), com duas condições: a lista de cada tipo ("Abrir lista") continua recolhida, e cada
  cartão clicado leva à lista correspondente.
- **Nota (2026-12-09):** a coluna "Participação na etapa" (item 5) foi retirada a pedido do responsável pelo
  projeto. A barra só repetia a coluna "Processos" em forma de desenho, e a função dela não ficava clara.
  A tabela ficou com tipo, processos, avisos e "Abrir lista".
- **Substitui:** a forma de exibir dos itens 3 e 5 da [0013](0013-painel-espelha-as-caixinhas-do-eproc.md)
  (faixa de destaques e indicadores) e a ordem das seções.

## Contexto

O Painel tinha uma faixa com três destaques (urgentes, próximo prazo final, audiências de hoje), uma
fileira de indicadores por seção e, abaixo, todas as seções empilhadas, cada uma com os cartões
recolhidos dos tipos de aviso. Com 279 avisos na homologação, a página ficava longa: para chegar às
petições era preciso rolar por todos os cartões de "Aguardando abertura". Os destaques diziam *quantos*
urgentes e audiências havia, mas não *quais*: era preciso descer até o bloco dos urgentes.

## Decisão

1. **Resumo no topo:** "N processos com N avisos pendentes", situação da consulta, o toggle "Todos os
   prazos" e o botão "Consultar avisos pendentes", como antes.
2. **"Precisa da sua atenção"** (`#avisos-urgentes`), ao lado das audiências:
   - cada aviso urgente numa linha própria: número com o botão de copiar, evento, movimento, tipo,
     classe, rito, juízo, destinatário e a situação do prazo, com o botão **Abrir prazo** (o mesmo
     diálogo de confirmação das listas) quando o prazo pode ser aberto;
   - uma linha com os prazos finais que vencem nos próximos dias (`resumir_prazos`) e o "Ver prazos",
     que abre a etapa "Prazo aberto";
   - sem urgentes nem prazos, um estado calmo. Usa todos os avisos: o toggle não esconde um urgente nem
     um prazo que está acabando (0012).
3. **"Audiências de hoje"**: a pauta do dia em ordem de horário, com a descrição da audiência, o número
   do processo e o link para ele. Mostra 4 e um "Ver todas (+N)" para as demais. Sem audiência hoje,
   mostra a próxima. `resumir_audiencias` passa a devolver, para cada audiência, o horário e um dos
   avisos (`Audiencia`).
4. **"Fila de trabalho"**: uma aba por seção (etapa), na ordem do trabalho: **aguardando abertura →
   prazo aberto → petições pendentes → aguardando audiência → outros avisos** (`SECOES`). Cada aba mostra
   os processos (número grande) e os avisos da etapa, na cor da etapa (as do canvas: ciência azul
   `#1E4B8F`, prazo âmbar `#B7791F`, petição roxo `#6B5BA8`, audiência verde-azulado `#2F7D6D`; outros
   em cinza). A aba selecionada ganha a borda na cor da etapa e fundo azul-claro. Clicar numa aba mostra a lista
   dela. Abre na primeira etapa com avisos (`etapa_inicial`).
5. **Tabela dos tipos de aviso da etapa:** tipo (com a etiqueta "urgente" e o ícone de petição),
   processos, avisos, barra da participação na etapa (`<progress>`, sobre a soma dos processos das linhas,
   `processos_nos_grupos`) e **Abrir lista**. A lista dos
   avisos do tipo (`_grupo_avisos.html`, a mesma de antes) fica recolhida e abre numa linha logo abaixo.
6. **Garantia mantida** (0013, item 4): todas as abas e listas estão no HTML (só ocultas pelo Alpine);
   com o toggle ligado, todo aviso pendente aparece em exatamente uma etapa e um tipo.

## Alternativas consideradas

- **Manter as seções empilhadas e só trocar os destaques:** não resolve o comprimento da página nem a
  distância até as petições.
- **Abas com carregamento sob demanda (htmx):** cada troca de aba faria uma requisição. A página já
  traz todos os avisos guardados; trocar de aba no navegador é imediato e funciona sem rede.
- **Abrir a lista do tipo ao clicar na aba:** em "Aguardando abertura" (132 processos) a aba abriria
  uma lista enorme. Pedido explícito: as listas continuam recolhidas.

## Consequências

- A ordem das seções mudou (aguardando abertura antes de prazo aberto) também em `separar_por_situacao`.
- Os urgentes aparecem duas vezes: na atenção (aviso por aviso) e no tipo da sua etapa, como no bloco
  de urgentes anterior (0002).
- As classes `elo-kpi*`, `elo-destaques` e `elo-urgentes*` saíram do tema; as novas são `elo-quadro*`,
  `elo-hoje`, `elo-atencao-*`, `elo-pauta-*`, `elo-fila-*` e `elo-barra`. Os nomes `elo-cartao` e
  `elo-etapa*` não servem: já existem no tema (página do processo e etapas da síntese) e as regras deles,
  mais abaixo no arquivo, desmontavam o layout (as abas ficavam empilhadas).
- Sem JavaScript, só a etapa inicial fica visível; a página depende do Alpine, como o resto do Painel.
