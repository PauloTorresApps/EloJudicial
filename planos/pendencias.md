# O que falta concluir

Situação em 2026-12-18. Ponto de partida para retomar o trabalho em qualquer computador.

Cada item diz **o que é**, **por que importa**, **o que precisa vir de você** e **o que acontece depois**. Os itens
estão agrupados pelo tipo de providência: decisão, material, autorização de gasto e teste no tribunal. A seção F
reúne o que pode ser feito sem você.

---

## Onde paramos

- **Síntese** ([sintese.md](sintese.md)): etapas S0 a S11 prontas. Falta o C4 (item B1). As decisões estão em
  [sintese/docs](../sintese/docs/README.md), até a ADR 0053.
- **Ligação sugere ingerir o que falta** (2026-12-14, ADR 0046): a peça que responde a um documento não ingerido,
  segundo a leitura da IA, e o vínculo achado pela IA para um documento não ingerido viram o aviso
  `citacao_nao_ingerida`, com o botão de ingerir e atualizar. Nasceu da análise do item A6.
- **Ordem dos documentos de cada evento** (2026-12-14, ADR 0048): depois da aprovação do custo, o modelo põe os
  documentos de cada evento com vários documentos na ordem dos atos (data e conteúdo), e a síntese é indexada nessa
  ordem. Nasceu do evento 1 do 5000976-87.2013.8.27.2733 (autos físicos migrados): a decisão 1.7 homologa o
  flagrante 1.8, numerado depois dela, e nunca se ligava a ele. Perfil novo `sintese-ordenar` (Haiku 5.5), já
  criado neste banco; em outra instalação, `criar_perfis_sintese --ordenar <modelo>`. Falta o teste real (item C3).
- **Resultado de cada referência** (2026-12-14, ADR 0049): a leitura diz o que a peça decidiu sobre cada documento
  citado, e "aprecia" é só decidir. Nasceu do falso aviso de pedido pendente da 141.1 do 5000976-87.2013.8.27.2733,
  que homologa o cálculo do evento 129 e só abre vista sobre o pedido do evento 133. Prompt do `sintese-mapear`
  atualizado no banco. As leituras em cache deixaram de valer (esquema versão 3).
- **Página do trecho corrigida** (2026-12-14, ADR 0050): o trecho literal atribuído à página errada tem a página
  corrigida em vez de a leitura ser recusada. A execução 54 do 5000976-87.2013.8.27.2733 falhou por isso na sentença
  1.6 (US$ 0,27 gastos; as outras 60 peças ficaram no cache).
- **Correções da revisão de código** (2026-12-15, ADRs 0051 a 0053): a descrição do evento sigiloso não vai mais ao
  modelo na ordenação; o anexo fica logo depois da peça que o juntou (0051); posição e índice nunca divergem, e um
  erro ao gravar ou reindexar a ordem não derruba mais a execução. Na referência repetida vale a que decide, e
  `indeterminado` na referência volta ao resultado da peça (0052). A página do trecho só é corrigida quando o trecho
  aparece uma vez no texto enviado (0053, substitui em parte a 0050).
- **Olhadinha** ([olhadinha.md](olhadinha.md)): implementada (E1 a E9). Em 2026-12-11 entraram o grupo do MP que
  não é parte, a data e o local da audiência marcada e o "conforme a movimentação do evento N" (ADR 0036).
  "Abrir prazo" fica no pedido de dilação, e outros tribunais seguem adiados (`judicial/0020`).
- **Execução penal** (2026-12-11): fase de cumprimento em trechos pelos marcos (ADR 0037); peça que trata do
  contexto do processo, ou de ato excluído, não vira aviso (ADRs 0038 e 0039).
- **Processo baixado** (2026-12-11): a tela de ingestão marca só o começo e o fim (`judicial/0021`).
- **Documentos citados** (2026-12-11): peça lida que cita "evento N" com documentos não ingeridos gera um aviso
  preciso e o botão para ingeri-los, antes de gerar ou na síntese pronta (ADR 0040, `judicial/0022`).
