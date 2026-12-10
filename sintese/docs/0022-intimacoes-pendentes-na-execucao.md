# 0022. Intimações pendentes do dono copiadas para a execução

- **Status:** Aceita
- **Data:** 2026-12-10
- **Origem:** etapa E4 da Olhadinha ([planos/olhadinha.md](../../planos/olhadinha.md), seção 4). Usar as intimações
  (P2), "Não foi possível localizar" (P3) e o quadro não editável (P5) são escolhas do responsável pelo projeto
  ([0016](0016-decisoes-da-olhadinha.md)); os detalhes abaixo são proposta técnica aceita na entrega da etapa.

## Contexto
A pergunta 5 da Olhadinha ("o polo precisa fazer algo?") precisa das intimações que o tribunal mandou ao
usuário, além do que as peças mostram. Elas ficam em `judicial.AvisoPendente`, por usuário, e mudam a cada
consulta ao tribunal; a Olhadinha de uma execução, e o arquivo baixado dela, precisam ser sempre os mesmos.

## Decisão
1. **Leitura só em `sintese.fonte`** (`fonte.intimacoes`), o único ponto do módulo que lê `judicial`: os avisos
   **do próprio usuário** (regra R12), pendentes, do processo (pelo registro ou, se o aviso ainda não tem
   processo, pelo ambiente e o número).
2. **Ligação ao polo**, nesta ordem: o documento do destinatário igual ao de uma parte (principal ou outro
   documento da pessoa); igual ao de um representante (vale o polo das partes que ele representa); o nome
   normalizado (sem acentos, maiúsculas, espaços simples) de uma parte ou representante. Destinatário que leva
   a mais de um polo fica sem ligação. **O número do documento só serve à ligação:** não sai do `fonte`, não é
   copiado e não vai ao modelo.
3. **O que é copiado** é o que o tribunal informou: tipo de comunicação, prazo como informado ("10 dias",
   "Sem prazo"), se é urgente, se o prazo já está aberto no tribunal, data de disponibilização, evento,
   destinatário (nome) e o polo ligado. **Nunca a data final do prazo**, nem os outros parâmetros do aviso (o
   eproc manda a data final entre eles); a data final é da abertura de prazo
   ([judicial/0003](../../judicial/docs/0003-abertura-de-prazo.md)).
4. **Citação:** o documento do evento da intimação, na execução (o primeiro não formal; sem ele, o primeiro). Sem
   documento, a linha diz "Não foi possível localizar o documento do evento" e a intimação continua.
5. **Cópia na montagem** (`concluir_consolidacao`, em `Execucao.intimacoes`, migração 0013), com a hora da
   **última consulta completa e bem-sucedida** do usuário aos avisos do ambiente
   (`Execucao.intimacoes_consultadas_em`): só ela atualiza a lista de pendentes; a consulta só de urgentes não.
   A primeira cópia fica (idempotente). Execuções anteriores ficam com o campo nulo (P4).
6. A cópia não entra no texto editável da versão (P5): o quadro da E5 a lê de `Execucao.intimacoes`
   (`sintese/intimacoes.py`: `linha`, `consultadas`, `por_polo`).

## Motivo
A cópia com a hora da consulta faz o quadro reproduzível e honesto sobre a idade dos dados ("intimações
consultadas em…"). A ordem documento → representante → nome vai do dado mais seguro ao menos seguro; o
representante entra porque a intimação pode ir ao advogado, e o plano conta o que se dirige ao representante
para o polo da parte representada.

## Alternativas consideradas
- **Ler as intimações ao exibir:** descartada; a Olhadinha mudaria depois de confirmada e o arquivo baixado não
  bateria com a tela.
- **Ligar o Ministério Público que não é parte ao valor `ministerio_publico`:** adiada. No dev, 334 das 482
  intimações pendentes são ao "MINISTÉRIO PÚBLICO" em processos em que ele não está cadastrado como parte
  (inquéritos, sobretudo); pelo plano, aparecem em "Intimações pendentes em seu nome", fora dos polos. Fica para
  o responsável decidir na E6, quando o recorte por polo existir.
- **Copiar a data final informada pelo eproc:** descartada pelo plano (seção 4).

## Consequências
- Nenhuma chamada nova ao modelo.
- Conferência a seco no dev (2026-12-10): 148 das 482 intimações pendentes ligam pelo documento (145 ao polo
  ativo, 3 ao passivo); as outras 334 são as do MP fora das partes. Ligação por representante e por nome só
  têm teste sintético.
- Se o usuário não consultou os avisos completos no ambiente, o quadro diz que não há consulta.
