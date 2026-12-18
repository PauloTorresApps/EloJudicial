# 0001. O SGT do CNJ é o repositório da TPU: tabelas no banco, atualizadas pelo admin

- **Status:** Aceita
- **Data:** 2026-12-18
- **Origem:** escolha do responsável pelo projeto ("use esse serviço como repositório da TPU […] com a
  funcionalidade de atualizar as informações sempre que necessário"; ficha sob demanda, "se precisar, consulta").
  O desenho técnico é proposta aceita.
- **Substitui em parte:** a árvore da TPU em arquivos da síntese (S6, `sintese/docs/README.md`), ver
  [sintese/docs/0055](../../sintese/docs/0055-arvore-da-tpu-pelo-modulo-tpu.md).

## Contexto
As Tabelas Processuais Unificadas (TPU) do CNJ dizem o que é cada assunto, classe e movimento. A síntese usava a
árvore de movimentos e de classes em arquivos TSV no repositório, gerados à mão pelo `manage.py gerar_tpu` a partir
do download público do PDPJ. Atualizar exigia baixar os arquivos, rodar o comando e fazer commit.

O CNJ oferece o SGT (Sistema de Gestão de Tabelas) como webservice SOAP público, sem login, em
`https://sgt.cloud.cnj.jus.br/api/v1/soap`. A documentação oficial ainda cita `www.cnj.jus.br/sgt/sgt_ws.php`,
que está depreciado. Testado em 2026-12-18:
- `pesquisarItemPublicoWS` com busca pelo nome `%` devolve uma tabela inteira numa requisição: 976 movimentos,
  849 classes e 5 650 assuntos, com código, pai, nome e glossário. São os mesmos códigos dos arquivos, com a
  mesma árvore; só 4 nomes de movimentos tinham redação mais nova no SGT.
- `getComplementoMovimentoWS` sem código devolve todos os 62 complementos de uma vez, com os movimentos que os
  usam, e cada movimento vem com a ficha completa.
- A situação (ativo ou inativo), a base legal, o texto do movimento e as competências só vêm na ficha de cada
  item (`getArrayDetalhesItemPublicoWS`), uma requisição por item.
- `getDataUltimaVersao` diz a data da última versão publicada.

## Decisão
- **Módulo próprio, `tpu`**, com `Item` (tabela, código, pai, nome, glossário e a ficha), `Complemento` e
  `Sincronizacao`. Fica fora da síntese para o `judicial` e os demais módulos usarem a TPU sem depender dela.
- **Sincronização pelo admin** ("Atualizar TPU"), em segundo plano (tarefa `tpu.sincronizar`, fila `ingestao`):
  consulta a versão publicada e, só se mudou, baixa as três tabelas e os complementos, cinco requisições ao todo.
  "Forçar atualização" baixa mesmo com a versão igual. Também por `manage.py sincronizar_tpu [--forcar]`.
- **Ficha sob demanda:** o botão "Consultar ficha no CNJ" na página do item, ou `sincronizacao.consultar_ficha`
  no código, pede a ficha só quando alguém precisa dela e a guarda. Ela só é pedida de novo depois que a TPU
  muda de versão. Os movimentos ligados a complementos já recebem a ficha na sincronização, sem custo.
- **Nada é apagado:** um item que deixa de vir fica marcado como fora da TPU (`removido_em`) e continua na
  árvore, porque processos antigos ainda usam o código.
- **Proteção contra resposta quebrada:** uma tabela vazia, ou com menos da metade dos itens guardados, faz a
  sincronização falhar sem alterar nada.
- **Saída pelo limitador dos tribunais:** as requisições usam `judicial.http.requisitar`, uma por vez e espaçadas.
- **Carga inicial:** a migração `0002_carga_inicial` carrega os arquivos de antes (`tpu/dados/semente/`, versão
  de 2026-11-05), para o sistema funcionar logo depois do `migrate`, sem rede, inclusive nos testes.
- **Só administradores** (superusuários) atualizam e consultam fichas, porque essas ações fazem requisições ao
  CNJ. Os cadastros são só de consulta: os dados vêm do CNJ e não são editados à mão.
- **A árvore em memória** (`tpu.arvore`) é lida do banco e conferida no máximo a cada 60 s: os workers passam a
  usar a TPU nova sem reiniciar.

## Motivo
- O SGT é a fonte oficial e já tem redação mais nova que o download usado antes.
- Cinco requisições trazem tudo o que o sistema usa hoje. Uma requisição por item para as fichas, cerca de
  7 500, seria uma rajada contra um serviço público, com risco de bloqueio do IP, para dados que quase nunca
  são usados. Por isso a ficha é consultada sob demanda, como o responsável pediu.
- No banco, a atualização deixa de exigir commit e passa a ser feita por quem administra o sistema.

## Alternativas consideradas
- **Continuar com os arquivos TSV e o `gerar_tpu`:** descartada; a atualização dependia de um desenvolvedor.
- **Baixar a ficha de todos os itens em segundo plano** (cerca de 2 horas, uma por segundo): descartada pelo
  responsável. Uma requisição para cada item é desproporcional ao uso.
- **Consultar o SGT a cada uso, sem guardar:** descartada; as fases da síntese consultam a árvore em todo
  processo, e o sistema não pode parar se o CNJ estiver fora do ar.
- **Atualizar sozinho, por agendamento:** adiada. A TPU muda poucas vezes por ano, e o botão "Versão no CNJ"
  mostra se há versão nova. O comando `sincronizar_tpu` pode ser agendado depois, se for preciso.
- **Saída HTTP própria para o CNJ:** descartada; o limitador dos tribunais já garante uma requisição por vez,
  intervalo mínimo e o ritmo adaptativo, e o teste da saída única continua valendo.

## Consequências
- `judicial/http.py` passa a ser a saída para os tribunais e para o CNJ.
- A síntese lê a árvore pelo módulo `tpu` ([sintese/docs/0055](../../sintese/docs/0055-arvore-da-tpu-pelo-modulo-tpu.md)).
  O comando `gerar_tpu` foi retirado.
- Os testes que usam a árvore precisam de banco (`TestCase`).
- Um código que mude de pai numa versão nova muda as fases dos processos sintetizados depois. A tabela de fases
  (`sintese/dados/tpu_fases.toml`) continua sendo conferida pelos testes, mas só contra a carga inicial.
- Os assuntos (5 650) passam a existir no sistema, ainda sem uso.