- **Prompts dos quatro perfis** (`sintese-mapear`, `-vincular`, `-consolidar`, `-narrar`, 2026-12-11): reescritos a
  partir dos propostos pelo responsável (ADRs 0041 a 0044), e temperatura por etapa (ADR 0045; o Haiku 5.5 não
  aceita o parâmetro). Falta conferir com a avaliação dos 8 casos (item C2). As análises em cache deixam
  de valer.
- **Avaliação com casos fictícios**: os 8 casos conferem (ADRs 0034 e 0035). Para rodar de novo:
  `docker compose exec -T web python manage.py avaliar_sintese` (sem custo) ou com `--gerar` (gasta).
- **TPU pelo SGT do CNJ** (2026-12-18, `tpu/docs/0001` e `0002`): a tabela de movimentos e classes vem do SGT,
  com o botão "Atualizar TPU" no admin; a semente garante a tabela mesmo sem acesso ao CNJ.
- **Ofício na marcação automática** (2026-12-18, `judicial/0025`); a lista de tipos marcados saiu da migração para
  `ingestao/dados/tipos_marcados.toml` (`ingestao/0026`).
- **Consolidação das migrações, etapa 1** (2026-12-18, `core/0004`): uma migração consolidada por módulo; sistemas
  e ambientes em `judicial/dados/sistemas.toml` (`judicial/0026`). Etapa 2 feita no mesmo dia (`core/0005`): as
  antigas foram apagadas; o computador do trabalho passa antes pelo commit 0bad045 (ver "Observações").
- **Reabrir o processo com a última seleção ingerida** (2026-12-18, `judicial/0027`): o que foi marcado à mão não
  se perde mais ao reingerir.
- **Testes**: 1095, todos verdes (`docker compose exec -T web python manage.py test`).

---

## A. Precisa de uma decisão sua

### A5. Decisões antigas de infraestrutura (ADR `judicial/docs/0004`)
Ficaram em aberto desde o começo, e nenhuma bloqueia o uso atual:
- uma fila própria para a sincronização dos processos, para não disputar com outras tarefas;
- o servidor web com mais de uma tarefa ao mesmo tempo (gunicorn com threads);
- a ingestão de documentos ceder a vez às telas, quando o tribunal está lento;
- quantas partes mostrar na lista de processos.
- **O que preciso de você:** dizer se algum desses incomoda no uso. O que não incomoda pode ficar como está.
  (Ainda sem resposta.)

---

### A6. Peças indeterminadas do 5000976-87.2013.8.27.2733 (analisadas em 2026-12-14)
- **Conclusão:** só uma das peças é limite do modelo, e trocar o modelo não compensa.
  - 37.1 já vira contexto pela ADR 0039.
  - 38.1 responde à cota 33.1, não ingerida: resolvida pela ADR 0046.
  - 81.1 é a petição de progressão que cita "o cálculo juntado no evento 74". O modelo tinha o que precisava e
    errou. Antes disso, a leitura do MAP veio vazia: `sentenca`, autor MP, sem resumo, sem fatos e sem itens, e a
    conferência aceitou. Por isso o pedido de progressão não entra na síntese.
  - 81.2 é a certidão carcerária anexa à 81.1. Nenhuma regra liga o anexo à peça principal do mesmo evento, e o
    resumo da 81.1 que o modelo recebeu estava vazio.
- **Propostas sem custo, à espera da sua decisão:**
  1. a conferência do MAP recusa extração com resumo vazio, ou sem fatos e sem itens numa peça de várias páginas;
  2. ligar cada anexo do mesmo evento à peça principal ("complementa"), menos os decisórios;
  3. pôr primeiro na lista de candidatos os documentos do evento que a peça cita.
- **O que preciso de você:** dizer quais dessas três implementar.

---

## B. Precisa de material ou de alguém

