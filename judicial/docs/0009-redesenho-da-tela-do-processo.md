# 0009. Redesenho da tela de detalhes do processo

- **Status:** Aceita
- **Data:** 2026-12-08
- **Origem:** pedido do responsável pelo projeto, a partir do canvas "EloJudicial · Detalhes do processo"

## Decisão
1. **Estrutura:** topo com o número do processo (e botão de copiar); capa com classe · competência,
   situação, prioridades e sigilo em pílulas, "Sincronizado em", o campo **Chave do processo** e o
   botão **Atualizar** (mantidos como em [0008](0008-chave-do-processo-na-consulta.md)), e o resumo em
   grade; atalhos (âncoras) para as seções; partes em colunas por polo, com os representantes numa
   caixa; assuntos e informações adicionais lado a lado, recolhíveis; eventos com a faixa de
   seleção para a ingestão (com "Limpar seleção"), data e hora empilhadas e o rodapé com itens por
   página e paginação.
2. **Partes (decisão do responsável):** o polo ativo e o polo passivo (códigos `AT` e `PA`, com o nome
   que o tribunal der: Autor, Agravante, Réu, Agravado…) ficam sempre no alto, lado a lado e
   dividindo a largura, com o ativo à esquerda mesmo que o tribunal mande o passivo antes. Os demais
   polos, de qualquer tipo e em qualquer quantidade (terceiro, assistente, perito…), vêm abaixo, um
   embaixo do outro, cada um com a largura inteira, na ordem do tribunal. No celular, tudo empilha.
3. **Estilos em `core/static/elojudicial/tema.css`** (classes `elo-*` com os tokens `--elo-*`, claro e
   escuro), como no Painel: o CSS do Unfold vem compilado só com as classes que ele usa.
4. **Fora do redesenho**, por não haver dado ou função hoje: a coluna "Movimentado por" (o MNI não
   traz o responsável pelo evento no que guardamos), o botão de
   copiar a chave de consulta (a chave não vem do tribunal: é o usuário que a informa) e a troca do
   "Atualizar" por "Sincronizar agora" (o botão continua com o nome e o comportamento atuais).
5. **Filtro "Só com documentos"** (acrescentado depois, a pedido do responsável): no navegador, como a
   pesquisa e a paginação (`eventos.js`), sem consultar o tribunal. Conta como evento com documentos
   o que tem documentos na lista ou só os identificadores deles (`total_documentos`), marcado no
   servidor com `data-documentos` na linha. Combina com a pesquisa e volta à página 1; só aparece se
   algum evento tiver documentos. Não muda a seleção para a ingestão: os documentos marcados em
   eventos escondidos continuam marcados e são enviados.
