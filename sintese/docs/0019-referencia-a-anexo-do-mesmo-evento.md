# 0019. A análise aceita referência a anexo do mesmo evento

- **Status:** Aceita (implementada em 2026-12-10: `sintese/mapeamento.py`, `problemas`)
- **Data:** 2026-12-10
- **Origem:** execução 13, processo 5000976-87.2013.8.27.2733 (ponto de vista do autor). A petição do evento
  55.1 junta como anexos, no mesmo evento, um cálculo, uma certidão carcerária e três sentenças (55.2 a 55.6),
  e se refere a eles. As três tentativas da análise foram recusadas com "não é anterior à peça em análise", e
  a petição ficou sem análise. O responsável pediu para acompanhar a execução até o fim.

## Contexto
A conferência da análise (`mapeamento.problemas`) exigia que todo documento citado em `referencias` fosse
anterior à peça pela ordem do processo (`chave_ordem`). Os anexos vêm depois da peça principal no mesmo
evento, então uma petição que cita o que ela mesma junta era recusada inteira.

## Decisão
- Uma referência vale se o documento existe no índice e é anterior à peça **ou é do mesmo evento**, depois
  dela (os anexos). A própria peça continua recusada, e um documento posterior de outro evento também.
- A mensagem de recusa passa a ser "não é anterior à peça em análise nem anexo dela (mesmo evento)".
- A vinculação não muda: ela já ignora os destinos posteriores à peça (`vinculos._extracao`), então os vínculos
  continuam apontando só para trás. A referência ao anexo fica registrada na extração, que é o que a peça diz.

## Motivo
- Juntar documentos é o que petições fazem, e citar o que se junta é correto. Recusar a análise inteira por
  isso perde a peça; a regra existia para pegar documentos inventados ou de depois, não anexos.
- Mudar a conferência não muda o esquema: as extrações em cache continuam valendo (`VERSAO_EXTRACAO_PECA`
  igual).

## Alternativas consideradas
- **Descartar em silêncio as referências inválidas:** salvaria a peça, mas deixaria de corrigir o modelo quando
  ele inventa ou confunde documentos.
- **Pedir no prompt que não cite anexos:** perderia uma informação verdadeira da peça.

## Consequências
- Vale para as próximas análises, depois de reiniciar o `worker-ia`. A petição 55.1 da execução 13 ficou sem
  análise (não é peça essencial; a execução segue).