### B1. Conjunto de avaliação com processos reais (C4)
- **O que é:** de 30 a 50 processos reais anotados por alguém com formação jurídica. Cada anotação diz o que a
  síntese deveria trazer: o que foi decidido, o que vale, o que está pendente. O formato é o mesmo dos casos
  fictícios (LEIA-ME de `sintese/avaliacao/sinteticos/`).
- **Por que importa:** os 8 casos fictícios foram escritos por mim, sem formação jurídica, com textos curtos e
  claros. Só processos reais mostram como a síntese se sai no dia a dia. É o último passo do plano.
- **O que preciso de você:** escolher os processos e quem anota. As anotações ficam em
  `sintese/avaliacao/real/`, fora do git, porque citam processos reais.
- **Depois:** com as anotações, ajustamos os prompts e você fixa os mínimos de qualidade em
  `sintese/avaliacao/limiares.toml`.

### B2. Revisão das tabelas provisórias
Tabelas que montei ou ampliei e que alguém com formação jurídica precisa conferir:
- `sintese/dados/vigencia.toml`: que acontecimento muda a situação de uma decisão (revogada, reformada, suspensa…),
  inclusive as duas regras novas da ADR 0035;
- `sintese/dados/glossario.toml`: os termos jurídicos explicados na Olhadinha;
- os gabaritos dos 8 casos fictícios, sobretudo os dos casos 3, 4 e 5 (se "revogada", "modificada por embargos"
  e "reformada" são mesmo os rótulos certos);
- as anotações dos casos reais da Olhadinha (só existem no outro computador; ver "Observações").
- **O que preciso de você:** a revisão, ou a indicação de quem a faça. Correções podem vir em texto livre.

---

## C. Precisa da sua autorização para gastar com o modelo de IA

### C1. Testar a atualização da síntese com um processo real
- **O que é:** a função "Buscar documentos novos" (ADR 0033) só foi testada com dados simulados. No banco deste
  computador não há um processo que sirva.
- **Como fazer:** escolher um processo com síntese pronta que tenha recebido eventos novos. Na tela da síntese,
  usar "Buscar documentos novos", ingerir e gerar de novo.
- **O que observar:** o aviso "fases reaproveitadas" e o custo, que deve ser bem menor que o da primeira síntese.
- **Custo:** de poucos centavos a alguns décimos de dólar, conforme o processo. O sistema mostra a estimativa
  antes de gastar.
- **Sem custo:** o botão "Só a linha do tempo, sem IA" pode ser testado à vontade.

### C2. Ajustar os prompts de consolidação e de redação
- **O que é:** no caso fictício 5, a síntese diz que a sentença "não foi lida na íntegra", embora tenha sido. Na
  primeira geração, ela também criou uma pendência de "alvará de soltura" para um réu que nunca foi preso.
- **Por que importa:** a síntese não deve apontar lacunas que não existem, nem inventar providências.
- **O que preciso de você:** autorizar o ajuste dos prompts (que ficam nos perfis de IA, no admin) e uma rodada
  de avaliação dos 8 casos para conferir. A última rodada completa custou US$ 0,09.

### C3. Conferir a ordem dos eventos no 5000976-87.2013.8.27.2733 (ADR 0048): feito em 2026-12-14, execução 53
- **Resultado:** evento 1 na ordem 1.8, 1.7, 1.5, 1.2, 1.3, 1.10, 1.4, 1.6, 1.9, 1.11, 1.1. A decisão 1.7 passou a
  apreciar o flagrante 1.8 (pela leitura da própria decisão), e o 1.5 a cumprir o 1.7. A narrativa da fase 1 segue a
  ordem dos atos. Gasto total US$ 0,24; a ordem custou US$ 0,034 (10 chamadas para 7 eventos, com novas tentativas
  de esquema), acima dos US$ 0,023 estimados: a estimativa não conta as novas tentativas.
