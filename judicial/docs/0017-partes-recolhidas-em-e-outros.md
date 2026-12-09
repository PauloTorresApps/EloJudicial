# 0017. Polo com 3 ou mais partes mostra só a 1ª e recolhe as demais em "e outros"

- **Status:** Aceita (implementada em 2026-12-09: `templates/judicial/processos/_polo.html`, `core/static/elojudicial/tema.css`)
- **Data:** 2026-12-09
- **Origem:** o responsável pelo projeto apontou o processo 0008987-51.2026.8.27.2729, com muitos réus, em que
  a lista do polo passivo ocupava a tela de partes inteira; no eproc, o mesmo processo mostra só a 1ª parte e
  um "e outros".

## Contexto

A tela do processo listava todas as partes de cada polo, com os representantes de cada uma. Em processos com
muitas partes num polo, a coluna ficava longa, desalinhava o polo ativo e o passivo lado a lado e empurrava
os eventos para baixo.

## Decisão

Em qualquer polo (ativo, passivo, terceiros, vítimas etc.):

- com até 2 partes, todas aparecem, como antes;
- a partir de 3, aparece só a 1ª (com seus representantes), e as demais ficam num `<details>` recolhido,
  "e outros (N)", que se abre ao clicar, como o "e outros" do eproc.

O contador ao lado do nome do polo continua com o total de partes.

## Alternativas consideradas

- **Limite por número de representantes:** o que alonga a tela é a quantidade de partes; uma parte com
  vários advogados ainda é uma só e cabe na coluna.
- **Alpine.js para abrir e fechar:** o `<details>` nativo resolve sem JavaScript e é acessível pelo teclado.
- **Lembrar a escolha entre visitas:** não pedido; cada abertura do processo começa recolhida.

## Consequências

- A busca do navegador (Ctrl+F) por uma parte recolhida a encontra no Chrome (abre o `<details>`), mas não em
  todos os navegadores.
