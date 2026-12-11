# 0036. Intimações ao MP que não é parte em grupo próprio; data, hora e local da audiência marcada

- **Status:** Aceita
- **Data:** 2026-12-11
- **Origem:** escolhas do responsável pelo projeto sobre as pendências da Olhadinha ([planos/olhadinha.md](../../planos/olhadinha.md),
  seção 9.8): agrupar as intimações ao Ministério Público que não é parte (adiado na [0022](0022-intimacoes-pendentes-na-execucao.md)),
  trocar "Não foi possível localizar o documento" por "conforme a movimentação do evento N" na audiência marcada e
  mostrar a data e a hora dela (consequência em aberto na [0029](0029-audiencia-marcada-pelas-movimentacoes.md)).
  A forma de ler os complementos é proposta técnica aceita.

## Contexto
1. No banco de desenvolvimento, 334 das 482 intimações pendentes eram ao "MINISTÉRIO PÚBLICO" em processos em que ele
   não está cadastrado como parte (inquéritos, sobretudo). A Olhadinha as punha em "Intimações pendentes em seu nome,
   sem polo identificado", ao lado das que de fato não se sabe a quem vão.
2. A movimentação de audiência designada quase nunca tem documento; a linha terminava em "Não foi possível localizar
   o documento", que parece erro, quando a movimentação é a fonte.
3. O eproc manda nos complementos da movimentação o local, a data e a hora ("Local Sala de Audiências da 2ª Vara
   Criminal - 05/08/2026 15:00", às vezes seguido de ". Refer. Evento 51", ou só "18/07/2024 13:00") e uma linha
   "Movimentado por: <nome do servidor>". O retrato da execução não guardava os complementos.

## Decisão
1. **MP que não é parte:** a intimação que não liga a nenhuma parte e tem destinatário com "MINISTÉRIO PÚBLICO" no
   nome (normalizado) vai para o polo fixo `ministerio_publico` (`fonte._ligar`). Na pergunta 5, em todas as visões,
   fica num grupo próprio, "Intimações pendentes ao Ministério Público, que não é parte", antes das sem polo. O MP
   que é parte continua ligado pelo documento ou pelo nome das partes, antes dessa regra.
2. **Data, hora e local:** a preparação lê dos complementos de cada movimentação só a data e hora marcadas e o local
   (`tabelas.marcacao`), gravados em `MovimentoAnalisado.marcado_para` e `local_marcado` (migração 0016). "Movimentado
   por" não é lido.
3. **Linha da audiência marcada** (`dados/olhadinha.toml`, [audiencias]): com documento no evento, "Audiência de
   Instrução e Julgamento, designada no evento 3, para 05/08/2026 às 15:00, em Sala de Audiências… [doc]"; sem
   documento, "Audiência de Instrução e Julgamento, designada, para 05/08/2026 às 15:00, em Sala de Audiências…,
   conforme a movimentação do evento 3.". Sem data nos complementos, a linha fica sem ela.

## Motivo
O usuário do sistema é, em boa parte, o próprio Ministério Público: as intimações a ele são o que mais precisa de
providência e não devem se misturar com as de destinatário desconhecido. A data da audiência é a pergunta que vem
logo depois de "tem audiência?", e o tribunal já a dá padronizada; o nome do servidor não serve à síntese
(minimização).

## Alternativas consideradas
- **Pôr o MP que não é parte entre os polos** (com grupo nas perguntas 5 e 6 e na escolha da perspectiva):
  descartada; ele não é parte e o processo não o lista; o grupo próprio na pergunta 5 basta.
- **Guardar todos os complementos do movimento:** descartada; levaria o nome do servidor e textos que a síntese não
  usa.
- **Mudar também a linha da intimação sem documento** ("Não foi possível localizar o documento do evento"): fora do
  pedido; a intimação é aviso, não movimentação.

## Consequências
- Medição no banco de desenvolvimento (2026-12-11): as 191 movimentações de audiência designada dão data e hora; 174
  dão também o local.
- Vale para sínteses preparadas depois desta mudança (o retrato antigo não tem a data; as intimações das execuções
  antigas já foram copiadas com o polo vazio).
- Outro destinatário fora das partes (Defensoria, por exemplo) continua sem polo identificado.
