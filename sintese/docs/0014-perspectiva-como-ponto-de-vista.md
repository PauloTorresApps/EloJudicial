# 0014. Perspectiva como ponto de vista: pendências, obrigações e riscos da parte escolhida

- **Status:** Aceita em 2026-12-10 (a implementar com a Olhadinha, [planos/olhadinha.md](../../planos/olhadinha.md)).
  Substitui em parte a [0012](0012-perspectiva-escolhida-pelo-usuario.md): a escolha da perspectiva e a visão
  neutra continuam; muda o que a perspectiva faz.
  Os pontos em aberto foram decididos na [0015](0015-perspectiva-pelo-polo-e-riscos-por-regras.md).
- **Data:** 2026-12-10
- **Origem:** decisão do responsável pelo projeto, ao revisar o plano da Olhadinha.

## Contexto
Pela 0012, a perspectiva só orienta o destaque da narrativa de cada fase, "sem opinar ou aconselhar". O
responsável quer que ela defina o ponto de vista da síntese: quem escolhe uma parte (por exemplo, o autor)
quer saber o que é risco para essa parte e o que ela tem de cumprir; quem escolhe a visão neutra quer o
quadro de todas as partes.

## Decisão
- **Com uma parte escolhida** (qualquer polo: autor, réu, terceiro, vítima, fiscal da lei…), a síntese
  apresenta, do ponto de vista dessa parte:
  - as **pendências e obrigações** que ela tem de cumprir (determinações, prazos, obrigações e condenações
    dirigidos a ela ou ao polo dela, ou comuns a todas as partes);
  - os **riscos** para ela (o que lhe é desfavorável ou pode vir a ser);
  - as **intervenções** que a afetam (pedidos da outra parte, decisões e recursos que a atingem).
- **Na visão neutra**, a síntese faz o mesmo para **cada parte**, agrupado por parte, sem tomar partido.
- **Os fatos não mudam com a perspectiva:** a ordem, a situação dos itens e das decisões, as citações e os
  alertas são os mesmos em qualquer ponto de vista. Muda o recorte, a ordem e a avaliação apresentada.
- Toda pendência e todo risco cita a peça de origem (`[doc:<id>]`), não calcula data final de prazo e não diz
  que a parte "não precisa fazer nada" quando houver peça não analisada ou decisão não ingerida.
- A avaliação vai identificada como apoio à leitura, não como parecer jurídico.

## Em aberto (perguntas do plano)
- Como os riscos são produzidos: por regras sobre o estado, sem IA, ou por uma chamada nova ao modelo, com
  custo e verificação próprios (plano, seção 4.6, pergunta P10).
- Se a perspectiva pode ser um polo inteiro ("todos os autores") além de uma parte (pergunta P11).
- Se a narrativa por fase também passa a trazer a avaliação, ou se ela fica só na Olhadinha (pergunta P12).

## Alternativas consideradas
- **Manter a 0012 (só destaque, sem avaliação):** segura, mas não responde ao que o usuário procura ao
  escolher uma parte.
- **Uma síntese diferente por perspectiva, desde a análise das peças:** perderia o cache das extrações
  ([0006](0006-cache-por-usuario-e-retrato-do-perfil.md)) e os fatos poderiam variar entre perspectivas.

## Consequências
- Exige saber a quem cada item se dirige, de forma estruturada (plano, seção 3: código da parte na
  consolidação).
- A regra "não opine, não aconselhe" da instrução da perspectiva (`perspectiva.instrucao`) muda para a parte
  da avaliação; a narrativa dos fatos continua sem opinião.
- A verificação ganha regras para as pendências e os riscos (plano, seção 5).
