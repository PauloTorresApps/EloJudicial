# 0048. O modelo de IA ordena os documentos de cada evento antes da indexação

- **Status:** Aceita
- **Data:** 2026-12-14
- **Origem:** escolha do responsável pelo projeto: "para documentos do mesmo evento, o modelo deve avaliar a ordem,
  seja por data ou semântica, antes de indexar os documentos. Assim a indexação fica na ordem cronológica/semântica
  dos fatos". A forma (etapa depois da aprovação do custo, cache e reindexação única) é proposta técnica aceita.
- **Abre exceção à:** regra R2 de [planos/sintese.md](../../planos/sintese.md) ("ordem pelos metadados do tribunal,
  nunca por datas extraídas pela LLM"), só dentro de um evento. A ordem dos eventos continua sendo a do tribunal.
- **Complementa:** [0005](0005-identidade-e-numero-do-evento.md) e [judicial/0007](../../judicial/docs/0007-numero-oficial-do-evento-e-ordem-no-evento.md)

## Contexto
O eproc numera os documentos de um evento na ordem em que os arquivos foram enviados. No 5000976-87.2013.8.27.2733,
o evento 1 traz os autos físicos digitalizados na migração, 11 arquivos enviados em dois minutos. A ordem do envio
não é a dos atos:

| Ordem dos atos | Documento | Data no texto |
|---|---|---|
| 1 | 1.8 Auto de prisão em flagrante | 18/08/2012 |
| 2 | 1.7 Decisão que homologa o flagrante e concede liberdade provisória | página 1, sem data |
| 3 | 1.5 "Despacho": é a página 2/2 da decisão 1.7 e o "cumpra-se" manuscrito | 21/08/2012 |
| 4 | 1.2 Denúncia | 18/10/2012 |
| 5 | 1.3 Recebimento da denúncia | 12/11/2012 |
| 6 | 1.4 Termo de audiência | 20/02/2013 |
| 7 | 1.10 Carta precatória de intimação | 07/03/2013 |
| 8 | 1.6 Sentença | 24/04/2013 |
| 9 | 1.11 Ofício à Justiça Eleitoral | 17/05/2013 |
| 10 | 1.1 Guia de recolhimento | 24/05/2013 |
| 11 | 1.9 Certidão de trânsito em julgado | 07/06/2013 |

Toda a síntese usa a posição no processo (`DocumentoAnalisado.chave_ordem`): a ligação só aceita destino anterior à
origem, as fases e a vigência contam "até" uma posição, e a narrativa segue essa ordem. Por isso a decisão 1.7 nunca
se ligou ao flagrante 1.8 que ela homologa: o 1.8 não estava entre os candidatos. Saiu "indeterminada" nas execuções
3, 14, 16, 37 e 52, e "contexto" na 38. O 1.8 saiu "sem vínculo".

Reordenar por uma expressão regular sobre as datas do texto não serve. No 1.7, a primeira data é "04 de maio de 2011",
a da lei citada, e a da decisão está na página que virou o 1.5. Na precatória aparece "20 de junho de 2008", que não é
a data do ato. O OCR troca letras ("ESTADO DO TOBIAS"). Esses casos pedem leitura, e é isso que o modelo faz.

## Decisão
1. **Etapa nova, ORDENANDO**, depois que o dono aprova a estimativa e antes da análise das peças. Nenhuma chamada ao
   modelo acontece antes da aprovação.
2. **Que eventos:** os que têm dois ou mais documentos com texto e dentro do teto de sigilo. O documento sem texto,
   não ingerido ou bloqueado não vai ao modelo e fica no lugar em que estava.
3. **O que vai ao modelo** (perfil novo `sintese-ordenar`, prompt em `sintese/prompts_padrao/sintese-ordenar.md`):
   o índice do processo e, de cada documento do evento, o cabeçalho e o texto. O documento de até 6 000 caracteres
   vai inteiro; o maior vai com os 3 000 primeiros e os 2 000 últimos, onde costumam estar a identificação do ato, a
   data e a assinatura (limites provisórios, em `sintese/ordem.py`). O modelo ordena pela data do ato e, sem data ou
   no empate, pela ordem lógica: o fato antes do ato que o aprecia, o ato antes do cumprimento, a página seguinte
   logo depois da anterior. Na dúvida, fica a ordem do tribunal.
4. **Conferência:** cada documento enviado aparece uma vez na resposta, nem mais nem menos. Com as novas tentativas
   esgotadas, o evento fica na ordem do tribunal, com o aviso `ordem_do_evento_nao_avaliada`, e a execução segue.
5. **Reindexação única:** com todos os eventos avaliados, `ordem.aplicar_ordens` troca a posição (`chave_ordem`) dos
   documentos ordenados entre si e reordena as linhas deles no índice. Os documentos que não foram ao modelo não se
   mexem. O retrato é imutável; esta troca é a única exceção, feita uma vez, antes do MAP, quando nenhuma etapa usou
   a posição. Cada evento reordenado ganha o alerta informativo `ordem_do_evento`, com a ordem nova.
6. **A numeração do tribunal não muda:** o documento continua sendo citado como 1.8, agora antes do 1.7.
7. **Cache:** a ordem é reaproveitada, sem nova chamada, para o mesmo dono, o mesmo conteúdo enviado (SHA-256 do
   bloco do evento, com a versão do esquema) e o mesmo retrato do perfil, como as análises (0006 e 0047). A
   estimativa de custo mostra a etapa e os eventos que já estão no cache.
8. **Execução sem o perfil** (replay de uma anterior a esta decisão) não ordena e vai direto à análise das peças,
   como antes.
9. **Hash do índice:** `Execucao.indice_sha256` continua sendo o do índice da preparação, que o replay compara antes
   de qualquer ordenação. O índice gravado (`Execucao.indice`) é o reordenado.

## Motivo
A posição errada dentro do evento contamina tudo o que vem depois: a ligação perde o vínculo certo, a vigência conta
"até" o ponto errado e a narrativa conta os atos fora de ordem. O índice que todas as chamadas recebem também passa a
mostrar a ordem dos atos. A etapa custa pouco: no 5000976-87.2013.8.27.2733 são 7 eventos, estimados em até
US$ 0,023 com o Haiku 5.5, e uma síntese nova do mesmo processo não paga de novo.

## Alternativas consideradas
- **Só ampliar os candidatos da ligação às peças posteriores do mesmo evento** (proposta anterior): resolvia o
  1.7 → 1.8, mas a narrativa, as fases e a vigência continuariam na ordem do envio.
- **Ordenar pelas datas do texto com regras:** erra nas datas citadas, nas peças sem data e no OCR ruim (ver
  Contexto).
- **Ordenar na preparação, antes da estimativa:** chamaria o modelo antes da aprovação do custo, contra a parada
  obrigatória do fluxo.
- **Ordenar só eventos "suspeitos"** (migração, muitos documentos no mesmo minuto): exigiria uma regra para
  reconhecê-los. O responsável pediu a avaliação de todo evento com vários documentos, e o custo é baixo.
- **Guardar a ordem à parte e manter a `chave_ordem` do tribunal:** obrigaria a trocar a ordenação em dezenas de
  pontos da síntese. A reindexação única dá o mesmo resultado com uma troca só.
- **Ordem reconstituída só para exibição** (proposta anterior): mostrava a sequência certa, mas a análise continuava
  na errada.

## Consequências
- Perfil novo obrigatório, `sintese-ordenar`. Em outra instalação: `manage.py criar_perfis_sintese --ordenar <modelo>`
  (com ZDR e sem coleta de dados, como os outros, senão o teto de sigilo cai para 0).
- Estado novo `ordenando` e modelo `OrdemDoEvento` (migração 0020). A tela de andamento mostra a etapa como parte da
  análise das peças.
- A 1.5, que é a página 2 da decisão 1.7, passa a vir logo depois dela, mas continua sendo um documento à parte.
  Juntar os dois é outra decisão, ainda não tomada.
- A conferência não exige trecho literal da data do ato: a data volta só como informação no registro da ordem.
- Os limites do trecho enviado são provisórios: calibrar com os processos reais (C4).
