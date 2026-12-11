# 0020. "Abrir prazo" continua no aviso de pedido de dilação de prazo; outros tribunais seguem adiados

- **Status:** Aceita
- **Data:** 2026-12-11
- **Origem:** escolha do responsável pelo projeto, sobre duas pendências antigas (planos/pendencias.md, A6).

## Contexto
1. O eproc manda, entre os avisos pendentes, os pedidos de dilação de prazo ([0013](0013-painel-espelha-as-caixinhas-do-eproc.md)).
   Não são intimações, e a lista de avisos mostra para eles o mesmo botão "Abrir prazo" ([0003](0003-abertura-de-prazo.md)).
   Ficou em aberto se o botão devia sumir nesse caso.
2. Um cliente próprio para o Projudi do TJAM (e outros tribunais além dos já cadastrados) estava adiado até alguém
   pedir.

## Decisão
1. **O botão "Abrir prazo" continua** em todo aviso, inclusive no pedido de dilação: é com ele que o usuário dá
   ciência no movimento e abre o prazo no tribunal, o que é primordial no uso.
2. **Outros tribunais continuam adiados**, sem previsão.

## Motivo
Esconder o botão tiraria do usuário a forma de dar ciência pelo sistema; a dúvida era só de rótulo, e o efeito do
botão é o que importa.

## Alternativas consideradas
- **Esconder o botão no pedido de dilação:** descartada pelo responsável.
- **Trocar o rótulo para "Dar ciência":** não pedida; o comportamento é o da abertura de prazo.

## Consequências
- Nada muda no código.
- O item sai das pendências.
