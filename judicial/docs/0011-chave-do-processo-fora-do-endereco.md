# 0011. Chave do processo no corpo do POST, nunca no endereço

- **Status:** Aceita
- **Data:** 2026-12-08
- **Origem:** auditoria de segurança (item 10, registros com dado sensível)
- **Altera:** a decisão 2 da [0008](0008-chave-do-processo-na-consulta.md), só quanto ao modo de envio

## Contexto
O formulário da "Chave do processo" era enviado por GET (`?atualizar=1&chave=...`). O endereço completo
vai para os registros de acesso do gunicorn (`--access-logfile -`) e do nginx (`$request`), guardados pelo
Docker em disco. A chave, que pela 0008 e pela 0010 só existe no cache e na sessão, ficava assim gravada
em texto puro nos registros, ao alcance de quem lê os logs do servidor ou os backups deles.

## Decisão
1. **O formulário envia a chave por POST** (`hx-post`, com o token CSRF), no corpo da requisição, que não
   vai para os registros de acesso. O `?atualizar=1` continua no endereço: não é sensível.
2. **A view lê a chave só de `request.POST`.** Uma chave no endereço é ignorada: o "Atualizar" vai ao
   tribunal sem ela.
3. O resto da 0008 e da 0010 não muda: a chave só vai ao tribunal com o "Atualizar" e fica lembrada no
   cache da sessão para o download dos documentos.

## Consequências
- As chaves já registradas somem ao recriar os containers do web e do nginx (os registros antigos do
  Docker são descartados).
- Um link com `?chave=` (de histórico ou favorito antigo) não leva mais a chave; basta informá-la de novo.
