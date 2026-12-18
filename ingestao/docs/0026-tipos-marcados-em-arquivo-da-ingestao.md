# 0026. A regra dos tipos marcados fica num arquivo da ingestão, não em migrações

- **Status:** Aceita
- **Data:** 2026-12-18
- **Origem:** escolha do responsável pelo projeto

## Contexto

Na tabela de eventos do processo, vêm marcados para a ingestão os documentos cujo tipo local está na lista do
sistema judicial (`judicial.TipoDocumentoMarcado`, [0001](0001-o-que-e-ingerido.md)). Que tipos merecem ir para a
análise é um critério da ingestão e da síntese, que muda com a experiência. Mas o conteúdo da lista vinha de
migrações do `judicial`: a carga inicial (0012), os tipos da execução penal (0023) e o Ofício (0026, que não chegou
a ser publicada). Para saber a regra era preciso somar migrações; cada ajuste criava uma migração nova; e o critério
morava num módulo que não é o dono dele.

## Decisão

- A regra fica em `ingestao/dados/tipos_marcados.toml`: uma tabela por sistema judicial (pelo nome do cadastro),
  código local → descrição, com comentários sobre o motivo dos grupos de tipos.
- A lista de cada sistema é sincronizada com o arquivo a cada `migrate` (sinal `post_migrate` da ingestão) e por
  `manage.py aplicar_tipos_marcados`:
  - tipo que o arquivo ainda não tinha oferecido ao sistema entra na lista (se já estava, fica como está);
  - tipo que o arquivo ofereceu e não tem mais sai da lista;
  - o resto é ajuste local, feito no admin, e é respeitado: o tipo tirado no admin não volta, o posto no admin fica.
- `ingestao.TipoMarcadoAplicado` guarda o que o arquivo já ofereceu a cada sistema, o que permite distinguir o ajuste
  local da regra.
- O modelo `TipoDocumentoMarcado` e a edição no admin continuam no `judicial`: a lista é lida pela tela do processo,
  e o `judicial` não depende da `ingestao` (é a ingestão que depende dele).
- As migrações `judicial` 0012 (só a carga) e 0023 deixam de carregar listas; a 0023 foi apagada e a 0024 passa a
  depender da 0022. Nos bancos que já as aplicaram, nada muda: a primeira aplicação do arquivo encontra os tipos já
  na lista e só os registra como oferecidos (no computador em que o Ofício ainda não estava, ele entra).

## Motivo

Um lugar só, legível e revisado no git, para um critério de produto; mudar a regra é editar o arquivo, sem migração
nova, e vale em todas as instalações no próximo `migrate`.

## Alternativas consideradas

- **Continuar com uma migração por mudança:** regra espalhada e migrações acumulando. Descartada.
- **Só acrescentar a cada migrate, sem registro do oferecido:** o tipo tirado no admin voltaria a cada `migrate`, e o
  arquivo não conseguiria retirar um tipo. Descartada.
- **Arquivo como espelho exato da lista:** apagaria os ajustes feitos no admin. Descartada.
- **Mover o modelo para a ingestão:** a tela do processo, no `judicial`, passaria a depender da ingestão, criando
  dependência nos dois sentidos. Descartada; o que é da ingestão é o critério, e ele passou para ela.

## Consequências

- Sistema que não está no arquivo começa sem lista, como antes; sistema do arquivo sem cadastro no banco é ignorado
  (o comando o informa, e um teste confere que todos os do arquivo existem no cadastro).
- Na primeira aplicação, um tipo que alguém tivesse tirado no admin antes desta mudança volta uma vez, porque não há
  como distinguir esse ajuste de um tipo que nunca foi aplicado; depois disso, a retirada é respeitada.
- O mesmo caminho serve para outras cargas de dados hoje em migrações, como o cadastro dos sistemas judiciais.
