# 0010. Chave do processo também no download dos documentos

- **Status:** Aceita
- **Data:** 2026-12-08
- **Origem:** erro ao ingerir o processo 0003627-38.2026.8.27.2729 (EPROC TJTO, 1º grau)
- **Altera:** a decisão 2 e a última consequência da [0008](0008-chave-do-processo-na-consulta.md)

## Contexto
Com a chave informada no "Atualizar", a tabela de eventos passou a listar os documentos que só ela
libera. Ao ingerir 7 desses documentos, o `consultarDocumentosProcesso` respondeu com sucesso
("Documentos consultados com sucesso!"), mas trouxe só 2 (o voto e o acórdão): os outros 5, todos de
sigilo 0, vieram omitidos. O download não levava a chave, que a [0008](0008-chave-do-processo-na-consulta.md)
não guardava em lugar nenhum. A mensagem de sucesso do tribunal ainda ia como motivo do erro de
cada arquivo, o que não explicava nada.

No WSDL do MNI 3.0, o `requisicaoConsultarDocumentosProcesso` tem o mesmo `parametros`
(`tipoParametro`, `minOccurs="0"`, depois dos `idDocumento`) do `requisicaoConsultarProcesso`.

## Decisão
1. **O download leva a chave**: `consultar_documentos(..., chave=)` põe
   `<parametros nome="chave" valor="..."/>` depois dos `idDocumento` (MNI 3.0). No 2.2.2, que baixa
   pelo `consultarProcesso` sem parâmetros, a chave é recusada, como na [0008](0008-chave-do-processo-na-consulta.md).
2. **A chave fica lembrada na sessão** (`judicial/chaves_processo.py`): no cache (Redis sem
   persistência), presa ao usuário, à sessão de login, ao ambiente e ao processo, com o prazo da
   senha (`MNI_SENHA_TTL`). Nunca no banco. É lembrada a cada "Atualizar" com ela, e esquecida
   quando o usuário atualiza com o campo vazio. Ao sair do EloJudicial a sessão muda e ela não é
   mais achada. Só é lembrada onde o MNI aceita a chave.
3. **O campo mostra a chave lembrada** nas recargas da tela; ela continua indo ao `consultarProcesso`
   só com o "Atualizar" (a decisão 3 da 0008 não muda).
4. **Abrir um documento e ingerir um lote usam a chave lembrada.** O lote a copia, junto com o
   hash da senha, para a chave do lote no cache (`ingestao/acesso.py`): o worker não tem a sessão.
   Ela nunca vai para a fila do Celery, é apagada com o acesso do lote (senha recusada, saída do
   EloJudicial) e é renovada ao retomar o lote.
5. **Documento omitido numa resposta de sucesso** tem mensagem própria: o tribunal não o enviou e,
   se o processo tiver chave, basta informá-la, clicar em "Atualizar" e retomar o lote (ou abrir o
   documento de novo). Quando a resposta é de falha, continua valendo a mensagem do tribunal.

## Consequências
- Lotes já com erro por falta da chave se resolvem sem novo lote: informar a chave, "Atualizar" e
  "Retomar".
- Quem atualizar com outra chave substitui a lembrada; lotes já na fila mantêm a que copiaram.
- A fila dos avisos e a verificação em segundo plano continuam sem a chave (só o "Atualizar" a envia).
