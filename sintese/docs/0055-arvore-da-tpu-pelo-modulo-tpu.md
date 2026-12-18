# 0055. A árvore da TPU vem do módulo tpu, atualizado a partir do SGT do CNJ

- **Status:** Aceita
- **Data:** 2026-12-18
- **Origem:** escolha do responsável pelo projeto, registrada em [tpu/docs/0001](../../tpu/docs/0001-sgt-do-cnj-como-repositorio-da-tpu.md).
- **Substitui em parte:** a decisão das fases (S6, 2026-12-07, neste índice) no ponto em que a árvore da TPU
  ficava em `sintese/dados/tpu/*.tsv`, gerada por `manage.py gerar_tpu`.

## Contexto
As fases e a Olhadinha procuram os ancestrais de cada código na árvore de movimentos e de classes da TPU, e o
nome dos movimentos. A árvore ficava em arquivos da síntese. O responsável decidiu que a TPU passa a vir do SGT
do CNJ, guardada no banco e atualizada pelo admin (tpu/docs/0001).

## Decisão
- `sintese.tabelas.ancestrais` e `nomes_tpu` passam a ler a árvore de `tpu.arvore`. As funções e o resultado
  são os mesmos, e nenhum outro código da síntese muda.
- Os arquivos `sintese/dados/tpu/*.tsv` viraram a carga inicial do módulo `tpu` (`tpu/dados/semente/`), e o
  comando `gerar_tpu` foi retirado.
- A tabela de fases (`tpu_fases.toml`) e a de vigência (`vigencia.toml`) continuam na síntese: são regras do
  módulo, não dados do CNJ.

## Motivo
Uma só fonte da TPU para todo o sistema, atualizável sem commit.

## Alternativas consideradas
- **Manter os arquivos como fallback quando o banco estiver vazio:** descartada; seriam duas fontes. A carga
  inicial garante que o banco nunca fica vazio.

## Consequências
- Os testes de fases e de vigência que usam a árvore passam a ser `TestCase`.
- Uma versão nova da TPU vale para as sínteses feitas depois dela; as já feitas não mudam.
