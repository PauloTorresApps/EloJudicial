# 0057. O anexo complementa a peça que o juntou

- **Status:** Aceita
- **Data:** 2026-12-18
- **Origem:** proposta técnica aceita pelo responsável pelo projeto (pendência A6, segunda proposta)
- **Complementa:** [0051](0051-anexo-depois-do-principal-na-ordem-do-evento.md)

## Contexto
A certidão carcerária 81.2 do 5000976-87.2013.8.27.2733 foi juntada com a petição de progressão 81.1. Nenhuma regra
ligava as duas: a certidão ia sozinha à camada 4 da ligação, que só recebia o resumo da petição (vazio, naquele
caso), e ficava sem vínculo. O eproc junta a petição e os documentos dela como documentos separados do mesmo
evento. Só às vezes os marca como vinculados ao principal (`DocumentoAnalisado.id_principal`).

## Decisão
Na camada 1 da ligação (`vinculos._anexos`, regras em `sintese/dados/regras_vinculo.toml`, seção `[anexo]`), o
anexo ganha o vínculo "complementa" com a peça que o juntou:
- **vinculado pelo tribunal:** o documento com principal, qualquer que seja o tipo, com confiança alta;
- **juntado no mesmo evento:** o documento de apoio (prova, cálculo, laudo, certidão, peça de investigação,
  comunicação, outro) que vem depois da peça principal do evento, quando ela é uma peça de parte ou do MP
  (inicial, resposta, petição, recurso, contrarrazões, alegações finais, manifestação do MP), com confiança média.

Decisão nunca é anexo, nem documento formal. O vínculo não desfaz um vínculo já proposto, e a referência lida pelo
MAP ao mesmo documento continua dando o tipo da relação.

## Motivo
O anexo é parte da peça que o juntou, e a síntese precisa ler os dois juntos. A lista dos tipos de apoio impede que
dois atos distintos do mesmo evento fiquem presos um ao outro: duas petições, ou os atos dos autos físicos migrados,
que vêm todos no evento 1.

## Alternativas consideradas
- **Ligar ao principal todo documento posterior do evento, menos as decisões:** prenderia ao primeiro documento os
  atos distintos dos autos migrados (o flagrante, a denúncia, as certidões) e a segunda petição do mesmo evento.
- **Deixar para a camada 4:** depende do modelo e gasta uma chamada por anexo, quando a estrutura do evento já diz
  a ligação.

## Consequências
- O anexo com vínculo não vai mais à camada 4: uma chamada a menos por anexo.
- O anexo depende da leitura correta da peça principal: se o tipo dela vier errado, o vínculo do mesmo evento não
  se forma (o do tribunal se forma sempre).
