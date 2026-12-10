# 0024. Perguntas 5 e 6 da Olhadinha e o recorte pelo polo

- **Status:** Aceita
- **Data:** 2026-12-10
- **Origem:** etapa E6 da Olhadinha ([planos/olhadinha.md](../../planos/olhadinha.md), seções 5 e 6). Polo como
  perspectiva, riscos só por regras e avaliação só na Olhadinha são escolhas do responsável pelo projeto
  ([0015](0015-perspectiva-pelo-polo-e-riscos-por-regras.md)); os detalhes abaixo são proposta técnica aceita na
  entrega.

## Contexto
O quadro da E5 ([0023](0023-quadro-da-olhadinha.md)) responde às perguntas 1 a 4 com os mesmos fatos para todos. As
perguntas 5 ("o polo precisa fazer algo?") e 6 ("pontos de atenção") dependem do polo, e a visão neutra precisa
mostrá-las para cada polo sem tomar partido.

## Decisão
1. **Uma função por polo para cada pergunta**, usada tanto na visão do polo quanto no grupo dele na visão neutra:
   o grupo de um polo na neutra é, linha a linha, igual à visão dele (teste). Nas perguntas 5 e 6 não há a marca
   "dirigido ao seu polo", porque tudo ali já é do polo.
2. **Um item é do polo** quando o código dele está nos `polos` do item (E2) ou, fora os pedidos, quando o item
   se dirige a `todos_os_polos`. Execuções com estado da versão 1 (sem polos) não têm nada dirigido a polo.
3. **Pergunta 5:** as intimações pendentes ligadas ao polo (E4), depois as determinações pendentes e as
   obrigações em aberto dirigidas a ele, primeiro as que têm prazo. As intimações sem polo aparecem à parte, em
   "Intimações pendentes em seu nome, sem polo identificado". Sempre com a hora da consulta das intimações e com
   a frase fixa "A síntese não substitui a leitura das intimações no sistema do tribunal". Sem nada: "Nenhuma
   providência localizada nas peças analisadas", e, se houver alerta de cobertura, "Esta resposta pode estar
   incompleta". Nunca que o polo não precisa fazer nada.
4. **Pergunta 6:** as nove regras da seção 6 do plano, nesta ordem, com o rótulo de cada uma; título "Pontos de
   atenção para {polo}" (ou "por polo") e a nota "Apoio à leitura, não é parecer jurídico".
   - `decisao_favoravel_atacada` e `decisao_favoravel_desfeita` olham a vigência gravada das decisões citadas pelo
     item; `pedido_negado` só vale se nenhuma dessas decisões tem recurso registrado.
   - `lacuna` vira **uma linha por tipo de alerta** (decisão não ingerida, peça essencial indisponível), com a
     contagem e a peça mais recente: no processo 5000976-87.2013.8.27.2733, 15 despachos não ingeridos, um por
     linha, empurravam os outros pontos para fora do limite de 5.
5. **"Pedido contra o polo"** fica só na pergunta 6 (`pedido_contra_pendente`: pedido pendente de outro polo
   de partes) e não na 5. O estado registra quem pediu, não contra quem; um pedido pendente do outro lado nem
   sempre pede uma providência do polo, e listá-lo como "o que fazer" afirmaria o que as peças não dizem.
6. **Destaque nas perguntas 2 a 4:** na visão de um polo, os itens dele vêm primeiro e levam "(do seu polo)" nos
   pedidos ou "(dirigido ao seu polo)" nos demais. Os fatos, as situações e as citações não mudam (teste).

## Motivo
A mesma função para a visão do polo e para o grupo dele na neutra garante a consistência por construção, que o
plano pede na regra `riscos_diferentes_entre_polos` (E8). Juntar as lacunas mantém o quadro legível em processos
longos com muitas peças fora da ingestão.

## Alternativas consideradas
- **Pedido contra o polo na pergunta 5**, como está na seção 5 do plano: descartada pelo motivo do item 5.
- **Uma linha por lacuna:** descartada pelo exemplo do item 4.
- **Ligar as intimações ao MP que não é parte ao valor `ministerio_publico`:** continua em aberto
  ([0022](0022-intimacoes-pendentes-na-execucao.md)); por ora aparecem sem polo.

## Consequências
- Nenhuma chamada nova ao modelo.
- Como o quadro é gerado na exibição (0023), as execuções já montadas desde a E4 passam a mostrar as perguntas 5 e 6.
