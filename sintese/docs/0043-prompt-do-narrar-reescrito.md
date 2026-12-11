# 0043. Prompt padrão do sintese-narrar reescrito; fechamento e ressalvas fora da conferência de ordem

- **Status:** Aceita
- **Data:** 2026-12-11
- **Origem:** prompt proposto pelo responsável pelo projeto, adaptado tecnicamente à verificação da narrativa; a
  versão adaptada e a mudança na conferência de ordem foram aprovadas por ele.
- **Complementa:** [0041](0041-prompt-do-mapear-reescrito.md) e [0042](0042-prompt-do-vincular-reescrito.md)

## Contexto
O responsável escreveu um prompt mais completo para a redação de cada fase: papel, regras inegociáveis
(fidelidade, neutralidade, rastreabilidade, alegação × fato × decisão, hierarquia processual, ordem causal, dados
tarjados, lacunas) e uma estrutura com abertura, desenvolvimento, fechamento e "Ressalvas da fase:". A saída já era
em parágrafos, mas três pontos entravam em conflito com a verificação:
- "Agrupe ou omita atos ordinatórios" poderia levar a omitir uma decisão, o que gera o aviso `omissao_ato_decisorio`.
- Um parágrafo sem citação é recusado, mas as ressalvas citavam o documento "se houver".
- O fechamento e as ressalvas resumem a fase e voltam a peças anteriores, o que geraria o aviso `ordem_narrativa`.

## Decisão
1. O prompt padrão (`sintese/prompts_padrao/sintese-narrar.md`) adota o texto do responsável com estes ajustes:
   - as entradas reais (peças da fase e anteriores ligadas, mudanças e estado ao fim da fase, perspectiva);
   - decisão, sentença, acórdão ou termo que decide nunca é omitido;
   - todo parágrafo cita ao menos um documento;
   - parágrafos corridos, sem listas de tópicos;
   - a regra concreta de não voltar a peça anterior à última citada no parágrafo precedente;
   - começos fixos para o fechamento ("Ao fim da fase,") e para as ressalvas ("Ressalvas da fase:").
2. A conferência de ordem (`verificacao.ordem_narrativa`) ignora os parágrafos que começam com esses dois textos
   (`PARAGRAFOS_DE_RESUMO`).
3. O perfil do banco de desenvolvimento foi atualizado.

## Motivo
O texto do responsável pede o que faltava (abertura, desenvolvimento causal, fechamento com o estado da fase). Os
ajustes evitam que a própria verificação acuse, como erro, o que o prompt pede.

## Alternativas consideradas
- **Manter listas de tópicos para vários pedidos:** descartada. A conferência de citação é por parágrafo, e uma lista
  embaralha isso.
- **Tirar o fechamento e as ressalvas:** descartada. São úteis para quem revisa.
- **Desligar a conferência de ordem:** descartada. Ela pegou os 6 retornos no tempo da execução 37.

## Consequências
- Parágrafo que começa com "Ao fim da fase," ou "Ressalvas da fase:" pode citar qualquer peça da fase sem aviso de
  ordem.
- O prompt entra no hash do perfil: a redação das sínteses anteriores deixa de ser reaproveitada na atualização
  (0033).
- Num perfil já ajustado no admin de outro computador, o prompt precisa ser trocado à mão.
