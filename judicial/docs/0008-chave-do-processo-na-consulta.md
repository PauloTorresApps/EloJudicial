# 0008. Chave do processo enviada com o "Atualizar"

- **Status:** Aceita
- **Data:** 2026-12-08
- **Origem:** pedido do responsável pelo projeto
- **Alterada por:** [0010](0010-chave-do-processo-no-download-dos-documentos.md) e [0011](0011-chave-do-processo-fora-do-endereco.md) (a chave vai por POST, não no endereço)

## Contexto
Parte do processo (por exemplo, alguns documentos anexos) só é entregue pelo tribunal a quem
informa a chave do processo. No MNI 3.0, o `requisicaoConsultarProcesso` aceita parâmetros
adicionais (`<parametros nome="..." valor="..."/>`, o último elemento da sequência, onde já vai o
`incluirDescricoes`); o eproc lê dali a chave: `<parametros nome="chave" valor="111111"/>`.
O `tipoConsultarProcesso` do MNI 2.2.2 não tem parâmetros adicionais.

## Decisão
1. **Campo "Chave do processo" ao lado do botão "Atualizar"** na capa do processo (e nos cartões de
   erro, onde o botão também aparece). Enter no campo equivale a clicar no botão.
2. **A chave só vai ao tribunal com o "Atualizar"** (`?atualizar=1&chave=...`): as aberturas e as
   recargas automáticas da tela não a enviam. Ela não é guardada (nem no banco, nem na sessão);
   o campo volta preenchido só na resposta daquele "Atualizar".
3. **Com a chave, a consulta é a completa** (`consultarProcesso` com os três conjuntos), sem passar
   pelos hashes do `consultarAlteracao`: o que a chave libera não muda os hashes, e a consulta só
   pelos conjuntos que mudaram não traria nada novo. Os hashes são capturados de novo depois,
   como em toda sincronização completa.
4. **MNI 2.2.2: a chave é recusada** (`ACEITA_CHAVE_PROCESSO = False`) com um aviso na tela, em vez
   de ser ignorada em silêncio.

## Consequências
- O que a chave liberou fica gravado como o resto do processo. Uma sincronização posterior sem a
  chave (validade vencida com mudança nos documentos, fila dos avisos) pode deixar de trazê-lo;
  basta informar a chave e atualizar de novo.
- ~~O download do documento (`consultarDocumentosProcesso`) não leva a chave.~~ O tribunal a exige
  também ali: a [0010](0010-chave-do-processo-no-download-dos-documentos.md) estende o parâmetro ao
  download e passa a lembrar a chave na sessão (o que altera a decisão 2).
