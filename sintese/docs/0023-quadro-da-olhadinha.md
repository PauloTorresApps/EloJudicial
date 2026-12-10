# 0023. Quadro da Olhadinha gerado na exibição, perguntas 1 a 4

- **Status:** Aceita
- **Data:** 2026-12-10
- **Origem:** etapa E5 da Olhadinha ([planos/olhadinha.md](../../planos/olhadinha.md), seções 5 e 7). Quadro sem IA,
  não editável, nos arquivos e só nas execuções novas são escolhas do responsável pelo projeto
  ([0016](0016-decisoes-da-olhadinha.md), P4, P5, P9); os detalhes abaixo são proposta técnica aceita na entrega.

## Contexto
O quadro precisa estar na tela e nos arquivos baixados, igual em toda versão da execução, e fora do texto que o
usuário edita. Os dados de que ele sai (fases, estado da última fase, vigência gravada, retrato, vínculos,
alertas e intimações copiadas) são imutáveis depois da montagem.

## Decisão
1. **Gerado a cada exibição, não gravado** (`sintese/olhadinha.py`): o mesmo Markdown, do mesmo subconjunto que a
   tela e o PDF já entendem, com as citações `[doc:<id>]` convertidas na exibição. Sem chamada ao modelo.
2. **Onde aparece:** na tela, num quadro próprio acima do texto da versão; nos arquivos (Markdown e PDF), antes da
   primeira seção ("## ") do texto confirmado ou, num texto editado sem seções, logo depois do título. Nunca no
   texto editável.
3. **Só nas execuções montadas depois da E4** (`Execucao.intimacoes` não nulo): as anteriores ficam sem quadro (P4).
4. **Perguntas 1 a 4** (as 5 e 6 são da E6):
   1. fase atual (pela TPU) e situação do processo (pelos movimentos, [0021](0021-vigencia-ampliada-e-situacao-do-processo.md)),
      citando o documento do evento que definiu a situação ou o primeiro da fase; último ato relevante (o último
      documento não formal que seja ato decisório, de um dos tipos de `dados/olhadinha.toml` ou origem de vínculo
      `recorre`/`impugna`), com a data, o resultado e o aviso de peça não analisada;
   2. decidido e valendo: pedidos deferidos, medidas vigentes, obrigações em aberto e as decisões que não
      deixaram de valer (suspensa aparece como suspensa), da mais recente para a mais antiga;
   3. pendente: pedidos, determinações, obrigações e questões em aberto, primeiro os que têm prazo, depois os
      mais recentes; e as decisões com recurso pendente;
   4. mudou por último: itens novos, mudanças e efeitos sobre decisões da última fase consolidada.
5. **Regras comuns:** até 5 linhas por pergunta, com "E mais N na Situação atual"; cada linha termina com a
   citação do documento mais recente que a sustenta ou com "Não foi possível localizar o documento"; pergunta
   sem nada diz "Nada localizado nas peças analisadas", nunca que não há nada a fazer; se a execução tem alerta de
   cobertura (peça não analisada, decisão não ingerida, sigilo…), o quadro abre com "Esta resposta pode estar
   incompleta". Textos e listas em `dados/olhadinha.toml`, provisórios (R3).

## Motivo
Gerar na exibição dispensa armazenamento e migração, e os dados de origem já são imutáveis; o quadro sai igual em
toda versão e em todo arquivo da mesma execução. Citar o documento mais recente do item mostra a peça que deixou o
item na situação atual.

## Alternativas consideradas
- **Gravar o quadro na montagem:** descartada por ora; mudar o texto do quadro (E6, E7) exigiria regerar as
  gravações. Fica como opção se o custo da exibição pesar.
- **Pôr o quadro no Markdown da versão:** descartada (P5): a edição o alteraria.
- **Citar todos os documentos do item:** descartada; a linha ficaria longa demais para uma leitura de 30 segundos.

## Consequências
- Uma mudança nas tabelas ou no código do quadro muda também o quadro das execuções já confirmadas. Se for
  preciso congelar, a alternativa acima resolve.
- Conferência a seco no processo 5000976-87.2013.8.27.2733 (execução 206, anterior à E3): 15 decisões não
  ingeridas abrem o aviso de incompletude; 37 itens valendo e 15 pendentes cortados em 5.
