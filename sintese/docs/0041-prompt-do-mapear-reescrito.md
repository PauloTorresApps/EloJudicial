# 0041. Prompt padrão do sintese-mapear reescrito, campo a campo

- **Status:** Aceita
- **Data:** 2026-12-11
- **Origem:** prompt proposto pelo responsável pelo projeto, adaptado tecnicamente ao esquema da extração; a
  versão adaptada foi aprovada por ele.
- **Complementa:** [0008](0008-llm-pelo-openrouter-com-perfis-por-etapa.md)

## Contexto
O prompt padrão do `sintese-mapear` tinha seis regras curtas. O responsável escreveu um prompt mais completo:
papel de analista jurídico sênior, regras inegociáveis e um formato de saída em oito seções Markdown. A etapa,
porém, devolve o JSON da `ExtracaoPeca` (tipo, autor, resumo, resultado, fatos, itens, referências e
incertezas), imposto pelo esquema da chamada. Por isso o formato em seções não podia ser usado: seria ignorado ou
rejeitado, e as seções sem campo se perderiam.

## Decisão
O prompt padrão (`sintese/prompts_padrao/sintese-mapear.md`) passa a ter três blocos:
- o papel e as entradas;
- as regras inegociáveis do responsável: fidelidade, alegação × fato × decisão, rastreabilidade, referência
  cruzada, dados tarjados, lacunas e estilo;
- uma seção que diz como preencher cada campo do esquema.

A página fica só no campo `pagina` de cada trecho, sem "[p. X]" nos textos. O texto enviado marca as páginas como
`[página N]`. O perfil do banco de desenvolvimento foi atualizado. O esquema não muda (versão 2).

## Motivo
As regras melhoram a qualidade da extração, sobretudo por atribuir cada alegação a quem a faz, e a seção campo a
campo põe cada informação onde as etapas seguintes a procuram.

## Alternativas consideradas
- **Usar o prompt com as oito seções em Markdown:** descartada. Não é compatível com a saída estruturada.
- **Ampliar o esquema com teses, provas e valores em campos próprios:** adiada. Mexe na consolidação, na redação e
  na Olhadinha. Por ora, valores e fundamentos decisivos vão em `fatos`.

## Consequências
- O prompt entra no hash do perfil. A análise das peças guardada em cache deixa de valer, e a próxima síntese de
  cada processo analisa todas as peças de novo. É o custo de qualquer mudança de prompt.
- Num perfil já ajustado no admin de outro computador, o prompt precisa ser trocado à mão.
- A melhoria deve ser conferida com a avaliação dos 8 casos fictícios (`avaliar_sintese --gerar`, com custo).
