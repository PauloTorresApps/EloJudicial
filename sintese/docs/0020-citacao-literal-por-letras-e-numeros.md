# 0020. A citação literal é conferida pelas letras e números

- **Status:** Aceita (implementada em 2026-12-10: `sintese/mapeamento.py`, `Paginas` e `_letras_e_numeros`)
- **Data:** 2026-12-10
- **Origem:** execução 13, processo 5000976-87.2013.8.27.2733. Seis peças ficaram sem análise, cinco delas
  por "trecho que não é cópia literal" (79 recusas somando as tentativas), entre elas a sentença do evento
  56.4. A execução falhou por decisão essencial sem análise. O responsável aprovou a mudança.

## Contexto
A conferência do trecho citado (análise das peças e resíduo da vinculação) ignorava só diferenças de espaço e
de maiúsculas. O texto extraído de PDF traz palavras partidas por hífen na quebra de linha
("processu-\nais"), palavras quebradas por espaço ("C hefia", "Colme ia") e pontuação trocada pelo OCR
("Art, 41, inc,"). O modelo corrige isso ao citar, e a citação era recusada, mesmo com as palavras certas.
As respostas do modelo não são guardadas, então o trecho exato de cada recusa não pôde ser visto; as
páginas recusadas tinham essas marcas.

## Decisão
- O trecho e as páginas são comparados só pelas **letras e números**, em minúsculas: espaços, pontuação,
  aspas e hífens não contam. A numeração impressa ("Página 3 de 16") continua fora.
- O resto não muda: o trecho tem de tocar a página indicada (ou atravessar a virada dela) e as palavras têm de
  ser as mesmas, na mesma ordem. Acento conta: "Estao" não confere com "Estão".
- O trecho gravado é o que o modelo escreveu; só a comparação mudou.

## Motivo
- A citação existe para ancorar o que o modelo afirma no texto. Pontuação e espaços de um PDF não mudam o
  que foi dito; palavras trocadas, omitidas ou fora de ordem mudam, e continuam recusadas.
- Cada recusa custa uma nova chamada, e três recusas deixam a peça sem análise. Numa sentença, isso derruba a
  síntese.

## Alternativas consideradas
- **Similaridade aproximada (distância de edição):** aceitaria palavras corrigidas pelo modelo ("Afondo" por
  "Afonso"), mas também paráfrases curtas. Mais tolerante do que a âncora permite.
- **Pedir no prompt para copiar com os defeitos:** o modelo continua corrigindo, e o prompt fica maior.

## Consequências
- Aceita-se citação que difere do original só na pontuação (uma vírgula que vira ponto).
- Vale também para o trecho do resíduo da vinculação, que usa a mesma conferência.
- O esquema não muda: as extrações em cache continuam valendo.
