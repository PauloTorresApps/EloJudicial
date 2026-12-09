# 0016. Explicar, em homologação, que o arquivo do documento pode não existir

- **Status:** Aceita (implementada em 2026-12-09: `judicial/views_processos.py`, view `documento`)
- **Data:** 2026-12-09
- **Origem:** o responsável pelo projeto tentou abrir o documento CERTANTCRIM1 do processo
  0007077-10.2026.8.27.2722 no eproc de homologação do TJTO e recebeu "Não foi possível abrir o
  documento: Erro processando operação consultar."

## Contexto

O tribunal respondeu ao `consultarDocumentosProcesso` (HTTP 200) com uma recusa genérica. Na homologação, o
eproc costuma ter os dados dos processos (eventos e a lista de documentos), mas nem sempre o arquivo de
cada documento. O EloJudicial repassava a mensagem do tribunal sem contexto, e ela parecia um defeito do
EloJudicial.

## Decisão

Quando o documento não é entregue e o ambiente está marcado como homologação (`Ambiente.homologacao`), a
mensagem mantém o motivo do tribunal e acrescenta: "Este é um ambiente de homologação, onde o tribunal nem
sempre tem o arquivo dos documentos: confira se ele abre no próprio sistema de homologação." Fora da
homologação, a mensagem não muda.

## Alternativas consideradas

- **Reconhecer o texto "Erro processando operação consultar":** é uma mensagem genérica do eproc, que pode
  ter outras causas e mudar de redação. A marca do ambiente é mais estável.
- **Esconder os links dos documentos em homologação:** alguns documentos abrem, e esconder impediria testar
  o fluxo.

## Consequências

- Em homologação, a explicação aparece em qualquer falha ao obter o documento, inclusive quando a causa é
  outra (ex.: chave do processo). O motivo do tribunal continua na mensagem.
