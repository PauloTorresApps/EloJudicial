# 0018. Mensagens de erro ao abrir documento dizem qual documento e de qual evento

- **Status:** Aceita (implementada em 2026-12-09: `judicial/views_processos.py`, view `documento`;
  `templates/judicial/processos/_processo.html`)
- **Data:** 2026-12-09
- **Origem:** o responsável pelo projeto viu a mensagem da ADR 0016 ("Não foi possível abrir o documento: …")
  e pediu que ela trouxesse o nome do documento, para o usuário saber a qual se refere.

## Contexto

O documento abre numa nova aba; quando o tribunal recusa, a aba volta para a tela do processo com uma
mensagem que não dizia qual documento falhou. Num processo com muitos eventos, o usuário não sabia qual
documento tinha clicado.

## Decisão

O link de cada documento na lista de eventos já levava `?nome=` (o nome do arquivo baixado, ex.:
CERTANTCRIM1); passa a levar também `&evento=` com o número do evento (os anexos levam o evento do documento
principal). As mensagens de erro da view usam os dois: "Não foi possível abrir o documento CERTANTCRIM1 do
evento 7: …". Isso vale para falhas de conexão, recusas do tribunal e senha recusada.

Sem `nome`, a mensagem usa o identificador do documento no tribunal; sem `evento` (ou se ele não for um
número), a parte "do evento N" sai.

## Alternativas consideradas

- **Buscar o nome e o evento no processo guardado:** daria o dado certo mesmo para quem altera o endereço, mas
  custa uma consulta a mais só para a mensagem; o nome vindo do link basta, e a mensagem é só texto escapado.
- **Descrição do documento (ex.: "CERTIDÃO") no lugar do nome:** o nome (CERTANTCRIM1) é o que aparece no
  link clicado e no eproc.

## Consequências

- O nome vem do endereço e é limitado a 120 caracteres; a mensagem é escapada na exibição.
