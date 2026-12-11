# 0026. Verificação dos polos e da Olhadinha, escore versão 4

- **Status:** Aceita
- **Data:** 2026-12-10
- **Origem:** etapa E8 da Olhadinha ([planos/olhadinha.md](../../planos/olhadinha.md), seção 8). As regras são do
  plano; os critérios abaixo, onde o plano não chegava ao dado, são proposta técnica aceita na entrega.

## Contexto
A E3 já trouxe `vigencia_conflitante` e `efeito_sem_amparo` ([0021](0021-vigencia-ampliada-e-situacao-do-processo.md),
escore versão 3). Faltavam as regras dos polos dos itens (E2) e do quadro da Olhadinha (E5 a E7).

## Decisão
Seis regras em `sintese/verificacao.py`, conteúdo em `dados/verificacao.toml` ([polos]):

| Regra | Nível | Critério implementado |
|---|---|---|
| `polo_nao_identificado` | aviso | Item do estado final ainda pendente (determinação pendente, obrigação em aberto ou em cumprimento) com `nao_identificado` |
| `polo_incompativel` | aviso | Pedido de uma parte cuja peça de origem tem autor `juizo`, `tribunal` ou `serventia`; ordem (determinação, medida, obrigação) a uma parte que não cita nenhum ato do juízo |
| `prazo_sem_fonte` | aviso | `prazo_dias` do item que não está em nenhum item extraído das peças citadas; sem extração das peças citadas, cala |
| `pendencia_com_decisao_posterior` | aviso | Peça com pedido pendente apreciada (vínculo `aprecia`) por decisão posterior **com resultado** que nenhum pedido dessa peça cita; um alerta por peça e decisão |
| `riscos_diferentes_entre_polos` | erro | O grupo de um polo na visão neutra difere da visão do polo (perguntas 5 e 6) |
| `olhadinha_sem_citacao` | erro | Linha de item do quadro, em qualquer visão e fora dos "Termos usados", sem `[doc:]` nem "Não foi possível localizar" |

- **Escore versão 4**, com os pesos de antes (erro 20, aviso 5). Escores gravados ficam com a versão deles: a
  verificação não roda de novo numa execução que já tem escore (teste).
- **As intimações são copiadas antes da verificação** no fechamento da consolidação, porque as duas regras da
  Olhadinha montam o quadro (antes a cópia vinha depois).

## Motivo
- `polo_incompativel`: a extração não diz o polo de quem escreveu a peça, só o autor (`esquemas.Autor`); a parte da
  regra "determinação citando só peça do próprio polo" virou "ordem sem nenhum ato do juízo", que é o que se pode
  conferir e cobre o mesmo erro (ordem inventada a partir de uma petição).
- `pendencia_com_decisao_posterior`: como o plano escreveu (todo pedido pendente cuja peça é apreciada depois), a
  regra deu 2 a 8 avisos por execução no desenvolvimento, quase todos falsos: o recebimento da denúncia "aprecia" a
  inicial e não decide o pedido de condenação. Restrita, ela aponta só a decisão que a consolidação ignorou.
  Conferida a seco nas execuções 202 a 209: nenhum aviso.
- `riscos_diferentes_entre_polos` não deve disparar, porque a E6 usa a mesma função nas duas visões
  ([0024](0024-perguntas-5-e-6-e-recorte-pelo-polo.md)); é rede de segurança para mudanças futuras.

## Alternativas consideradas
- **Regra de pendência como no plano:** descartada pelo ruído medido.
- **Gravar o polo do autor na extração** para a regra de ordem: descartada agora; muda o esquema da extração (C3) e
  invalida as extrações reaproveitadas.
- **Rodar as regras da Olhadinha na exibição**, sem passar pelo escore: descartada; o plano põe as duas no escore.

## Consequências
- As execuções gravadas antes não ganham os alertas novos. As regras dos polos calam nos estados da versão 1 (sem
  polos), que são todos os do banco de desenvolvimento.
- A verificação monta o quadro uma vez por visão (neutra mais uma por polo); custo só de banco, sem modelo.
