# 0027. Gabarito da Olhadinha: conferência por comando, casos reais fora do git

- **Status:** Aceita
- **Data:** 2026-12-10
- **Origem:** etapa E9 da Olhadinha ([planos/olhadinha.md](../../planos/olhadinha.md), seção 11). Proposta técnica
  aceita na entrega; a pasta `avaliacao/real/` já estava prevista no plano da síntese (`planos/sintese.md`, S11).

## Contexto
A E9 mede o quadro nos nove casos da seção 11 com processos reais anotados. O conjunto anotado do C4 ainda não
existe, as sínteses de teste gastam com o modelo, e o repositório é público: as anotações citam processos reais e
o que neles se decidiu.

## Decisão
1. **Formato:** um TOML por caso (`sintese/avaliacao/exemplo.toml`, com processo fictício): número CNJ do processo
   (ou a execução), as visões a conferir, a situação esperada do processo, a vigência esperada das decisões pelo
   número do documento ("12.1") e trechos que devem ou não aparecer em cada pergunta, em todas as visões ou numa.
2. **Conferência:** `manage.py conferir_olhadinha [arquivos]` (`sintese/gabarito.py`) monta o quadro como a tela,
   só lendo o banco, e sai com código 1 se algum caso falhar. Sem arquivos, confere os de `avaliacao/real/`.
3. **Casos reais fora do git:** `sintese/avaliacao/real/` está no `.gitignore`, fora o `LEIA-ME.md`.
4. A geração das sínteses dos casos não faz parte do comando: é pedida pela tela, com autorização de gasto.

## Motivo
Separar gerar (caro, uma vez) de conferir (grátis, sempre) permite repetir a conferência a cada mudança nas tabelas
(vigência, glossário, regras da Olhadinha) sem gastar com o modelo. TOML segue as demais tabelas do módulo.

## Alternativas consideradas
- **Casos reais no repositório, anonimizados:** descartada; a anonimização de peças processuais não é confiável o
  bastante para um repositório público, e o número do processo é o que liga o caso à execução.
- **Gabarito em tabela do banco, editada no admin:** adiada; o C4 (planos/sintese.md) decide o formato do conjunto
  anotado da síntese inteira, e este formato pode ser absorvido por ele.
- **Conferir o Markdown inteiro contra um arquivo esperado:** descartada; qualquer ajuste de texto quebraria todos
  os casos. Trechos por pergunta conferem o que importa.

## Consequências
- A E9 só termina com os casos anotados e as sínteses geradas. O banco de desenvolvimento tem 8 processos com
  documentos e não cobre os casos 1, 2, 3 (reconsideração e cassação) e 5 (ver o plano, seção 9.8).
- Quem anota precisa de acesso à máquina (a pasta não vai pelo git).
