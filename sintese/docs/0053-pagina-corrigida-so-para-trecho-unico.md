# 0053. A página do trecho só é corrigida quando o trecho aparece uma vez no texto enviado

- **Status:** Aceita
- **Data:** 2026-12-15
- **Origem:** proposta técnica aceita pelo responsável pelo projeto, a partir da revisão de código da
  [0050](0050-pagina-do-trecho-corrigida.md).
- **Substitui em parte:** [0050](0050-pagina-do-trecho-corrigida.md) (item 1, "fica a mais próxima da indicada")

## Contexto
A 0050 passou a corrigir o número da página do trecho que não está na página indicada, mas é literal em outra das
enviadas. Havendo mais de uma, ficava a mais próxima da indicada. Trechos curtos e genéricos ("Intime-se.",
"Cumpra-se.", "evento 129") aparecem em várias páginas: a evidência de uma referência podia ir parar no comando de
outra página, sem que nada avisasse. A 0050 registrava isso como consequência aceita, mas a evidência errada leva o
leitor ao lugar errado e pode sustentar um vínculo que o texto não sustenta.

## Decisão
1. O trecho na página indicada (ou na virada dela) continua valendo, como antes.
2. Fora dela, a página só é corrigida se o trecho aparece **uma vez** em todo o texto enviado. Se atravessa uma
   virada, fica a página mais próxima da indicada entre as duas que ele toca.
3. Se aparece mais de uma vez fora da página indicada, a resposta é recusada com o erro de antes (trecho não literal
   na página indicada), e o modelo tem a nova tentativa.
4. Vale para a leitura das peças e para a ligação pela IA, pela mesma função (`mapeamento.Paginas.pagina_do_trecho`).

## Motivo
Com uma ocorrência só, a página é apurada sem dúvida: é o caso da 0050 (a sentença 1.6 da execução 54, com trechos
longos e únicos). Com várias, não há como saber de qual delas o modelo tirou o trecho, e pedir de novo é mais seguro
que adivinhar.

## Alternativas consideradas
- **Exigir um tamanho mínimo do trecho para corrigir:** um trecho longo também pode se repetir (o cabeçalho de cada
  página, a mesma frase citada duas vezes), e um curto pode ser único. A contagem responde à pergunta certa.
- **Manter a mais próxima (0050):** grava evidência possivelmente errada, sem aviso.

## Consequências
- Algumas respostas que a 0050 aceitava voltam a ser recusadas, com o custo de uma nova tentativa. É o comportamento
  de antes da 0050 só para os trechos repetidos.
