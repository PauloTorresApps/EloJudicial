# 0025. Linguagem simples e glossário da Olhadinha

- **Status:** Aceita
- **Data:** 2026-12-10
- **Origem:** etapa E7 da Olhadinha ([planos/olhadinha.md](../../planos/olhadinha.md)). O glossário como semente
  revisada pelo usuário é escolha do responsável pelo projeto (P8); os detalhes abaixo são proposta técnica aceita
  na entrega.

## Contexto
O quadro das E5 e E6 ([0023](0023-quadro-da-olhadinha.md), [0024](0024-perguntas-5-e-6-e-recorte-pelo-polo.md))
mostrava os valores internos das situações ("deferido", "pendente", "recurso pendente"), que pedem leitura técnica.
A Olhadinha é para quem não é do Direito.

## Decisão
1. **`dados/glossario.toml`** traz os rótulos simples e os termos explicados. Vale só para o quadro da Olhadinha; a
   "Situação atual" e as narrativas da síntese continuam como estão.
2. **Rótulos por categoria** para a situação dos itens: a mesma palavra muda de sentido conforme a categoria ("pendente"
   de um pedido é "aguardando decisão"; de uma ordem, "ainda não cumprida"). Também há rótulos para a situação das
   decisões, os efeitos, a situação do processo, o resultado das peças e os polos.
3. **Quem é o envolvido:** quando o item não diz o envolvido, o quadro mostra para quem ele se dirige (ou de quem é
   o pedido) pelos polos do item: "(para o juízo)", "(de Polo ativo)".
4. **"Termos usados"** ao fim do quadro, só com os termos do glossário que aparecem nele (fora das citações), em
   ordem alfabética, cada um com uma frase. Sem termo, sem a seção.
5. **Testes de cobertura:** todo valor de situação, efeito, situação do processo, resultado e polo tem rótulo (um
   valor novo no código sem rótulo quebra o teste), e todo o glossário cabe no Windows-1252, que é o que o PDF
   escreve com as fontes padrão: nada vira "?".
6. A tabela é **provisória** (semente escrita pelo agente). Quem gera a síntese revisa o quadro antes de confirmar;
   rótulo ou explicação errada é motivo de rejeição com comentário, e a tabela é corrigida.

## Motivo
Rótulos fixos por tabela mantêm o quadro sem nova chamada ao modelo e iguais entre execuções, e o leigo entende o
que foi decidido sem consultar ninguém. Listar só os termos que aparecem evita um glossário inteiro a cada quadro.

## Alternativas consideradas
- **Pedir ao modelo uma versão em linguagem simples:** descartada. Custa uma chamada por exibição, muda entre
  execuções e pode alterar o sentido; a Olhadinha é montada só por código (0023).
- **Um rótulo por valor, sem olhar a categoria:** descartada pelo exemplo do item 2.
- **Trocar os rótulos também na "Situação atual":** adiada. O corpo da síntese é lido por quem atua no processo, e a
  mudança mexeria nas versões já confirmadas.

## Consequências
- Nenhuma chamada nova ao modelo; as execuções já montadas passam a mostrar o quadro em linguagem simples.
- As descrições dos itens continuam como a consolidação as escreveu, às vezes longas e técnicas; encurtá-las fica em
  aberto (ver o plano, seção 9.6).
