# Fluxo da síntese do processo

Como o EloJudicial transforma os documentos ingeridos de um processo numa síntese cronológica, com
citações, pronta para a revisão do dono: do clique em "Gerar síntese" até a decisão de confirmar,
editar, rejeitar ou descartar. As decisões por trás de cada etapa estão nos ADRs deste diretório (ver
o [índice](README.md)); o plano, com as regras R1–R15, está em [planos/sintese.md](../../planos/sintese.md).

Situação em 2026-12-14 (conferida contra o código; junção das faixas, atualização, modo degradado e ordem dos documentos de cada evento incluídos). Os diagramas usam [Mermaid](https://mermaid.js.org/),
que o GitHub e o VS Code exibem direto no Markdown.

> **Duas paradas para o usuário, não uma.** O fluxo não corre direto da solicitação até a revisão
> final: antes de qualquer chamada ao modelo de IA, o usuário escolhe a **perspectiva** e depois
> **aprova a estimativa de custo** (execução PREPARADA). Só então começa a análise por IA, que segue
> sozinha até a síntese ficar **aguardando revisão** (CONSOLIDADA).

## 1. Visão geral

```mermaid
flowchart TD
    U(["Usuário: Gerar síntese<br/>tela do processo ou do lote"]) --> P["Escolha da perspectiva<br/>uma parte do processo ou visão neutra"]
    P -->|"POST"| G["tasks.gerar<br/>cria a Execucao, fixa o retrato dos perfis<br/>e o teto de sigilo"]
    G -->|"on_commit · fila ia"| PREP

    subgraph DET1["Preparação · sem LLM"]
        PREP["preparar_execucao"] --> R["Retrato: documentos e eventos<br/>na ordem do tribunal + alertas"]
        R --> F["Fases pela TPU"]
        F --> UN["Unidades de análise<br/>documento ou faixas de páginas"]
        UN --> IX["Índice do processo<br/>estável byte a byte"]
    end

    IX --> BLQ{"Sentença ou acórdão<br/>indisponível?"}
    BLQ -->|"sim"| FALHOU(["FALHOU"])
    BLQ -->|"não"| GATE1{{"PREPARADA<br/>usuário vê estimativa de custo<br/>e decisões não ingeridas"}}
    GATE1 -->|"aprova"| ORD
    ORD["Ordem dos documentos de cada evento · LLM<br/>1 tarefa por evento com vários documentos<br/>reindexa: posição e índice"] --> MAP
    GATE1 -->|"descarta"| DESC(["DESCARTADA"])
    GATE1 -->|"só a linha do tempo"| LT["Linha do tempo sem IA<br/>todas as fases"]
    LT --> VER

    subgraph IA1["Análise das peças · MAP · LLM"]
        MAP["1 tarefa por unidade<br/>mapear_unidade · em paralelo"] --> FANIN1["Fan-in: contador no banco"]
    end

    FANIN1 -->|"peça essencial sem análise"| FALHOU
    FANIN1 --> JUN["Junção das faixas<br/>uma extração por documento"]
    JUN --> VIN

    subgraph LIG["Ligação entre as peças"]
        VIN["Camadas 1–3 · regras<br/>estrutural, extração, processual"] --> RES["Camada 4 · LLM<br/>só peças sem vínculo"]
        RES --> FANIN2["Fan-in: contador no banco"]
    end

    FANIN2 --> CONS

    subgraph RED["Redação das fases · REDUCE · LLM"]
        CONS["Fase 1, 2, ... N em sequência"] --> DELTA["sintese-consolidar<br/>delta do estado"]
        DELTA --> APL["Código confere e aplica o delta"]
        APL --> NAR["sintese-narrar<br/>narrativa com citações"]
        NAR -->|"próxima fase"| CONS
    end

    DELTA -->|"delta inválido ou IA indisponível"| LT2["Linha do tempo sem IA<br/>desta fase em diante"]
    LT2 --> VER
    NAR -->|"última fase"| VER["Verificação · regras + escore<br/>sem LLM"]
    VER --> MON["Montagem por template<br/>versão 1 em Markdown"]
    MON --> GATE2{{"CONSOLIDADA<br/>aguardando a revisão do dono"}}
    GATE2 -->|"confirmar"| CONF(["CONFIRMADA<br/>PDF e Markdown para baixar"])
    GATE2 -->|"editar"| ED["Nova versão"] --> GATE2
    GATE2 -->|"rejeitar com comentário"| REJ(["REJEITADA"])
    GATE2 -->|"descartar"| DESC
```

Princípio que atravessa todo o fluxo (regra R1, [0001](0001-pipeline-da-sintese.md)): **o que é
determinístico não passa pela LLM**. A IA só faz quatro coisas: ordenar os documentos dentro de cada evento
([0048](0048-ordem-dos-documentos-do-evento-pelo-modelo.md)), extrair informação de cada peça, decidir vínculos que
as regras não resolveram e redigir (delta do estado e narrativa). A ordem dos eventos, a identidade, as fases, a
vigência, o estado, a verificação e a montagem são código.

## 2. Estados da execução

Cada execução (`sintese.models.Execucao`) guarda o estado no PostgreSQL. Toda mudança passa por
`execucao._transicionar`, que grava uma `TransicaoExecucao` (de, para, motivo, autor); uma restrição
de unicidade impede que duas tarefas concorrentes avancem a mesma execução duas vezes
([0002](0002-fan-in-por-contador-no-banco.md)).

```mermaid
stateDiagram-v2
    [*] --> PREPARANDO: Gerar síntese com perspectiva
    PREPARANDO --> PREPARADA: retrato, fases, unidades e índice prontos
    PREPARANDO --> FALHOU: peça essencial indisponível ou erro
    PREPARADA --> ORDENANDO: dono aprova a estimativa de custo
    PREPARADA --> MAPEANDO: aprovada, sem evento com vários documentos
    ORDENANDO --> MAPEANDO: último evento ordenado; reindexada
    PREPARADA --> DESCARTADA: dono descarta, nova ingestão ou outra perspectiva
    PREPARADA --> CONSOLIDANDO: dono escolhe só a linha do tempo, sem IA
    MAPEANDO --> MAPEADA: última unidade registrada
    MAPEANDO --> FALHOU: peça essencial sem análise ou nenhuma analisada
    MAPEADA --> VINCULANDO: camadas 1 a 3 gravadas
    VINCULANDO --> VINCULADA: última peça da camada 4
    VINCULADA --> CONSOLIDANDO
    CONSOLIDANDO --> CONSOLIDANDO: próxima fase
    CONSOLIDANDO --> CONSOLIDADA: verificação e montagem da versão 1
    CONSOLIDANDO --> CONSOLIDADA: fase falhou, linha do tempo dali em diante
    CONSOLIDANDO --> FALHOU: erro ao montar a linha do tempo
    CONSOLIDADA --> CONSOLIDADA: editar cria nova versão
    CONSOLIDADA --> CONFIRMADA: confirmar
    CONSOLIDADA --> REJEITADA: rejeitar com comentário
    CONSOLIDADA --> DESCARTADA: descartar
    PREPARANDO --> FALHOU: 30 min sem andamento
    MAPEANDO --> FALHOU: 30 min sem andamento
    VINCULANDO --> FALHOU: 30 min sem andamento
    CONSOLIDANDO --> FALHOU: 30 min sem andamento
    CONFIRMADA --> [*]
    REJEITADA --> [*]
    DESCARTADA --> [*]
    FALHOU --> [*]
```

O usuário pode descartar qualquer execução não encerrada. Execução em andamento sem nenhum registro
novo há 30 minutos (worker reiniciado, tarefa perdida) vira FALHOU quando a tela é aberta ou quando
se gera de novo (`execucao.interromper_se_parada`); a PREPARADA não, porque espera o dono.

## 3. Etapa a etapa

### 3.1 Solicitação e perspectiva — `views.gerar`, `perspectiva.py`, `tasks.gerar`

1. "Gerar síntese" abre a tela de **perspectiva**: os polos do processo, com o nome que o tribunal dá
   (AUTOR, RÉU, INVESTIGADO…) e as partes de cada um, ou "Nenhum polo: visão neutra"
   ([0012](0012-perspectiva-escolhida-pelo-usuario.md), [0015](0015-perspectiva-pelo-polo-e-riscos-por-regras.md)).
   A perspectiva é o polo, qualquer que seja o número de partes e de representantes nele.
2. `execucao.nova_execucao` confere se o módulo está ligado e se há fila real (R15: sem Redis da
   fila, a requisição ficaria presa esperando a LLM) e se o processo é do usuário. Se já houver
   execução em andamento, ela é devolvida; uma PREPARADA desatualizada (documentos ingeridos depois,
   [0010](0010-preparada-refeita-apos-nova-ingestao.md)) ou com outra perspectiva é descartada e refeita.
3. `llm.fixar_perfis` grava na execução o **retrato** (cópia congelada) da configuração dos quatro
   perfis do OpenRouter (`sintese-mapear`, `sintese-vincular`, `sintese-consolidar`,
   `sintese-narrar`) e calcula o **teto de sigilo** da execução: 2 se todos os perfis tiverem ZDR e
   negação de coleta de dados; senão 0 ([0007](0007-teto-de-sigilo-com-zdr.md), [0008](0008-llm-pelo-openrouter-com-perfis-por-etapa.md)).
4. `preparar_execucao` entra na fila `ia` em `transaction.on_commit`, com só o id na mensagem (R5).

### 3.2 Preparação (sem LLM) — `fonte.py`, `ordem.py`, `fases.py`, `unidades.py`, `indice.py`

| Passo | Módulo | O que faz |
|---|---|---|
| Fonte | `fonte.ler` | Único ponto que lê `judicial` e `ingestao`. Traz movimentos e documentos na ordem das telas e, para cada documento da última ingestão terminada do usuário, o arquivo ingerido mais recente com texto, de qualquer ingestão ([0018](0018-documentos-da-ultima-ingestao.md)). Das partes, só nome e polo. |
| Retrato | `ordem.montar_retrato` | Um `DocumentoAnalisado` por documento (ingerido ou não) e um `MovimentoAnalisado` por evento. Identidade pelo `id_documento`, número exibido pelo número oficial do evento ([0005](0005-identidade-e-numero-do-evento.md)). Alertas de numeração, integridade, sigilo e cobertura (`decisao_nao_ingerida`, [0004](0004-escopo-ingeridos-mais-metadados.md)). |
| Fases | `fases.montar_fases` | Divide o processo em fases (investigação, cautelar, postulação, instrução, julgamento, recursal, cumprimento, encerramento) pela **TPU do CNJ**: a fase inicial vem da classe; marcos nos códigos dos movimentos (ou dos ancestrais na árvore TPU) abrem fases novas; reabertura volta à fase inicial. |
| Unidades | `unidades.montar_unidades` | Em que pedaços cada documento vai à LLM. Documento formal (certidão, intimação…) vira unidade `formal`, que não vai ao modelo. Documento até 12 000 tokens estimados: uma unidade. Maior: **faixas de páginas com 1 página de sobreposição**. Cada página vai precedida de `[página N]`; o SHA-256 do texto é gravado. |
| Índice | `indice.montar_indice` | Texto com todos os eventos e documentos, em ordem, com os identificadores `[doc:<id>]`. Vai no começo de **toda** chamada à LLM. É estável byte a byte (sem horário de geração), para o cache de prompt do provedor e o hash da execução. Lista as partes com o código do polo (`- AT · AUTOR: Fulano`); num processo acima do teto, só os polos, sem os nomes. Respeita o sigilo e omite nomes de servidores e magistrados. As partes também ficam gravadas na execução (`Execucao.partes`), e as etapas seguintes usam essas, não as do processo atualizado. |

Se uma **sentença ou acórdão** não virou unidade (não ingerido, acima do teto de sigilo ou sem
texto), a execução vai para FALHOU com o alerta `peca_essencial_indisponivel`: a síntese sem ela
seria enganosa. Senão, PREPARADA.

### 3.3 Primeira parada: aprovação do custo — `llm.estimar_execucao`, `tasks.aprovar`

A tela da execução PREPARADA mostra a **estimativa de custo para mais** (preços do catálogo do
OpenRouter, descontando as unidades que já estão no cache) e as decisões não ingeridas, com atalho
para ingeri-las. A aprovação é sempre exigida (decisão D5) e é a transição PREPARADA → ORDENANDO (ou
PREPARADA → MAPEANDO, se não há evento a ordenar), com o autor gravado. Nada foi gasto com o modelo até aqui.

### 3.3a Ordem dos documentos de cada evento (com LLM) — `tasks.ordenar_evento`, `ordenacao.py`, `ordem.py`

O tribunal numera os documentos de um evento na ordem do envio dos arquivos, que pode não ser a dos atos (na
migração de autos físicos, o auto de prisão em flagrante vem depois da decisão que o homologa). Por isso, antes da
análise das peças ([0048](0048-ordem-dos-documentos-do-evento-pelo-modelo.md)):

1. `execucao.iniciar_ordenacao` conta os eventos com dois ou mais documentos com texto (`ordem.eventos_a_ordenar`),
   põe o contador `eventos_por_ordenar` e enfileira **uma tarefa por evento**.
2. Cada tarefa manda ao perfil `sintese-ordenar` o índice e, de cada documento do evento, o texto inteiro ou o
   começo e o fim (`ordem.bloco_do_evento`). A resposta precisa trazer cada documento uma vez. A mesma ordem já
   avaliada (mesmo dono, conteúdo e retrato do perfil) é reaproveitada sem chamada.
3. O último evento reindexa (`ordem.aplicar_ordens`): troca a posição (`chave_ordem`) dos documentos ordenados entre
   si e as linhas deles no índice, grava o alerta `ordem_do_evento` e passa a MAPEANDO. A numeração do tribunal
   (1.8, 1.7...) não muda. Cada anexo fica logo depois do documento que o juntou
   ([0051](0051-anexo-depois-do-principal-na-ordem-do-evento.md)). O evento que falhou, ou cujas linhas não foram
   achadas no índice, fica na ordem do tribunal, com o aviso `ordem_do_evento_nao_avaliada`; um erro na gravação
   ou na reindexação também, e a execução segue para o MAP. A descrição do evento acima do teto de sigilo vai ao
   modelo como "evento sigiloso", como no índice.

Execução sem o perfil (replay de uma anterior à 0048) e processo sem evento com vários documentos vão direto ao MAP.

### 3.4 Análise das peças (MAP, com LLM) — `tasks.mapear_unidade`, `mapeamento.py`, `llm.py`

`execucao.iniciar_mapeamento` põe o contador `unidades_restantes` no número de unidades e enfileira
**uma tarefa por unidade**, que os workers processam em paralelo (fan-out).

```mermaid
sequenceDiagram
    autonumber
    participant T as mapear_unidade (Celery)
    participant M as mapeamento.mapear
    participant C as Cache de extrações
    participant L as llm.chamar
    participant OR as OpenRouter
    participant DB as PostgreSQL

    T->>M: unidade (marca "processando" no cache da tela)
    alt unidade formal
        M-->>T: DISPENSADA
    end
    M->>C: dono + SHA-256 da unidade + hash do retrato do perfil + versão do esquema
    alt já extraída antes
        C-->>M: extração
        M-->>T: REAPROVEITADA
    end
    M->>M: confere o SHA-256 do texto (arquivo reprocessado = falha)
    M->>L: índice + texto da peça, esquema ExtracaoPeca
    L->>L: filtro de sigilo (falha fechada)
    L->>L: minimização: CPF, CNPJ, CEP, e-mail, telefone, endereço, filiação viram marcadores
    L->>L: orçamento da execução e do usuário no mês
    L->>OR: prompt do perfil + mensagens + response_format (JSON Schema estrito)
    OR-->>L: JSON
    L->>L: revalida contra o dataclass e valida a semântica
    alt fora do esquema ou validação falhou
        L->>OR: até 2 novas tentativas, mostrando o erro ao modelo
    end
    alt esgotou as tentativas
        M->>L: perfil opcional sintese-mapear-reforco (outro modelo)
    end
    L-->>M: Resultado validado
    M->>C: grava a extração válida
    M-->>T: EXTRAIDA (ou FALHOU, BLOQUEADA)
    T->>DB: registrar_mapeamento: grava o desfecho e decrementa o contador (select_for_update)
    DB-->>T: contador = 0? conclui o MAP e encadeia a vinculação
```

**O que o modelo devolve** (`esquemas.ExtracaoPeca`): tipo de ato, autor, resultado, resumo, fatos,
itens (pedidos, determinações, prazos, obrigações), referências a outros documentos e incertezas,
com **trechos literais** e a página de cada um.

**Validação semântica** (`mapeamento.validador`): as referências precisam existir no índice e ser
anteriores à peça ou anexos dela no mesmo evento ([0019](0019-referencia-a-anexo-do-mesmo-evento.md)); os
trechos precisam ser **cópia literal** do texto enviado, na página indicada (aceitando a frase que atravessa a
virada de página, sem a numeração impressa), comparados pelas letras e números, sem contar espaços,
pontuação e hífens ([0020](0020-citacao-literal-por-letras-e-numeros.md)). É a defesa contra
alucinação: o que o modelo afirma precisa estar ancorado no texto. A leitura vazia (sem resumo; ou sem fatos e sem
itens numa peça de várias páginas lida inteira) é pedida de novo uma vez; se o modelo insistir, fica com a ressalva
nas incertezas, e a verificação grava o alerta `leitura_vazia` ([0056](0056-leitura-vazia-lida-de-novo.md)).

**Erros:** limite de requisições, 5xx ou queda de conexão (`ErroTransitorio`) fazem a tarefa voltar
à fila com espera crescente (30 s, 60 s, 120 s); erro definitivo vira desfecho FALHOU. Toda unidade
termina com um desfecho gravado, para o contador chegar a zero.

**Conclusão do MAP** (`execucao.concluir_mapeamento`): sentença ou acórdão sem análise derruba a
execução; as demais peças sem análise viram o alerta `peca_nao_analisada` e a execução segue. Se
nenhuma peça analisável foi analisada, também falha.

**Documento dividido em faixas** ([0013](0013-juncao-das-faixas-de-um-documento.md)): antes da
vinculação, `juncao.juntar` faz das extrações das faixas uma só extração do documento, que é a que as
etapas seguintes leem. Tipo de ato e autor vêm da primeira faixa que os identifica; o resultado, da última
faixa que decide algo; fatos e itens da página repetida entre faixas contam uma vez; na referência repetida ao
mesmo documento, vale a que decide ([0052](0052-referencia-que-decide-prevalece.md)); o resumo junta os de
todas as faixas. Faixas que decidem de modo diferente, ou a última indeterminada depois de outra que
decidiu, geram o alerta `resultado_divergente_entre_trechos`; no segundo caso o resultado fica
indeterminado.

### 3.5 Ligação entre as peças — `vinculos.py`, `residuo.py`, `vigencia.py`

Liga cada peça àquela a que se refere (o recurso à decisão recorrida, o despacho à petição), em
quatro camadas; uma camada mais confiável nunca é desfeita pelas de baixo:

| Camada | Fonte | LLM? |
|---|---|---|
| 1. Estrutural | "Refer. ao Evento N" dos complementos do eproc, atravessando intimações sem documento (até 3 saltos); o anexo "complementa" a peça que o juntou ([0057](0057-anexo-complementa-a-peca.md)) | não |
| 2. Extração | As referências que o MAP achou no texto (dão o tipo da relação: recorre, aprecia, cumpre…) | não (usa a saída do MAP) |
| 3. Regras processuais | `dados/regras_vinculo.toml`: só propõem; confirmam a camada 1–2 ou viram candidatos | não |
| 4. Resíduo | Perfil `sintese-vincular`: recebe o índice, o começo da peça e até 8 candidatos, primeiro os dos eventos que a peça cita ([0058](0058-candidatos-do-evento-citado-primeiro.md); os não ingeridos marcados); escolhe um, responde `sem_vinculo`, `contexto`, `nao_ingerido` ou `indeterminado` | sim |

A camada 4 roda uma tarefa por peça pendente (`vincular_peca`), com o mesmo fan-in por contador
(`pecas_por_vincular`). A resposta é conferida: o documento precisa estar entre os candidatos e o
trecho precisa ser literal. `indeterminado` vira o alerta `vinculo_indeterminado`; a vinculação
nunca derruba a execução. `nao_ingerido` (a peça responde provavelmente a um candidato não ingerido) e os
vínculos achados pela IA para documentos não ingeridos viram o alerta `citacao_nao_ingerida`, com a sugestão de
ingeri-los na síntese pronta ([0046](0046-ligacao-sugere-ingerir-documento-nao-ingerido.md)).

**Vigência das decisões** (`vigencia.py`, [0021](0021-vigencia-ampliada-e-situacao-do-processo.md)),
calculada a cada fase da redação e gravada (`StatusDecisao`) no fim dela, por três fontes, nesta ordem de
confiança: (1) os **movimentos do tribunal**, pelo código TPU exato (`dados/vigencia.toml`): revogação,
reconsideração, anulação, efeito suspensivo, embargos acolhidos, aplicados à decisão do "Refer. ao Evento"; e a
**situação do processo** (em andamento, suspenso, extinto, transitado em julgado, arquivado); (2) os **efeitos
lidos pela consolidação** (cassada, substituída…), conferidos pelo código; (3) os **recursos**: decisão
recorrida fica com recurso pendente; o julgamento a deixa reformada, parcialmente reformada ou mantida.
Fontes que discordam sobre a mesma decisão no mesmo evento geram `vigencia_conflitante`; vale a mais confiável.

### 3.6 Redação das fases (REDUCE, com LLM) — `tasks.consolidar_fase`, `consolidacao.py`, `estado.py`

As fases vão **uma de cada vez**, em ordem, porque o estado ao fim de uma é a base da seguinte
(cada fase encadeia a próxima em `on_commit`). Para cada fase:

```mermaid
flowchart LR
    A["Estado ao fim<br/>da fase anterior"] --> CTX
    B["Extrações do MAP<br/>das peças da fase"] --> CTX
    V["Vínculos e vigência<br/>+ resumos das peças<br/>anteriores ligadas"] --> CTX
    CTX["Contexto da fase<br/>sem o texto bruto"] --> C1["sintese-consolidar<br/>DeltaFase"]
    C1 --> CHK{"estado.problemas<br/>chave nova, situação válida,<br/>documento existe e não é posterior"}
    CHK -->|"ok"| APL["estado.aplicar<br/>EstadoFase"]
    CHK -->|"inválido após tentativas"| X(["FALHOU"])
    APL --> C2["sintese-narrar<br/>+ instrução da perspectiva"]
    C2 --> CIT{"Cada parágrafo cita<br/>doc existente e não posterior?"}
    CIT -->|"sim"| N["NarrativaFase"]
    CIT -->|"não"| AUT["Narrativa automática:<br/>lista das peças<br/>+ alerta narrativa_automatica"]
```

- **Estado** com cinco listas: pedidos, determinações, medidas, obrigações ou condenações e questões
  em aberto. Cada item tem chave estável, situação válida para a categoria, documentos e histórico
  por fase. Desde a versão 2 do esquema (`VERSAO_CONSOLIDACAO`, gravada no estado), cada item novo traz
  também os **polos** a que se refere (códigos da lista de partes do índice, ou `todos_os_polos`, `juizo`,
  `serventia`, `ministerio_publico`, `nao_parte`, `nao_identificado`), e o delta traz os **efeitos** de atos da fase sobre
  decisões anteriores (revogada, reconsiderada, anulada, cassada, suspensa, modificada por embargos,
  substituída, restabelecida). O código confere os dois: polo que não existe no processo, decisão que não é
  ato decisório ou não é anterior, ou peça que não é da fase nem do juízo voltam ao modelo
  ([0016](0016-decisoes-da-olhadinha.md)). **A LLM devolve só o delta** (itens novos e mudanças); quem confere e aplica é o código.
  A vigência (seção 3.5) é recalculada ao fim de cada fase, com os efeitos já aplicados, e vai no estado
  junto com a situação do processo.
- **Narrativa** em ordem cronológica, cada afirmação com `[doc:<id>]`. A perspectiva escolhida muda
  só o destaque (o que a parte precisa saber), nunca os fatos, a ordem ou as citações.
- Fase sem peça analisada não chama a LLM: repete o estado e lista as peças.

### 3.5.1 Atualização: recompor a partir da fase afetada — `recomposicao.py` ([0033](0033-atualizacao-recompondo-da-fase-afetada.md))

Na síntese pronta, "Buscar documentos novos" abre a tela do processo com os documentos que a síntese já considera e
os dos eventos novos marcados (os já baixados não vão de novo ao tribunal). Ingeridos, o dono gera de novo. A nova
execução compara o que entra em cada etapa com a última síntese pronta da mesma perspectiva (a base): a ligação pela
IA de uma peça igual (texto, análise, candidatos e perfil) é copiada, e as fases do começo até a primeira que mudou
(eventos, documentos, análises e vínculos iguais, mesmos perfis de redação) são copiadas sem chamar o modelo. O
resto segue o fluxo normal. Alerta `fases_reaproveitadas`.

### 3.6.1 Modo degradado: a linha do tempo sem IA — `linha_do_tempo.py`, `execucao.concluir_sem_ia` ([0031](0031-modo-degradado-linha-do-tempo.md))

Entra de dois jeitos: **por escolha** do dono na execução PREPARADA ("Só a linha do tempo, sem IA", sem custo;
PREPARADA → CONSOLIDANDO sem análise nem ligação pela IA) ou **como reserva**, quando a redação de uma fase falha
(delta inválido, IA indisponível, orçamento, tempo): em vez de FALHOU, daquela fase em diante. A tarefa
`montar_linha_do_tempo` grava, para cada fase que falta, o estado só com a vigência pelos movimentos e recursos
(`EstadoFase` `sem_ia`) e a linha do tempo (cada evento com a data, a descrição e os documentos citados;
`NarrativaFase` `linha_do_tempo`), e segue para a verificação e a montagem como a consolidação. O texto e a
Olhadinha avisam que as peças não foram lidas, e a "Situação atual" não lista os itens do estado
(`Execucao.sem_ia_desde_fase`). Alerta `modo_degradado`: informação na escolha, erro na reserva.

### 3.7 Verificação, montagem e segunda parada — `verificacao.py`, `montagem.py`, `execucao.decidir`

Depois da última fase, `concluir_consolidacao`:

1. **Verifica** (sem LLM) a saída da IA contra os dados estruturados: `citacao_inexistente`,
   `citacao_natureza_incompativel`, `contradicao_resultado`, `omissao_ato_decisorio`,
   `vigencia_incorreta`, `vigencia_conflitante`, `efeito_sem_amparo`, `ordem_narrativa`,
   `insumo_baixa_qualidade` e, dos polos e da Olhadinha, `polo_nao_identificado`, `polo_incompativel`,
   `prazo_sem_fonte`, `pendencia_com_decisao_posterior`, `riscos_diferentes_entre_polos` e
   `olhadinha_sem_citacao` ([0026](0026-verificacao-da-olhadinha-e-escore-v4.md)). Antes, grava a vigência final
   das decisões e copia para a execução as intimações pendentes do dono no processo, ligadas ao polo e com a hora
   da última consulta ao tribunal ([0022](0022-intimacoes-pendentes-na-execucao.md)); elas não vão ao modelo nem
   ao texto editável.
   Na tela e nos arquivos baixados, a **Olhadinha** vai acima do texto: gerada a cada exibição, sem IA, dos dados
   da execução ([0023](0023-quadro-da-olhadinha.md)), com o que o polo precisa fazer e os pontos de atenção pelo
   polo da perspectiva ou, na visão neutra, por polo ([0024](0024-perguntas-5-e-6-e-recorte-pelo-polo.md)), em
   linguagem simples e com os "Termos usados" ([0025](0025-linguagem-simples-e-glossario-da-olhadinha.md)). **Escore** (versão 4) = 100 − 20 por erro
   − 5 por aviso (mínimo 0; `decisao_nao_ingerida` não pesa).
2. **Monta** a versão 1 pelo template `templates/sintese/sintese.md`: situação atual (do estado
   final), histórico por fase (das narrativas), alertas e a linha da perspectiva. Para o usuário,
   cada `[doc:<id>]` vira "[evento 8.1, 0008_001_DECDESPA1]", com link para o texto extraído.
3. Passa a **CONSOLIDADA: aguardando a sua revisão**.

O dono então decide (`DecisaoGate`, imutável, [0003](0003-confirmacao-como-estado-persistido.md)):
**confirmar**, **editar** (cria nova versão e continua aguardando), **rejeitar** (comentário
obrigatório) ou **descartar**. A decisão vale para a versão que o usuário viu: se outra versão entrou
no meio, é recusada (controle otimista). Confirmada, a síntese fica disponível em PDF e Markdown
([0011](0011-documento-da-sintese-confirmada.md)) e pela porta única `execucao.sintese_confirmada`.
A confirmação automática nunca é ligada (R10).

## 4. Técnicas utilizadas

| Técnica | Onde | Para quê |
|---|---|---|
| **Map-reduce** sobre as peças | MAP por unidade, REDUCE por fase | Processos com centenas de peças não cabem num contexto; cada peça é analisada isolada e o resultado é consolidado |
| **Separação determinístico × LLM** (R1) | Teste de arquitetura garante que as etapas determinísticas não importam a camada de LLM | Ordem, identidade e regras jurídicas não dependem do modelo |
| **Segmentação por faixas de páginas com sobreposição** | `unidades.faixas` | Documento longo sem cortar trecho na fronteira |
| **Junção das faixas** | `juncao.juntar` | Uma extração por documento: sem repetir a página sobreposta, resultado do dispositivo, alerta de divergência |
| **Índice do processo como âncora** | `indice.py`, no começo de toda chamada | O modelo cita por `[doc:<id>]`; prefixo estável aproveita o cache de prompt do provedor |
| **Saída estruturada** (JSON Schema estrito + revalidação local) | `esquemas.py`, `llm.chamar` | O esquema fica no código, não no prompt editável; sem Pydantic |
| **Nova tentativa com o erro mostrado ao modelo** | `llm.chamar` (até 2) | Autocorreção de respostas fora do esquema |
| **Escalonamento de modelo** | perfil `sintese-mapear-reforco` | Outro modelo quando o principal esgota as tentativas |
| **Ancoragem por citação literal** (grounding) | validadores do MAP e do resíduo | Trecho tem de existir no texto (pelas letras e números), na página indicada; referência tem de existir e ser anterior ou anexo do mesmo evento |
| **Delta de estado aplicado pelo código** | `consolidacao` + `estado` | A LLM propõe, o código confere e aplica: o estado nunca é reescrito livremente |
| **Fallback sem LLM** | `narrativa_automatica` | Narrativa inválida não derruba a síntese: vira lista das peças com alerta |
| **Recomposição na atualização** | `recomposicao.py` ([0033](0033-atualizacao-recompondo-da-fase-afetada.md)) | Documentos novos não pagam de novo a ligação e a redação do que não mudou: compara a assinatura de cada fase com a última síntese pronta |
| **Modo degradado** | `linha_do_tempo.py`, `montar_linha_do_tempo` ([0031](0031-modo-degradado-linha-do-tempo.md)) | Sem IA (por escolha, sem custo, ou quando a redação falha), a síntese vira a linha do tempo dos eventos, em vez de falhar |
| **Vinculação em camadas** | `vinculos.py` → `residuo.py` | Regras primeiro; a LLM só decide entre poucos candidatos, e pode dizer "indeterminado" |
| **Fases pela TPU do CNJ** | `fases.py`, módulo `tpu` ([0055](0055-arvore-da-tpu-pelo-modulo-tpu.md)) | Divisão do processo por tabela oficial, não por interpretação do modelo |
| **Verificação por regras + escore** | `verificacao.py` | Confere citações, situações, vigência e ordem da saída da IA |
| **Human-in-the-loop em dois portões** | PREPARADA e CONSOLIDADA | Custo aprovado antes de gastar; nada vale sem confirmação do dono |
| **Cache das extrações** | dono + SHA-256 + hash do retrato do perfil + versão do esquema ([0006](0006-cache-por-usuario-e-retrato-do-perfil.md)) | Gerar de novo não paga de novo as peças que não mudaram |
| **Retrato congelado dos perfis** | `llm.fixar_perfis` | Editar um prompt no meio não muda uma execução em curso |
| **Sigilo com falha fechada + ZDR** | `llm.verificar_sigilo` | Documento sem nível ou acima do teto nunca sai |
| **Minimização de dados pessoais** | `minimizacao.py` | CPF, CNPJ, CEP, e-mail, telefone, endereço e filiação viram marcadores antes do provedor |
| **Orçamento** | `llm.verificar_orcamento` (US$ 1,00 por execução, US$ 20,00 por usuário no mês, por padrão) | Teto de custo checado antes de cada chamada |
| **Fan-in por contador no banco** | `unidades_restantes`, `pecas_por_vincular` com `select_for_update` ([0002](0002-fan-in-por-contador-no-banco.md)) | Sem `chord` nem backend de resultados do Celery |
| **Tarefas idempotentes, mensagens só com ids** | `tasks.py` (acks tardios) | A mesma mensagem entregue duas vezes não conta duas vezes |
| **Enfileiramento em `on_commit`** | todas as transições | A tarefa nunca lê um estado que ainda não foi gravado |
| **Retentativa com espera exponencial** | erros transitórios do provedor | 429, 5xx e timeout não derrubam a análise |
| **Acompanhamento ao vivo** | `progresso.py`, htmx a cada 3 s ([0009](0009-acompanhamento-visual-das-etapas.md)) | Peça em processamento marcada no cache; o resto vem do banco |

## 5. Onde está cada coisa

| Etapa | Tarefa Celery (fila `ia`) | Lógica | Perfil de IA |
|---|---|---|---|
| Solicitação | — (`views.gerar`) | `tasks.gerar`, `execucao.nova_execucao`, `perspectiva.py` | — |
| Preparação | `sintese.preparar_execucao` | `execucao.preparar`, `fonte`, `ordem`, `fases`, `unidades`, `indice` | — |
| Aprovação do custo | — (`views.aprovar`) | `tasks.aprovar`, `llm.estimar_execucao` | — |
| Análise das peças | `sintese.mapear_unidade` | `mapeamento.py`, `llm.py`, `minimizacao.py` | `sintese-mapear` (+ `sintese-mapear-reforco`) |
| Ligação | `sintese.vincular_execucao`, `sintese.vincular_peca` | `vinculos.py`, `residuo.py`, `vigencia.py` | `sintese-vincular` |
| Redação das fases | `sintese.consolidar_execucao`, `sintese.consolidar_fase` | `consolidacao.py`, `estado.py` | `sintese-consolidar`, `sintese-narrar` |
| Verificação e montagem | (dentro da última `consolidar_fase`) | `verificacao.py`, `montagem.py` | — |
| Revisão do dono | — (`views.decidir`) | `execucao.decidir` | — |
| Documento confirmado | — (`views.baixar`) | `documento.py` | — |

Os prompts iniciais dos perfis estão em `prompts_padrao/` (só a semente: os prompts vivos ficam nos
perfis do `openrouter`, editáveis no admin). As tabelas das regras estão em `dados/`.
