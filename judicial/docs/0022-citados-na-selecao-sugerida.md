# 0022. Seleção sugerida com os documentos citados por peças lidas

- **Status:** Aceita
- **Data:** 2026-12-11
- **Origem:** proposta técnica aceita pelo responsável pelo projeto, parte de `sintese/docs/0040`.
- **Complementa:** [0019](0019-selecao-sugerida-para-atualizar-a-sintese.md)

## Contexto
A síntese passou a apontar documentos não ingeridos que as peças lidas citam ("evento 109") e a oferecer
ingeri-los. A seleção sugerida (0019) só conhecia os documentos que continuam e os dos eventos novos. Os citados
seriam contados como "que ela já considera", o que não é verdade.

## Decisão
`sugerir_selecao` aceita `citados`: os ids que vêm marcados e são contados à parte. A linha da tela diz "Para a
síntese ter o que as peças citam: N documentos citados e ainda não ingeridos […] e os M que ela já considera". Sem
citados, a sugestão fica como antes.

## Motivo
O usuário confere a seleção antes de ingerir, e a contagem precisa dizer o que é cada grupo.

## Alternativas consideradas
- **Pôr os citados junto com os `ids`:** descartada; a linha da tela contaria errado.

## Consequências
- Nenhuma mudança na ingestão nem na seleção pelo tipo.
