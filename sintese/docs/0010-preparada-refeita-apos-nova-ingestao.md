# 0010. Execução preparada é refeita quando documentos são ingeridos depois da preparação

- **Status:** Aceita (implementada em 2026-12-09: `sintese/execucao.py`, `ingestao_mudou` e `nova_execucao`;
  `sintese/fonte.py`, `arquivos_ingeridos`; `sintese/views.py`; `templates/sintese/execucao.html`)
- **Data:** 2026-12-09
- **Origem:** no processo 0007405-10.2026.8.27.2731, a síntese foi iniciada (execução preparada às 17:27) com a
  decisão do evento 10.1 ainda não ingerida. O responsável pelo projeto a ingeriu pelo link "Ingerir no
  processo" (17:28 e 17:35), voltou a gerar a síntese, e a tela continuou dizendo "Evento 10.1:
  decisão/despacho não ingerido", com estimativa de US$ 0,0000 e 0 trechos.

## Contexto

A preparação (`fluxo.preparar`) tira um retrato dos documentos: quais estão ingeridos, os alertas, as unidades
de análise e a estimativa de custo. A execução fica PREPARADA esperando a aprovação do custo, e o botão "Gerar
síntese" devolvia essa mesma execução ("já em andamento"). O retrato não acompanhava a ingestão feita
depois, e a própria tela mandava ingerir sem ter como considerar o que foi ingerido.

## Decisão

- Uma execução PREPARADA está desatualizada quando o arquivo que a síntese usaria agora para algum documento
  do retrato difere do que foi gravado na preparação (documento ingerido pela primeira vez ou reingerido). A
  comparação usa o mesmo critério de escolha de arquivo de `fonte.ler`.
- Ao gerar a síntese, a execução PREPARADA desatualizada passa a DESCARTADA (motivo "documentos ingeridos
  depois da preparação; preparada de novo") e uma nova é criada e preparada.
- Na tela de uma execução PREPARADA desatualizada, o aviso "Decisões não ingeridas" dá lugar a "Há documentos
  ingeridos depois desta preparação", com o botão "Preparar de novo".

Só a PREPARADA é refeita: nela nada foi gasto com o modelo de IA. Depois da aprovação, a execução segue com o
retrato que o dono aprovou.

## Alternativas consideradas

- **Atualizar o retrato da mesma execução:** os registros do retrato (documentos, unidades, alertas) são
  gravados uma vez por execução; refazê-los no lugar quebraria a rastreabilidade do que foi estimado.
- **Comparar datas (ingestão depois da criação da execução):** acusaria reingestões de documentos fora do
  retrato e dependeria do relógio; comparar os arquivos é exato.
- **Refazer sozinho ao abrir a tela:** um GET mudaria o estado e enfileiraria tarefas; o botão deixa a ação
  explícita, e "Gerar síntese" no processo já refaz.

## Consequências

- A tela da execução preparada faz uma consulta a mais (os arquivos ingeridos do processo).
- O histórico do processo mostra a execução descartada, com o motivo.
- Desde a [0018](0018-documentos-da-ultima-ingestao.md), a comparação também percebe documento acrescentado ou
  desmarcado na última ingestão, não só reingerido.
