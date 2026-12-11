# 0025. Documento já baixado com o mesmo conteúdo não vai de novo ao tribunal

- **Status:** Aceita (implementada em 2026-12-11: `ingestao/tasks.py`, `_copiar_ja_baixados`)
- **Data:** 2026-12-11
- **Origem:** escolha do responsável pelo projeto na atualização da síntese (S10.1, `sintese/docs/0033`): o lote
  da atualização leva os documentos que a síntese já considera e os novos, e os já baixados não devem ser pedidos
  de novo ao tribunal.
- **Complementa:** [0016](0016-uma-requisicao-por-vez-ao-tribunal.md) e a `sintese/docs/0018`

## Contexto
A síntese usa os documentos da última ingestão do processo (`sintese/docs/0018`): para acrescentar documentos
novos, o lote precisa levar também os que devem continuar. Até aqui, cada lote baixava tudo de novo do tribunal,
mesmo o que o usuário já tinha guardado; só o texto do OCR era reaproveitado pelo SHA-256 (0018). Na atualização
de um processo grande, seriam dezenas de documentos baixados de novo para acrescentar dois ou três, com carga no
tribunal (0016) e tempo de espera.

O eproc informa o hash de cada documento nos metadados do processo (`DocumentoProcesso.hash`, algoritmo
SHA-256, em todos os 10 552 documentos do banco de desenvolvimento), e ele bate com o SHA-256 calculado do arquivo
baixado (44 de 44 conferidos).

## Decisão
Antes de pedir os documentos ao tribunal, `ingerir_lote` procura, para cada arquivo do lote, um arquivo concluído
(pronto, parcial ou sem texto) **do mesmo usuário**, do mesmo documento, cujo SHA-256 seja **igual ao que o
tribunal informa** nos metadados do processo. Achando, relê o original guardado, confere o SHA-256 de novo e o
guarda como se tivesse vindo do tribunal (cópia própria do arquivo, extração do texto e, se preciso, o OCR, que
reaproveita a leitura anterior pelo SHA-256). Só os demais vão ao tribunal; se nenhum sobrar, o tribunal não é
consultado nem a senha é exigida.

Sem hash do tribunal, com algoritmo diferente de SHA-256, com hash diferente do guardado ou com o original
ilegível, o documento é baixado como antes.

## Motivos
- O hash do tribunal diz que o conteúdo não mudou: baixar de novo não traz nada e gasta a vez do usuário no
  limitador (0016).
- A cópia própria do arquivo, em vez de apontar para o mesmo arquivo, mantém cada lote independente: apagar um
  lote não apaga o original de outro.
- Vale para qualquer reingestão, não só para a da síntese, e não muda a escolha do usuário: o lote continua tendo
  exatamente os documentos marcados.

## Alternativas consideradas
- **Marcar antigos e novos e baixar tudo de novo:** descartada pelo responsável; carga desnecessária no tribunal.
- **Lote complementar** (o lote da atualização se soma à última ingestão, sem levar os antigos): descartada pelo
  responsável; mudaria a regra da `sintese/docs/0018` e o modelo do lote.
- **Confiar só no identificador do documento**, sem o hash: descartada; o identificador não garante que o conteúdo
  é o mesmo, e o hash já está nos metadados.

## Consequências
- Reingerir o mesmo documento fica instantâneo quando o tribunal informa o SHA-256; a mensagem do arquivo e a
  situação ficam como as de um download.
- O espaço em disco cresce como antes (uma cópia por lote).
- Nos sistemas que não informam o hash ou usam outro algoritmo, nada muda.
