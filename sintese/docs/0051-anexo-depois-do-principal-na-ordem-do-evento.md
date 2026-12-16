# 0051. Na ordem do evento, o anexo fica logo depois do documento que o juntou

- **Status:** Aceita
- **Data:** 2026-12-15
- **Origem:** proposta técnica aceita pelo responsável pelo projeto, a partir da revisão de código da
  [0048](0048-ordem-dos-documentos-do-evento-pelo-modelo.md).
- **Complementa:** [0048](0048-ordem-dos-documentos-do-evento-pelo-modelo.md) e [0019](0019-referencia-a-anexo-do-mesmo-evento.md)

## Contexto
A 0048 manda ao modelo todos os documentos com texto de um evento, anexos incluídos (`DocumentoAnalisado.id_principal`
preenchido), e ele os ordena pela data do ato. O anexo costuma ser mais antigo que a peça que o juntou: a petição de
2015 junta o contrato de 2010. Pela data, o contrato passava à frente da petição.

Isso estragava o que vem depois. `Pecas.peca_do_evento` toma como peça principal do evento o primeiro documento não
formal, que passava a ser o contrato. A ligação estrutural ("Refer. ao Evento N") partia então do anexo e não da
petição, e a conferência do MAP que aceita o "anexo do mesmo evento, posterior" deixava de reconhecer a relação.

## Decisão
1. Ao reindexar (`ordem.aplicar_ordens`), cada anexo vai para logo depois do seu documento principal, quando o
   principal está entre os ordenados do evento (`ordem.anexos_depois_do_principal`).
2. As peças entre si seguem a ordem do modelo. Os anexos de uma mesma peça também, entre si.
3. O anexo cujo principal não foi ao modelo (sem texto, não ingerido, bloqueado) fica onde o modelo o pôs.
4. Os anexos continuam indo ao modelo: o texto deles ajuda a datar e situar a peça. A ordem devolvida pelo modelo
   fica gravada como veio (`OrdemDoEvento`); o alerta `ordem_do_evento` mostra a ordem aplicada.

## Motivo
O anexo é parte da peça que o juntou: a data do contrato diz quando o contrato foi firmado, não quando entrou no
processo. A ordem dos atos do processo é a da peça. Manter os dois juntos preserva a peça principal do evento e a
relação de anexo que as outras etapas usam.

## Alternativas consideradas
- **Tirar os anexos do que vai ao modelo:** mais barato, mas o modelo perderia o texto que ajuda a datar a peça, e
  o evento com uma peça e vários anexos deixaria de ser avaliado, mesmo que os anexos fossem atos distintos mal
  marcados pelo tribunal.
- **Pedir no prompt que o modelo mantenha o anexo depois da peça:** dependeria do modelo cumprir; a regra feita no
  código vale sempre e não muda o cache das ordens já avaliadas.

## Consequências
- Um evento em que o modelo só invertia anexo e peça deixa de ser reordenado e não ganha o alerta `ordem_do_evento`.
- Se o tribunal marcar como anexo um ato que não é (na migração de autos físicos, por exemplo), ele fica preso à
  peça. Nos casos conhecidos da migração, os documentos do evento não são anexos uns dos outros.
