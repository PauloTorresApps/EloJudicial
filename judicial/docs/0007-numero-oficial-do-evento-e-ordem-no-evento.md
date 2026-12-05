# 0007. Número oficial do evento e ordem dos documentos pelo ordinal do rótulo

- **Status:** Aceita
- **Data:** 2026-12-05
- **Origem:** plano da síntese ([planos/sintese.md](../../planos/sintese.md), tarefa S1.2), com as
  decisões do responsável pelo projeto (D7, D10 e a ordem no evento)
- **Substitui em parte:** [ingestao/0023](../../ingestao/docs/0023-sequencia-dos-arquivos-no-processo.md)
  (a numeração; o formato dos nomes dos arquivos continua)

## Contexto
`organizar_processo` (`judicial/mni/comum.py`) numerava os eventos pela posição do movimento
ordenado por data e os documentos de cada evento pela data e hora em que foram anexados, com a
ordem da resposta do tribunal no empate.

No código do eproc (`MniTiposRN.php`), o `idMovimento` é o `SeqEvento`, o número oficial do evento,
e o rótulo do documento é a sigla do tipo seguida do `SeqDocumento`, o ordinal do documento no
evento (`ANEXO2`). A sigla pode terminar em dígito: `AUDIO_MP3` + `2` = `AUDIO_MP32`.

Medido nos 39 processos do eproc do TJTO sincronizados no desenvolvimento (2026-12-05):
- **26 processos (252 eventos) eram exibidos com número diferente do oficial.** Não havia evento
  fora da ordem das datas: a diferença vinha só de eventos com o mesmo horário, ordenados pela
  ordem da resposta.
- Em todos os 1017 eventos com documentos e rótulo, os rótulos davam os ordinais 1..N de um único
  jeito; em 107 deles havia documentos com o mesmo horário, e em 9 o ordinal contradizia o
  `dataHora`, que é o horário do upload de cada arquivo (a petição vem antes dos anexos, mesmo
  enviada depois deles).
- 8 documentos eram citados também por eventos anteriores ao da juntada (três "Expedida/certificada
  a intimação" no mesmo segundo citando a mesma intimação) e caíam no primeiro deles.

## Decisão
1. **Número do evento = `idMovimento`** quando ele numera os eventos: inteiros distintos a partir de
   1, sem zero à esquerda, sem contradizer a ordem das datas e com no máximo tantas lacunas quanto
   eventos. Senão, como antes, a posição por data. Os eventos são exibidos pelo número.
2. **Com a numeração oficial, o evento de um documento é o do seu `idMovimento`**, mesmo que outros
   eventos o citem; os vinculados herdam o do principal. Sem ela, o primeiro evento que o cita.
3. **Sequência no evento = ordinal do rótulo** quando os rótulos dos documentos do evento dão os
   números 1..N por um único corte entre sigla e ordinal (decisão do responsável: é a numeração que
   o eproc exibe e que as peças citam). Senão, a data e hora, como antes.
4. **Alertas de conferência** (`conferir_numeracao`): lacuna na numeração oficial (evento excluído
   ou sigiloso para a credencial), identificadores inteiros que não servem de numeração, e evento com
   rótulos cuja ordem não pôde ser lida.
5. **Só para os lotes novos** (decisão do responsável): os arquivos já ingeridos guardam o evento e
   a sequência da época no nome e no banco, e não são renomeados.

## Alternativas consideradas
- **Manter a posição por data:** diverge do número oficial em empates de horário e quando o tribunal
  exclui um evento, e as peças citam o número oficial.
- **Ordinal = dígitos do fim do rótulo:** `AUDIO_MP32` daria 32.
- **dataHora primeiro, ordinal só no empate** (como a ingestao/0023): mantém "o anexado primeiro vem
  antes", mas a ordem fica diferente da do eproc.
- **Renomear os arquivos dos lotes antigos:** recusado pelo responsável.

## Consequências
- Telas, nomes dos arquivos novos (`0094_001_INT1.pdf`) e a síntese usam a mesma numeração.
- Nos lotes antigos, o número no nome do arquivo pode diferir do exibido; a síntese avisa
  (`numeracao_mudou`).
- A confirmar nos outros sistemas (PJe, e-SAJ, Projudi): pelo critério do item 1, identificadores
  internos ficam com a posição por data; sem rótulo no formato do eproc, a sequência fica pela data.
- Os vinculados (anexos de um documento) não apareceram nos processos medidos: se forem numerados à
  parte, o evento cai na ordem por data e o alerta aponta.
