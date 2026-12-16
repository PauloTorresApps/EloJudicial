# 0052. A referência que decide prevalece; "indeterminado" na referência volta ao resultado da peça

- **Status:** Aceita
- **Data:** 2026-12-15
- **Origem:** proposta técnica aceita pelo responsável pelo projeto, a partir da revisão de código da
  [0049](0049-resultado-de-cada-referencia.md).
- **Complementa:** [0049](0049-resultado-de-cada-referencia.md) e [0013](0013-juncao-das-faixas-de-um-documento.md)

## Contexto
Desde a 0049, cada referência lida traz o resultado do comando da peça sobre o documento citado. Dois pontos perdiam
esse resultado:

1. **Referência repetida.** A junção das faixas (`juncao.juntar`) descartava as referências repetidas pelo par
   documento e relação e ficava com a primeira. Na decisão longa, dividida em duas faixas, a faixa 1 diz "quanto ao
   cálculo do evento 129, vista ao MP" (aprecia, `nao_se_aplica`) e a faixa 2 "HOMOLOGO os cálculos do evento 129"
   (aprecia, `homologado`). Ficava a vista, e o vínculo virava "menciona", sem a homologação. A ligação
   (`vinculos._extracao`) também ficava com a primeira referência ao mesmo destino, de qualquer relação.
2. **`indeterminado`.** `Pecas.resultado_do_vinculo` só recorria ao resultado da peça inteira quando a referência não
   trazia resultado. Com `indeterminado` (a leitura não soube dizer), devolvia "não decidiu", e a vigência e a
   verificação ignoravam, por exemplo, o "NEGO PROVIMENTO" de um acórdão sobre o recurso.

## Decisão
1. Na junção e na ligação, entre as referências da mesma peça ao mesmo documento, vale a primeira, a não ser que uma
   seguinte decida (resultado fora de `nao_se_aplica` e `indeterminado`) e a primeira não. Aí vale a que decide, com
   a relação e o trecho dela.
2. O resultado `indeterminado` na referência recorre ao resultado da peça inteira, como a referência sem resultado.
   `nao_se_aplica` continua sendo "não decidiu sobre este documento".

## Motivo
`nao_se_aplica` e `indeterminado` dizem coisas diferentes. O primeiro é uma leitura: a peça não decidiu sobre o
documento. O segundo é a falta dela, e a falta não deve apagar o que a peça inteira decidiu. Da mesma forma, um
comando de andamento numa parte da peça não deve esconder a decisão sobre o mesmo documento em outra.

## Alternativas consideradas
- **Guardar todas as referências repetidas, com o resultado na chave:** o vínculo é um por par origem e destino; seria
  preciso escolher uma delas de qualquer forma.
- **Ficar com a última referência:** o dispositivo costuma vir no fim, mas a última pode ser só uma intimação final
  ("intimem-se as partes sobre o cálculo").

## Consequências
- Sem mudança no esquema nem no cache: vale para as leituras já gravadas, na próxima ligação.
- Se duas referências ao mesmo documento decidirem coisas diferentes, continua valendo a primeira.