- **A conferir na tela:** a síntese aguarda a sua revisão. O escore caiu de 55 para 50 por dois avisos
  `ordem_narrativa` a mais. Nenhum é erro da ordem: na fase 1, o primeiro parágrafo cita a denúncia como contexto; na
  fase 2, a narrativa conta em ordem de data atos de eventos diferentes (a denúncia de 2010 do evento 56 depois das
  sentenças do 55), e a ordem entre eventos continua a do tribunal.

---

## D. Precisa de teste no tribunal real (eproc do TJTO)

Itens que funcionam em homologação, mas ainda não foram vistos em produção. Devem ser testados em uso normal,
**sem disparar muitas consultas seguidas**:
- abertura de prazo;
- fila de sincronização dos processos;
- Painel e intimações urgentes;
- nomes sequenciais dos arquivos baixados (ADR `ingestao/0023`);
- marcação do processo baixado (`judicial/0021`): abrir um processo baixado que tenha sentença ou extinção e
  conferir a linha que explica a marcação e os documentos marcados (neste banco não há nenhum assim);
- reingestão sem baixar de novo o que já foi baixado (ADR `ingestao/0025`): ingerir um documento, depois ingerir
  de novo junto com outro, e confirmar que o primeiro aparece pronto na hora.

**O que preciso de você:** usar essas funções no dia a dia e me contar o que estranhar.

---

## E. Limitações conhecidas (sem ação imediata)

- A redação de cada trecho às vezes volta no tempo (aviso `ordem_narrativa`); entra no ajuste de prompts (C2).
- O escore depende de pesos provisórios (cada aviso tira 5 pontos); serão calibrados no C4.
- A estimativa de custo da atualização não desconta o que será reaproveitado: ela sempre mostra um valor maior
  que o real.
- No modo "só a linha do tempo", sem a leitura da IA, despachos e termos de audiência aparecem como decisões
  "vigentes".
- As descrições dos itens da Olhadinha às vezes ficam longas, porque saem como o modelo as escreve.

---

## F. O que posso fazer sem você

- Nada pendente neste momento. A etapa 2 da consolidação das migrações foi feita em 2026-12-18 (`core/docs/0005`).
---

## Observações para retomar em outro computador

- Os casos reais do gabarito da Olhadinha (`sintese/avaliacao/real/*.toml`) e as execuções 206, 210, 211 e 212
  só existem no outro computador: estão fora do git e no banco de lá. Sem eles, `conferir_olhadinha` não acha
  casos.
- Os perfis de IA de lá podem ter o prompt ajustado no admin: acrescentar ao `sintese-vincular` as duas regras
  novas de "contexto" (ADRs 0038 e 0039), trocar os prompts dos quatro perfis pelos novos (ADRs 0041 a
  0044), ajustar as temperaturas (ADR 0045) e pôr no `sintese-vincular` a regra 6, "nao_ingerido" (ADR 0046); os
  textos estão em `sintese/prompts_padrao/`. Neste computador, o perfil já foi
  atualizado em 2026-12-14.
- **Computador do trabalho, antes de qualquer `pull`:** as migrações antigas foram apagadas (`core/docs/0005`).
  Primeiro `git fetch origin && git checkout 0bad045` e `docker compose exec -T web python manage.py migrate`;
  só depois `git checkout main && git pull`, `migrate` de novo, `docker compose restart web worker worker-ia` e, no
  admin, "Atualizar TPU".
- No admin de lá, o perfil `sintese-mapear` deve ter "outros parâmetros" `{"reasoning": {"effort": "high"}}` e
  `max_tokens` 32 000; o `sintese-ordenar` precisa existir (`criar_perfis_sintese --ordenar <modelo>`).
- Mudança nas tabelas `sintese/dados/*.toml` só vale depois de `docker compose restart web worker-ia`.
- Os casos fictícios rodam no usuário `avaliacao-sintese`, que não entra no sistema. Para ler as sínteses:
  `avaliar_sintese --mostrar`.
