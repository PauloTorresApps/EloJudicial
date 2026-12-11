# 0033. Atualização da síntese: documentos novos pela tela do processo e recomposição a partir da fase afetada

- **Status:** Aceita
- **Data:** 2026-12-11
- **Origem:** escolha do responsável pelo projeto entre as opções da S10.1 ([planos/sintese.md](../../planos/sintese.md)):
  "Atualizar" abre a tela de novo lote com os documentos novos marcados, e a nova geração reaproveita as fases
  anteriores à primeira afetada; e, para não perder os documentos antigos (regra da [0018](0018-documentos-da-ultima-ingestao.md)),
  marcar os antigos e os novos sem baixar de novo o que já foi baixado. A regra de comparação (assinatura das fases e
  das ligações) é proposta técnica aceita.

## Contexto
O plano pede a atualização "sempre iniciada pelo usuário: os documentos novos são baixados pelo `LoteIngestao`
existente (...), recompondo a partir da fase mais antiga afetada". Sem isso, gerar de novo um processo que ganhou
dois eventos pagava de novo a ligação e a redação de todas as fases (o MAP já saía do cache, [0006](0006-cache-por-usuario-e-retrato-do-perfil.md)).
E a síntese usa só os documentos da última ingestão (0018): um lote só com os novos tiraria os antigos da síntese.

## Decisão
1. **Botão "Buscar documentos novos"** na execução pronta (aguardando revisão ou confirmada): grava, pela fonte, a
   sugestão de seleção (`judicial/docs/0019`): os documentos ingeridos que a síntese considera e os dos eventos
   depois do último que ela conhece; e abre a tela do processo com `?marcar=sugestao`. O usuário confere, ingere
   (os já baixados com o mesmo SHA-256 não vão de novo ao tribunal, `ingestao/docs/0025`) e, ao fim da ingestão,
   gera a síntese de novo, como sempre (com a perspectiva e a estimativa de custo).
2. **Base da recomposição** (`recomposicao.base`): a execução pronta mais recente da mesma síntese e da mesma
   perspectiva. Não servem as rejeitadas e descartadas, as que são só a linha do tempo ([0031](0031-modo-degradado-linha-do-tempo.md))
   nem qualquer base para um replay ([0032](0032-replay-com-o-retrato-gravado.md)), que existe para refazer.
3. **Ligação pela IA (camada 4)** de uma peça é copiada da base quando a peça, os candidatos (na mesma ordem) e as
   análises de todos eles são iguais (mesmo texto, situação, metadados e extrações do MAP) e o retrato do perfil
   `sintese-vincular` é o mesmo. Desfechos de falha ou bloqueio não são copiados.
4. **Fases** (`recomposicao.fases_reaproveitaveis`): do começo do processo até a primeira fase cuja **assinatura**
   mudou, o estado e a narrativa são copiados da base, sem chamar o modelo. A assinatura de uma fase reúne o tipo e
   os limites, os movimentos dela, os documentos (metadados, SHA-256 e extrações) e os vínculos que saem deles. Uma
   fase só é copiada se todas as anteriores também foram (o estado de uma é a base da seguinte), se os retratos de
   `sintese-consolidar` e `sintese-narrar`, as partes e o teto de sigilo são os mesmos, e se a fase da base foi
   redigida pela IA na versão atual da consolidação (não a lista automática nem a linha do tempo). Daí em diante, a
   redação segue normalmente. Alerta `fases_reaproveitadas` (informação).
5. A cópia guarda a referência à geração da base, para a trilha; o custo continua contado só na base.

## Motivo
O processo eletrônico não tem juntada retroativa: os documentos novos entram no fim, e as fases antigas não mudam.
Comparar o que entra em cada etapa (em vez de confiar em "nada mudou") pega também exclusões pelo tribunal, peças
reprocessadas e mudanças de perfil. A tela do processo continua sendo o único lugar onde se escolhe o que baixar.

## Alternativas consideradas
- **Baixa automática** (o botão cria o lote sozinho e encadeia a nova geração): descartada pelo responsável; o
  usuário quer conferir a seleção.
- **Lote complementar**, somado à última ingestão: descartado pelo responsável (ver `ingestao/docs/0025`).
- **Recompor a partir do primeiro evento novo, sem comparar:** descartada; uma exclusão pelo tribunal, uma peça
  reingerida com outro texto ou um perfil editado passariam despercebidos.
- **Copiar só as fases e chamar de novo a ligação pela IA:** descartada; a resposta do modelo para a mesma peça pode
  variar, o vínculo mudaria e, com ele, a assinatura de todas as fases.

## Consequências
- O índice do processo, que vai em toda chamada, muda com os eventos novos; uma fase anterior a eles é copiada mesmo
  assim, porque a redação só pode citar o que é da fase ou anterior (`estado.problemas`).
- A estimativa de custo da execução preparada continua para mais: não desconta as fases e ligações que serão
  copiadas (só se sabe depois da análise das peças).
- As edições do dono na versão da base não passam para a nova execução: ela começa da versão 1, gerada.
- Execuções anteriores à versão atual da consolidação (sem polos e efeitos) nunca servem de base.
