# 0040. Documentos citados por peças lidas e não ingeridos: aviso preciso e ingestão sugerida

- **Status:** Aceita
- **Data:** 2026-12-11
- **Origem:** proposta do responsável pelo projeto, depois de analisar a 111.1 do 5000976-87.2013.8.27.2733: "quando
  a IA perceber que um evento foi mencionado […], ingerir os documentos daquele evento". O momento (antes de gastar)
  e a forma (sugestão para o usuário conferir) são uma proposta técnica aceita por ele.
- **Complementa:** [0033](0033-atualizacao-recompondo-da-fase-afetada.md), [0038](0038-peca-que-trata-do-contexto-do-processo.md)
  e `judicial/docs/0019`

## Contexto
A decisão 111.1 (regressão de regime) diz: "Conforme noticiado pelo Chefe da Cadeia Pública (evento 109) o
Reeducando […] deixou de se apresentar". A certidão 109.1, que prova o fato, não foi ingerida, porque o tipo
CERTIDÃO não vem marcado. A síntese não tinha o fato, e a ligação da decisão ficou "indeterminada", com o aviso
vago "o modelo de IA não conseguiu dizer qual". Marcar mais tipos para todos os processos traria centenas de
documentos rotineiros. O responsável propôs buscar só o que as peças citam.

## Decisão
1. **Na preparação, sem IA:** o texto das peças lidas é varrido em busca de "evento N". Quando N é anterior e tem
   documentos não ingeridos, a execução ganha o aviso `citacao_nao_ingerida`. O aviso diz qual peça cita qual
   evento e lista os documentos faltantes. Ficam de fora os documentos formais (ciência, intimação, mandado) e os
   de áudio, vídeo e imagem, que não dão texto. O módulo é `sintese/citados.py`.
2. **Antes de gastar:** a tela da estimativa mostra esses avisos com o botão "Ingerir os documentos citados". Ele
   abre a tela do processo com os citados marcados, junto com os que a síntese já considera. É a seleção sugerida
   da atualização, agora com os citados contados à parte (`judicial/docs/0022`). Depois da ingestão, basta preparar
   de novo.
3. **Na síntese pronta:** os mesmos avisos aparecem com o botão "Ingerir os documentos citados e atualizar". A
   atualização (0033) refaz só as fases afetadas.
4. **O aviso vago sai:** a peça que tem o aviso preciso não recebe também o "não conseguiu dizer qual"
   (`vinculo_indeterminado`).
5. **Sem peso no escore:** como `decisao_nao_ingerida`, o aviso trata da entrada, não de um erro da síntese.

## Motivo
É o caminho mais barato: só os documentos que uma peça lida aponta, e antes de pagar a geração. A síntese não
ingere sozinha no meio do caminho, por três razões:
- ela roda em segundo plano, sem a senha do tribunal, que vale só na sessão;
- baixar e extrair texto leva minutos, e o conjunto de documentos da execução é fixo (0018);
- o responsável quer conferir a seleção antes de ingerir (`judicial/0019`).

## Alternativas consideradas
- **Marcar para a ingestão os documentos do evento anterior a cada decisão:** proposta antes e trocada por esta.
  Traria 195 documentos a mais em 58 processos deste banco, contra uns poucos citados por processo.
- **Ingerir automaticamente durante a síntese:** descartada pelos motivos acima.
- **Pedir à IA que aponte o evento:** desnecessário. A citação "evento N" é achada pelo texto, sem custo.

## Consequências
- No 5000976 (execução 38), a preparação teria dado 6 avisos e sugerido 6 documentos: 1.9, 1.10, 1.11, 44.1,
  109.1 e 109.3.
- Citações ao evento 1, a peça inicial com seus anexos, são frequentes. Os anexos dele não ingeridos aparecem como
  sugestão, e o usuário desmarca o que não quiser.
- Citação sem a palavra "evento" (por exemplo, "fls. 32" ou "a certidão retro") não é achada.
