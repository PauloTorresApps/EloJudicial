# 0004. Uma migração por módulo, e nenhum dado de produto em migração

- **Status:** Aceita; o momento da etapa 2 foi substituído pela [0005](0005-etapa-2-da-consolidacao-antecipada.md)
- **Data:** 2026-12-18
- **Origem:** escolha do responsável pelo projeto

## Contexto

Em um mês, o projeto acumulou 59 migrações: 24 no `judicial`, 21 na `sintese`, 10 na `ingestao`, 2 no `tpu` e 1 no
`core` e no `openrouter`. Para ler o estado do banco era preciso percorrer a cadeia, e boa parte das migrações não
mudava estrutura: carregava cadastros (sistemas judiciais, ambientes, tipos de documento marcados, semente da TPU) ou
corrigia dados que já existiam quando um campo nasceu. Este computador e o do trabalho já aplicaram toda a cadeia, e
o Django nunca roda de novo uma migração já aplicada: editar uma migração antiga não chega a esses bancos.

## Decisão

- Cada módulo passa a ter uma migração só, `0001_consolidada`, gerada a partir dos modelos e com a lista das antigas
  que ela substitui (`replaces`). Banco novo roda só a consolidada; banco que já aplicou todas as antigas só a
  registra como aplicada; banco que parou no meio termina pelas antigas e depois a registra. `core` e `openrouter`,
  com uma migração cada, ficam como estão.
- As correções de dados antigos (`judicial` 0018, 0020, 0022 e 0025) não entram na consolidada: num banco novo não
  há o que corrigir, e nos existentes já rodaram.
- Os cadastros saem das migrações e passam a arquivos de dados aplicados a cada `migrate` (sinal `post_migrate`),
  que criam o que ainda não ofereceram e respeitam os ajustes feitos no admin: sistemas e ambientes
  ([judicial/docs/0026](../../judicial/docs/0026-sistemas-judiciais-em-arquivo.md)), tipos marcados
  ([ingestao/docs/0026](../../ingestao/docs/0026-tipos-marcados-em-arquivo-da-ingestao.md)) e semente da TPU
  ([tpu/docs/0002](../../tpu/docs/0002-semente-da-tpu-a-cada-migrate.md)).
- Regra daqui em diante: dado de produto não entra em migração; a consolidação se repete em marcos (por exemplo,
  antes de cada implantação em produção), do mesmo jeito.
- Em duas etapas. Etapa 1 (esta): consolidadas ao lado das antigas. Etapa 2: depois que todas as instalações
  rodarem o `migrate` da etapa 1, apagar as antigas e a lista `replaces`.

## Motivo

O estado do banco fica legível num lugar só por módulo, e o critério de produto, num arquivo de dados revisado no
git. As duas etapas são o caminho do próprio Django para bancos que já aplicaram a cadeia antiga, sem passo manual
em nenhuma instalação.

## Alternativas consideradas

- **Editar as migrações antigas:** não chegaria aos bancos que já as aplicaram. Descartada.
- **Apagar tudo, gerar do zero e marcar como aplicada em cada banco (`migrate --fake`):** mais curto, mas exige um
  passo manual em cada instalação, e um banco fora do estado exato fica com diferenças que ninguém percebe.
  Descartada.
- **Deixar como estava:** as migrações não pesam no funcionamento (criar o banco de teste levava 2,6 s), mas o
  acúmulo e os cadastros espalhados pioram com o tempo. Descartada.

## Consequências

- Verificação feita: um banco novo criado pelas consolidadas e um criado pela cadeia antiga têm a mesma estrutura
  (463 instruções do `pg_dump --schema-only`, mesmas tabelas, colunas, índices e restrições; só a ordem das colunas
  difere, porque na cadeia antiga o campo acrescentado depois fica no fim) e os mesmos cadastros (23 sistemas, 36
  ambientes, 151 tipos marcados, 1 825 itens da TPU). Um banco parado no meio da cadeia terminou igual a eles.
- O `judicial` ganha a `0002_cadastro_aplicado`, depois da consolidada, para o registro do cadastro pelo arquivo.
- Até a etapa 2, os arquivos antigos continuam no repositório e não devem ser editados.
