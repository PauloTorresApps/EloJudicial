# 0005. Etapa 2 da consolidação antes do migrate em todas as instalações

- **Status:** Aceita
- **Data:** 2026-12-18
- **Origem:** escolha do responsável pelo projeto

## Contexto

A [0004](0004-consolidacao-das-migracoes.md) previa apagar as migrações antigas (etapa 2) só depois que todas as
instalações rodassem o `migrate` da etapa 1. O computador do trabalho ficará 30 dias sem acesso e não pode rodá-lo
antes disso. Esperar deixaria 57 migrações sem uso no repositório durante todo esse tempo.

## Decisão

- A etapa 2 é feita agora. `judicial`, `ingestao`, `sintese` e `tpu` ficam só com a `0001_consolidada`, e o
  `judicial` também com a `0002_cadastro_aplicado`. As consolidadas deixam de ter a lista `replaces`.
- O commit 0bad045 é o último que ainda tem as migrações antigas. Uma instalação que não rodou o `migrate` da etapa
  1 passa por ele antes de ir para a versão atual:

  ```
  git fetch origin
  git checkout 0bad045
  docker compose exec -T web python manage.py migrate
  git checkout main && git pull
  docker compose exec -T web python manage.py migrate
  docker compose restart web worker worker-ia
  ```

  Depois do primeiro `migrate`, `showmigrations judicial ingestao sintese tpu` deve mostrar a `0001_consolidada`
  aplicada nos quatro módulos.
- O `migrate` recusa, com essa instrução, o banco que tem migrações antigas aplicadas e não tem a consolidada.
- O teste do preenchimento da `judicial` 0018 sai junto com ela: o preenchimento rodava uma vez só, nos bancos que
  já existiam.

## Motivo

O passo extra é um só e fica escrito aqui e em `planos/pendencias.md`. Em troca, o repositório fica limpo desde já, e
nenhuma alteração dos próximos 30 dias corre o risco de mexer nas migrações antigas.

## Alternativas consideradas

- **Esperar os 30 dias (o previsto na 0004):** nenhum passo manual, mas as antigas ficariam no repositório sem uso
  e sem poder ser editadas.
- **Recriar o banco do trabalho do zero:** perderia as execuções e os dados que só existem lá (casos reais da
  Olhadinha, execuções 206, 210, 211 e 212). Descartada.

## Consequências

- Verificação feita: um banco novo criado só pelas migrações que ficaram tem a mesma estrutura do banco deste
  computador (482 instruções do `pg_dump --schema-only`) e os mesmos cadastros (23 sistemas, 36 ambientes, 151 tipos
  marcados, 1 825 itens da TPU). A suíte inteira passa.
- Um `migrate` direto na versão atual, num banco que não passou pela etapa 1, é recusado antes de aplicar qualquer
  migração (`core/consolidacao.py`, no sinal `pre_migrate`), com a mensagem que traz o procedimento acima. Sem essa
  recusa, o Django tentaria criar tabelas que já existem, e um módulo poderia ser migrado antes de outro falhar.
  Verificado num banco simulado: recusado, sem nenhuma tabela nem registro novo. A recusa pode sair do código na
  próxima consolidação.
- As linhas das migrações antigas continuam em `django_migrations` nos bancos existentes. O Django as ignora.
