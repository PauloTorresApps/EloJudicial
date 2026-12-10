# 0016. Decisões de produto da Olhadinha

- **Status:** Aceita em 2026-12-10. P1 implementado na etapa E2 (2026-12-10: `esquemas.ItemNovo.polos`,
  `esquemas.Efeito`, `VERSAO_CONSOLIDACAO = 2`, `estado.problemas`); o resto, a implementar
  ([planos/olhadinha.md](../../planos/olhadinha.md)).
  Substitui o ponto da [0015](0015-perspectiva-pelo-polo-e-riscos-por-regras.md) sobre o código de cada parte
  nos destinatários.
- **Data:** 2026-12-10
- **Origem:** respostas do responsável pelo projeto às perguntas P1 a P9 do plano da Olhadinha.

## Contexto
A Olhadinha é o quadro de leitura rápida no topo da síntese, escrito do ponto de vista do polo escolhido
([0014](0014-perspectiva-como-ponto-de-vista.md), [0015](0015-perspectiva-pelo-polo-e-riscos-por-regras.md)).
O plano deixou nove perguntas de produto para o responsável.

## Decisão
- **P1. A quem se dirige um item: pelo polo.** O modelo marca cada item com o código do polo que o tribunal
  manda (AT, PA, TC…; no dev, AT com AUTOR, REQUERENTE, RECLAMANTE; PA com RÉU, INVESTIGADO, REQUERIDO,
  ACUSADO) ou com valores fixos (todos os polos, juízo, serventia, MP não cadastrado, não identificado). O
  usuário nunca vê o código: lê o nome do polo dado pelo tribunal. Não há código por parte.
- **P2. As intimações pendentes do próprio usuário entram** na pergunta "o polo precisa fazer algo?",
  ligadas ao polo da parte destinatária, com prazo como o tribunal informou e sem data final.
- **P3. Sem documento para citar,** a linha diz "Não foi possível localizar".
- **P4. Execuções antigas** ficam como estão, sem Olhadinha.
- **P5. A Olhadinha não é editável.** É gerada dos dados da execução e vai acima do texto na tela e nos
  arquivos baixados. Editar a síntese não a altera.
- **P6. Sem seletor de perspectiva** na tela da síntese: vale a escolhida na tela que abre ao pedir a síntese.
- **P7. "Continua valendo" considera tudo o que pode interferir nos rumos do processo:** revogação,
  reconsideração, embargos, anulação, cassação, suspensão, desistência, acordo, extinção, trânsito em julgado
  e recursos, não só o recurso como hoje.
- **P8. O glossário é revisado pelo usuário que gera a síntese,** na revisão antes de confirmar; termo errado
  é motivo de rejeição com comentário.
- **P9. Até 5 linhas por pergunta,** com "e mais N na Situação atual".

## Alternativas consideradas
- **Código por parte (P1),** proposto no plano: mostraria a quem, dentro do polo, o item se dirige, mas o
  responsável preferiu o polo, que é o que o usuário lê.
- **Olhadinha editável com marca de edição (P5):** daria liberdade ao usuário, mas o quadro deixaria de ser
  conferível contra os dados.
- **Quadro montado na hora para as execuções antigas (P4):** sem o polo dos itens, a pergunta 5 ficaria vazia.

## Consequências
- A consolidação passa à versão 2 do esquema (polos dos itens e efeitos sobre decisões); nenhuma análise de
  peça é paga de novo.
- A vigência deixa de ser só por recurso (plano, seção 3.2), o que também corrige a "Situação atual".
- `fonte.py` passa a ler as intimações do usuário; elas são copiadas para a execução, para o arquivo
  baixado ser sempre o mesmo.
- Confirmado pelo responsável em 2026-12-10: o formato do P5 é PDF (já existente) e a leitura da IA entra na
  vigência (P7), abaixo dos movimentos do tribunal e conferida pelo código.
- **Tipo do movimento só pelo código** (responsável, 2026-12-10): na vigência ampliada, o efeito de um
  movimento sai do código TPU exato (o nacional ou, no eproc, o "pai nacional", que é o código do próprio
  movimento), por uma tabela código → efeito, sem herança pela árvore da TPU e sem o nome do movimento.
  Código fora da tabela não tem efeito. A tabela vai na entrega da etapa E3 para o responsável ver.
- **Destinatário que não é parte** (responsável, 2026-12-10, após a medição da E2 no plano, seção 9.1): os
  polos dos itens ganham o valor fixo `nao_parte`, para quem recebe ordem sem estar na lista de partes
  (empresa oficiada, banco, perito, órgão público). Motivo: na medição, as duas determinações sem polo eram
  ofícios à concessionária de energia, que não é parte; marcá-las `nao_identificado` contava como falha da
  IA e acenderia o aviso `polo_nao_identificado` sem razão. `nao_parte` conta como polo identificado; no
  quadro aparece como "Terceiro não-parte" e não entra nos riscos de polo algum.
