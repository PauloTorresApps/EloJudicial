# 0015. Perspectiva pelo polo; riscos por regras, só na Olhadinha

- **Status:** Aceita em 2026-12-10. A perspectiva pelo polo está implementada (etapa E1, 2026-12-10:
  `sintese/perspectiva.py`, `templates/sintese/perspectiva.html`, `Execucao.partes`, migração 0011); os riscos
  e a Olhadinha, a implementar ([planos/olhadinha.md](../../planos/olhadinha.md)).
  Decide os pontos em aberto da [0014](0014-perspectiva-como-ponto-de-vista.md) e substitui a escolha
  "entre as partes" da [0012](0012-perspectiva-escolhida-pelo-usuario.md).
  O código de cada parte nos destinatários foi substituído pelo código do polo na
  [0016](0016-decisoes-da-olhadinha.md).
- **Data:** 2026-12-10
- **Origem:** decisões do responsável pelo projeto sobre as perguntas P10, P11 e P12 do plano da Olhadinha.

## Contexto
A 0014 fez da perspectiva o ponto de vista da síntese: pendências, obrigações e riscos de quem foi
escolhido. Ficaram três pontos em aberto: quem se escolhe (uma parte ou o polo), como os riscos são
produzidos e onde a avaliação aparece.

## Decisão
- **A perspectiva é o polo** (P11), qualquer que seja o número de partes e de representantes nele. A tela de
  escolha lista os polos do processo (com o nome que o tribunal dá: AUTOR, RÉU, EXEQUENTE, INVESTIGADO,
  TERCEIRO…), cada um com as partes como informação, e a visão neutra. Não se escolhe mais uma parte
  isolada.
  - Tudo o que se dirige a qualquer parte do polo, ao polo inteiro, aos representantes dessas partes
    (advogado, defensoria, "a defesa") ou a todas as partes conta para o polo. A linha mostra a quem do polo
    se dirige quando o item é de uma parte só ("dirigido a Fulano").
  - Na visão neutra, o quadro agrupa por polo.
  - As execuções já gravadas com uma parte (`{nome, polo, polo_descricao}`) valem como o polo dessa parte.
- **Riscos só por regras, sem chamada nova ao modelo** (P10): a camada 1 do plano (seção 4.6). A avaliação
  pelo modelo (camada 2) fica para depois de medir a camada 1 no conjunto de avaliação (C4), com decisão
  própria.
- **A avaliação fica só na Olhadinha** (P12). A narrativa de cada fase continua só com os fatos, com o
  destaque da 0012 (agora pelo polo) e sem opinião.

## Alternativas consideradas
- **Escolher uma parte (como na 0012):** mais fino, mas o usuário pensa no lado do processo, e num polo com
  várias partes o que se dirige "à defesa" ou "aos réus" ficaria ambíguo.
- **Riscos pelo modelo desde já:** cerca de 10% a mais por execução e uma verificação nova, antes de saber se
  as regras bastam.
- **Avaliação também na narrativa:** espalharia a avaliação por todas as fases, mais difícil de conferir, e
  misturaria fato e avaliação no mesmo texto.

## Consequências
- `perspectiva.py` passa a escolher e a rotular pelo polo; a instrução da narrativa fala do polo e das partes
  dele. Uma execução PREPARADA com perspectiva de parte é refeita como hoje
  ([0010](0010-preparada-refeita-apos-nova-ingestao.md)), se a escolha mudar.
- Os destinatários dos itens continuam com o código de cada parte (plano, seção 3), mais os códigos de polo:
  o quadro agrega pelo polo e ainda mostra a quem se dirige.
- Os riscos não custam nada a mais e são os mesmos para o polo em qualquer visão: na neutra, o grupo de um
  polo traz exatamente os pontos que esse polo vê na sua perspectiva.
