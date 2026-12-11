# 0019. Seleção de documentos sugerida para atualizar a síntese

- **Status:** Aceita (implementada em 2026-12-11: `judicial/selecao_documentos.py`, `sugerir_selecao`,
  `sugestao` e `selecao_sugerida`; `judicial/views_processos.py`; `templates/judicial/processos/_processo.html`)
- **Data:** 2026-12-11
- **Origem:** escolha do responsável pelo projeto na atualização da síntese (S10.1, `sintese/docs/0033`): "Atualizar"
  abre a tela de novo lote já com os documentos novos marcados, e o usuário confere e ingere.

## Contexto
Na tabela de eventos, os toggles vêm marcados pelo tipo do documento (lista do sistema judicial). Para atualizar a
síntese, a seleção certa é outra: os documentos que a síntese já considera (a síntese usa só os da última
ingestão, `sintese/docs/0018`) e os dos eventos que chegaram depois dela, qualquer que seja o tipo. O `judicial` não
conhece a síntese (é ela que lê o `judicial`, por `sintese/fonte.py`), e a lista de ids não cabe no endereço.

## Decisão
- Quem sugere grava no cache, por usuário, ambiente e processo, os ids que continuam e o último evento já
  considerado (`selecao_documentos.sugerir_selecao`), com o prazo da senha, como os documentos exibidos.
- A tela do processo aberta com `?marcar=sugestao` (parâmetro mantido no carregamento do fragmento, na recarga
  durante a sincronização e no "Atualizar") marca esses ids e os documentos dos eventos posteriores, em vez dos
  tipos da lista. Uma linha na seleção diz quantos são novos e quantos continuam, ou que não há nada depois do
  último evento (e sugere o "Atualizar", se o processo mudou há pouco).
- Sem a sugestão no cache (expirou) ou sem o parâmetro, vale a seleção pelo tipo, como antes.
- A ingestão continua a mesma: o usuário pode mudar os toggles; os documentos já baixados com o mesmo conteúdo não
  vão de novo ao tribunal (`ingestao/docs/0025`).

## Motivo
O `judicial` oferece um mecanismo genérico (uma seleção sugerida) sem depender da síntese; os ids ficam fora do
endereço e dos registros de acesso; e o usuário vê e confere a seleção antes de ingerir.

## Alternativas consideradas
- **`?marcar_desde=N` no endereço, só com os eventos novos:** descartada na implementação; a nova ingestão teria só
  os novos e a síntese perderia os antigos (`sintese/docs/0018`).
- **O `judicial` ler a última ingestão:** descartada; inverteria a dependência (`ingestao` depende de `judicial`).
- **Criar o lote sem passar pela tela:** descartada pelo responsável; o usuário quer conferir a seleção.

## Consequências
- A sugestão vale por uma sessão de senha; depois disso, a tela volta à seleção pelo tipo.
- Documentos novos que chegaram depois da última sincronização só aparecem com o "Atualizar" (que mantém a
  sugestão).
