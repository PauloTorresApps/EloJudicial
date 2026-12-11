# Plano — "Olhadinha" no topo da síntese

Situação: **implementado** (2026-12-10, [0030](../sintese/docs/0030-gabarito-com-casos-reais-e-de-exemplo.md)), revisto em 2026-12-10 com as decisões do responsável
([0014](../sintese/docs/0014-perspectiva-como-ponto-de-vista.md),
[0015](../sintese/docs/0015-perspectiva-pelo-polo-e-riscos-por-regras.md),
[0016](../sintese/docs/0016-decisoes-da-olhadinha.md)). Etapas E1 a E9 implementadas, a E2 medida (2026-12-10,
seção 9.1), a E3 a E8 conferidas a seco (seções 9.2 a 9.7) e a E9 medida em três casos reais, com os demais por
casos de exemplo (9.8).

A Olhadinha é um quadro lido em cerca de 30 segundos, no topo da síntese, que responde a seis perguntas:

1. Em que pé está o processo? (fase atual e último ato relevante)
2. O que já foi decidido e continua valendo?
3. O que está pendente?
4. O que mudou por último?
5. O polo interessado precisa fazer algo?
6. Quais são os riscos para o polo?

O quadro é escrito do **ponto de vista do polo escolhido** na tela que já abre ao pedir a síntese (autor,
réu, terceiro…, qualquer que seja o número de partes e representantes). Na **visão neutra**, mostra o
mesmo para cada polo, sem tomar partido. Os fatos são os mesmos em qualquer ponto de vista.

**Todo o quadro é montado por template, sem chamada nova ao modelo**, a partir do que o pipeline já
produz, das intimações pendentes do usuário e de duas informações novas que a consolidação passa a
devolver: o polo a que cada item se dirige e o efeito de cada ato sobre as decisões anteriores (seção 3).

Base: [fluxo da síntese](../sintese/docs/fluxo-da-sintese.md), ADRs 0001–0016 de `sintese/docs`,
[planos/sintese.md](sintese.md) (R1–R15) e o código do módulo `sintese`, conferido em 2026-12-10.

---

## 1. Decisões tomadas

| # | Pergunta | Decisão | ADR |
|---|---|---|---|
| P1 | Como marcar a quem um item se dirige | **Pelo polo**, com os códigos que o tribunal manda (AT, PA, TC…). O usuário lê sempre o nome do polo dado pelo tribunal (AUTOR, RÉU, INVESTIGADO…), nunca um código. Sem código por parte | 0016 |
| P2 | Usar as intimações pendentes do usuário | **Sim** | 0016 |
| P3 | Linha sem documento para citar | Escrever **"Não foi possível localizar"** | 0016 |
| P4 | Execuções antigas | **Nada**: ficam sem Olhadinha | 0016 |
| P5 | Edição da Olhadinha | **Não editável.** Sempre gerada dos dados; vai na tela e nos arquivos baixados | 0016 |
| P6 | Seletor de perspectiva na tela da síntese | **Não**: vale a perspectiva escolhida na tela que abre ao pedir a síntese | 0016 |
| P7 | O que considerar em "continua valendo" | **Tudo o que puder interferir nos rumos do processo**: revogação, reconsideração, embargos, anulação, cassação, suspensão, desistência, acordo, extinção, trânsito em julgado e recursos | 0016 |
| P8 | Quem revisa o glossário | **O usuário que gera a síntese**, na revisão antes de confirmar | 0016 |
| P9 | Itens por pergunta | **5**, com "e mais N na Situação atual" | 0016 |
| P10 | Como produzir os riscos | **Só por regras**, sem IA; a avaliação pelo modelo fica para depois do C4 | 0015 |
| P11 | Parte ou polo | **Polo** | 0015 |
| P12 | Onde fica a avaliação | **Só na Olhadinha**; a narrativa por fase continua só com os fatos | 0015 |

---

## 2. Divergências entre a documentação e o código

Prevalece o código.

| # | Documentação | Código | Efeito e tratamento |
|---|---|---|---|
| V1 | `planos/sintese.md` §11: "análise por perspectiva" fora do escopo | Implementada (0012), ampliada (0014, 0015) | Atualizar o §11 (E0) |
| V2 | — | O estado guarda `envolvido` como **texto livre** | Substituído para o quadro pelo polo estruturado (3.1); `envolvido` continua na "Situação atual" |
| V3 | `vigencia.py`: revogação e reconsideração "ficam para a S7" | A S7 não as tratou: `StatusDecisao` só conhece recurso | Resolvido pela vigência ampliada (3.2, P7) |
| V4 | Retrato montado na preparação | As **partes** não entram no retrato: a montagem relê o processo no fim | Partes e polos gravados na execução (E1) |
| V5 | — | Editar cria versão sem verificação nova | Deixa de afetar a Olhadinha, que não é editável (P5) |
| V6 | — | O template já tem "Situação atual" | A Olhadinha resume, com os mesmos rótulos, sem repetir redação diferente |
| V7 | `fonte.POLOS` conhece AT, PA, TC, FL, TJ, AD, VI | O tribunal também manda `CI` (1 polo no dev) e `TC` sem descrição (92) | Polo sem descrição usa `POLOS`; código desconhecido aparece como "Outros participantes" (E1) |

---

## 3. O que a consolidação passa a devolver

Ambas as mudanças vão na mesma versão do esquema: **`VERSAO_CONSOLIDACAO` 1 → 2**. A consolidação não tem
cache e o MAP não muda, então **nenhuma análise de peça é paga de novo**.

### 3.1 Polo de cada item (P1)

- O índice passa a listar as partes **com o código do polo** que o tribunal mandou
  (`- AT · AUTOR: Fulano`). Mudar o índice não invalida o cache do MAP.
- `ItemNovo` ganha `polos: list[str]`: códigos de polo **presentes no processo** ou os valores fixos
  `todos_os_polos`, `juizo`, `serventia`, `ministerio_publico` (o MP que não é parte cadastrada),
  `nao_parte` (quem recebe ordem sem ser parte: empresa oficiada, banco, perito, órgão; 9.1),
  `nao_identificado`. No quadro, `nao_parte` aparece como "Terceiro não-parte" e não é risco de polo algum. Para pedido, o polo de quem pediu; para determinação, medida e obrigação, o polo a
  quem se dirige. O significado vai na descrição do esquema, não no prompt do perfil (como na 0012).
- O código confere em `estado.problemas`: código fora da lista volta ao modelo como resposta fora do
  esquema.
- O que se dirige a representantes (advogado, defensoria, "a defesa") conta para o polo da parte
  representada.
- **O usuário nunca vê o código.** O quadro mostra o `polo_descricao` do tribunal (AUTOR, RÉU,
  INVESTIGADO, REQUERENTE, RECLAMADO…) ou, sem descrição, o nome de `POLOS` (Terceiro).

### 3.2 Efeito sobre decisões anteriores (P7)

Hoje uma decisão só muda de situação por recurso. Passa a mudar por tudo o que interfere nos rumos do
processo, por duas fontes, nesta ordem de confiança:

1. **Movimentos do tribunal (TPU), sem IA.** **O código do movimento é a fonte da verdade sobre o tipo
   do movimento** (decisão do responsável, 2026-12-10). Vale o `codigo_tpu` já gravado no retrato: o código
   nacional ou, no eproc, o "código nacional do pai", que no eproc é o código TPU do próprio movimento
   (16 576 de 16 576 movimentos do dev sem código nacional). Tabela nova em `dados/vigencia.toml`:
   **código exato → efeito**, sem herança pela árvore da TPU (ao contrário das fases) e sem olhar o nome do
   movimento. Código fora da tabela não muda nada. Exemplo do dev: "Juntada de certidão - suspensão do
   prazo" (418 movimentos) tem o código 581, de juntada, e não suspende nada. A tabela cobre revogação,
   reconsideração, anulação, suspensão e sobrestamento (cada código: 898, 263, 275, 11012, 11013…),
   desistência, homologação de acordo, extinção, trânsito em julgado (848), recebimento de recurso com
   efeito suspensivo (394), arquivamento e desarquivamento. O efeito vale para a
   decisão citada no "Refer. ao Evento" do movimento (camada estrutural da vinculação) ou, sem
   referência, para o processo todo (suspenso, extinto, transitado, arquivado).
2. **Consolidação.** `DeltaFase` ganha `efeitos: list[Efeito]` com `{decisao: doc, efeito, documentos}`.
   Os efeitos possíveis são `revogada`, `reconsiderada`, `anulada`, `cassada`, `suspensa`,
   `modificada_por_embargos`, `substituida` e `restabelecida`. O código confere que a decisão existe, é
   ato decisório, é anterior e que a peça citada é da fase e do juízo ou tribunal.
3. **Recursos**, como hoje (`vigencia.py`).

Quando as fontes discordam, vale a mais confiável e entra o alerta `vigencia_conflitante`. A situação final
de cada decisão continua em `StatusDecisao`, com novos valores e a origem de cada mudança. A **situação
do processo** (em andamento, suspenso, extinto, transitado em julgado, arquivado) passa a ser calculada e
aparece na pergunta 1.

### 3.3 Custo estimado

Por chamada do `sintese-consolidar` (uma por fase com peças analisadas): cerca de 120 tokens a mais de
entrada (códigos no índice e descrição do esquema) e cerca de 5 tokens por item novo e 20 por efeito na
saída. Para 8 fases, 40 itens e 5 efeitos, dão cerca de **1 300 tokens por execução**, perto de 1% da
consolidação nos limites atuais (16 000 + 4 000 por fase). A tabela TPU e as intimações não custam nada.
Medir pelas `Geracao` antes e depois (critério da E2).

---

## 4. Intimações pendentes do usuário (P2)

- `fonte.py` passa a ler `judicial.AvisoPendente` do **próprio usuário** (R12) para o processo, em aberto.
  É o único ponto que lê `judicial`, então a regra do teste de arquitetura não muda.
- Cada intimação é ligada a um polo pela parte destinatária: primeiro pelo número do documento, depois pelo
  nome normalizado. A ligação é feita só no código, e o número do documento nunca sai do `fonte` nem vai ao
  modelo. Sem ligação, a intimação aparece em "Intimações pendentes em seu nome", fora dos polos.
- **Mostra-se o que o tribunal informou:** tipo de comunicação, prazo e tipo de prazo, data de
  disponibilização e evento. **Nunca a data final do prazo**; para isso existe a abertura de prazo
  ([judicial/0003](../judicial/docs/0003-abertura-de-prazo.md)).
- **Citação:** o documento do evento da intimação; sem documento, "Não foi possível localizar" o documento
  (P3), mantendo a intimação, que é dado do tribunal.
- **Retrato:** as intimações são copiadas para a execução na montagem (campo novo), com a hora da
  consulta ("intimações consultadas em 10/12/2026 14:00"). Assim a Olhadinha gerada para o arquivo baixado
  é sempre a mesma.

---

## 5. As seis perguntas: fonte e regra

Tudo em `sintese/olhadinha.py`, sem LLM (R1, coberto pelo teste de arquitetura). Conteúdo em
`dados/olhadinha.toml`, provisório (R3). Até **5 linhas por pergunta**, com "e mais N na Situação atual"
(P9).

| Pergunta | Fonte | Regra |
|---|---|---|
| **1. Em que pé está** | `Fase` (TPU), situação do processo (3.2), documentos do retrato, último movimento | Fase atual e situação do processo. **Último ato relevante:** o último documento não formal que seja decisório, tenha `tipo_de_ato` em `atos_relevantes` (recurso, inicial, resposta, acordo, alegações finais…) ou seja origem de vínculo `recorre`/`impugna`. Data e ordem do tribunal (R2). Ato não analisado aparece pelos metadados, com o alerta da peça |
| **2. Decidido e valendo** | `StatusDecisao` ampliado (3.2), resultado da extração juntada, itens: pedidos deferidos, medidas vigentes, obrigações em aberto | Decisões não reformadas, revogadas, anuladas, cassadas nem substituídas; suspensas aparecem como "suspensa" |
| **3. Pendente** | Itens do estado final; decisões com recurso pendente | Pedido `pendente`; determinação `pendente`; obrigação `em_aberto` ou `em_cumprimento`; questão `aberta`; decisão com `recurso_pendente`. Primeiro os que têm prazo, depois os mais recentes |
| **4. Mudou por último** | `EstadoFase.delta` da última fase consolidada, efeitos e decisões da fase | Itens novos, mudanças de situação e efeitos sobre decisões da última fase |
| **5. O polo precisa fazer algo** | Itens pendentes com `polos` (3.1); intimações (4) | Determinação, obrigação ou pedido contra o polo, dirigido a ele ou a `todos_os_polos`, mais as intimações ligadas a ele. Prazo como está na peça ou na intimação |
| **6. Riscos para o polo** | Regras da seção 6 | Pontos de atenção, sem IA |

### Regras comuns

- **Citação:** toda linha termina com um `[doc:<id>]`, convertido para "[evento N.S, arquivo]". Sem
  documento para citar: "Não foi possível localizar" (P3).
- **Nunca "não precisa fazer nada".** Sem nada encontrado: "Nenhuma providência localizada nas peças
  analisadas". Se houver alerta de cobertura (`peca_nao_analisada`, `decisao_nao_ingerida`,
  `peca_essencial_indisponivel`, `bloqueado_por_sigilo`, `sigilo_nao_informado`,
  `resultado_divergente_entre_trechos`, `polo_nao_identificado`), aparece junto a caixa "Esta resposta pode
  estar incompleta", com os alertas.
- **Perspectiva** ([0014](../sintese/docs/0014-perspectiva-como-ponto-de-vista.md),
  [0015](../sintese/docs/0015-perspectiva-pelo-polo-e-riscos-por-regras.md)):

| Muda | Não muda |
|---|---|
| A ordem: itens do polo primeiro em cada pergunta | Os fatos: os itens das perguntas 1 a 4 |
| O destaque: "dirigido ao seu polo" | A situação dos itens e das decisões |
| O recorte das perguntas 5 e 6: o polo escolhido ou, na neutra, cada polo | As citações e os alertas |

- **Linguagem e glossário** (P8): rótulos em frase simples (`deferido` → "aceito pelo juiz") e "Termos
  usados" ao fim do quadro, só com os termos que aparecem nele, a partir de `dados/glossario.toml`. O texto
  inicial é escrito por mim, como semente. **Quem revisa é o usuário que gera a síntese**, na revisão antes
  de confirmar: se um termo estiver errado, ele rejeita com comentário e a tabela é corrigida.

---

## 6. Riscos para o polo (pergunta 6), só por regras

Risco é **o que, nas peças analisadas, é desfavorável ao polo ou pode vir a ser**. Não inclui chance de
êxito, estratégia nem recomendação. Título "Pontos de atenção para {polo}", com a nota fixa "apoio à
leitura, não é parecer jurídico". Na visão neutra, aplicado a cada polo e agrupado por polo.

| Regra | Quando |
|---|---|
| `prazo_pendente` | Determinação ou prazo pendente dirigido ao polo ou a todos, ou intimação pendente ligada ao polo |
| `obrigacao_contra` | Obrigação ou condenação em aberto dirigida ao polo |
| `medida_contra` | Medida vigente dirigida ao polo |
| `pedido_negado` | Pedido do polo indeferido ou prejudicado, sem recurso registrado |
| `decisao_favoravel_atacada` | Pedido do polo deferido cuja decisão tem recurso pendente, está suspensa ou foi atacada por embargos |
| `decisao_favoravel_desfeita` | Pedido do polo deferido cuja decisão foi revogada, anulada, cassada ou reformada |
| `pedido_contra_pendente` | Pedido de outro polo contra ele, ainda pendente |
| `processo_suspenso_ou_extinto` | Situação do processo diferente de "em andamento" |
| `lacuna` | Peça essencial não analisada ou decisão não ingerida |

---

## 7. Execuções antigas, edição e arquivos

- **Antigas (P4):** ficam como estão, sem Olhadinha e sem mensagem nova.
- **Não editável (P5):** a Olhadinha **não entra no Markdown editável** da versão (`VersaoSintese`). É
  montada dos dados da execução, que são imutáveis (R4), e posta acima do texto na tela e nos arquivos
  baixados (`documento.py`: PDF e Markdown,
  [0011](../sintese/docs/0011-documento-da-sintese-confirmada.md)). Editar o resto do texto não a altera, e
  a versão confirmada leva sempre a mesma Olhadinha.
- **Perspectiva (P6):** a da execução, escolhida na tela que abre ao pedir a síntese. A tela de escolha
  passa a listar os **polos** (E1).

---

## 8. Novas regras de verificação

Em `verificacao.py` e `dados/verificacao.toml` (pesos provisórios). Escore versão 3.

| Regra | Nível | O que confere |
|---|---|---|
| `polo_nao_identificado` | aviso | Determinação ou obrigação pendente com `nao_identificado` |
| `polo_incompativel` | aviso | Pedido atribuído a um polo cuja peça citada é do juízo ou da serventia; determinação a um polo citando só peça do próprio polo |
| `prazo_sem_fonte` | aviso | `prazo_dias` do item que não aparece em nenhuma extração dos documentos citados |
| `pendencia_com_decisao_posterior` | aviso | Pedido pendente cujo documento é apreciado por decisão posterior (vínculo `aprecia`) |
| `vigencia_conflitante` | aviso | Movimento do tribunal, efeito declarado na consolidação e recurso discordam sobre uma decisão |
| `efeito_sem_amparo` | erro | Efeito sobre decisão citando peça que não é do juízo ou tribunal, ou decisão posterior à peça |
| `riscos_diferentes_entre_polos` | erro | Na visão neutra, ponto de um polo que não aparece no grupo dele (consistência do recorte) |
| `olhadinha_sem_citacao` | erro | Linha sem `[doc:]` nem "Não foi possível localizar" |

---

## 9. Etapas

Cada etapa é entregue com a suíte verde e ADR quando decidir algo novo.

| Etapa | Entrega | Critério de aceite |
|---|---|---|
| **E0** | Confirmações da seção 10; atualização do §11 de `planos/sintese.md` (V1) | Respostas registradas na 0016 |
| **E1** ✅ 2026-12-10 | **Polos na execução e perspectiva pelo polo:** partes e polos gravados na preparação (campo novo, migração), índice com o código do polo, `perspectiva.py` e a tela de escolha pelos polos, execuções antigas de uma parte valendo como o polo dela, polo `CI` e `TC` sem descrição (V7) | Execução guarda os polos; índice estável byte a byte; a montagem não relê as partes (V4); tela lista AUTOR, RÉU, Terceiro… |
| **E2** ✅ 2026-12-10 (medida: ver 9.1) | **Consolidação versão 2:** `ItemNovo.polos` e `DeltaFase.efeitos`, validação em `estado.problemas`, descrição no esquema | Código inválido volta ao modelo; em 3 processos reais do dev, ≥ 90% das determinações e obrigações com polo identificado (meta provisória); custo extra medido < 3% da consolidação |
| **E3** ✅ 2026-12-10 ([0021](../sintese/docs/0021-vigencia-ampliada-e-situacao-do-processo.md); ver 9.2) | **Vigência ampliada (P7):** tabela TPU em `vigencia.toml`, efeitos da consolidação, situação do processo, `StatusDecisao` com os valores novos (migração), `vigencia_conflitante`, `efeito_sem_amparo` | Um teste por efeito; código fora da tabela e código filho de um código da tabela não mudam nada; casos do gabarito 1 a 3 corretos; tabela código → efeito apresentada ao responsável; a "Situação atual" já mostra a vigência nova |
| **E4** ✅ 2026-12-10 ([0022](../sintese/docs/0022-intimacoes-pendentes-na-execucao.md); ver 9.3) | **Intimações (P2):** leitura em `fonte.py`, ligação ao polo, cópia na execução | Só as do dono; ligação por documento e por nome; nunca data final; sem documento, "Não foi possível localizar" |
| **E5** ✅ 2026-12-10 ([0023](../sintese/docs/0023-quadro-da-olhadinha.md); ver 9.4) | **Quadro, perguntas 1–4:** `olhadinha.py`, `dados/olhadinha.toml`, template, acima do texto na tela e nos arquivos | Toda linha com citação ou "Não foi possível localizar"; até 5 por pergunta; não aparece no texto editável |
| **E6** ✅ 2026-12-10 ([0024](../sintese/docs/0024-perguntas-5-e-6-e-recorte-pelo-polo.md); ver 9.5) | **Perguntas 5 e 6 e perspectiva:** recorte pelo polo, visão neutra por polo, riscos da seção 6, caixa de incompletude | Mesma execução vista pelo polo ativo, pelo passivo e neutra com os mesmos fatos; pontos de cada polo iguais na visão dele e no grupo dele na neutra; nunca "não precisa fazer nada" |
| **E7** ✅ 2026-12-10 ([0025](../sintese/docs/0025-linguagem-simples-e-glossario-da-olhadinha.md); ver 9.6) | **Linguagem e glossário:** `dados/glossario.toml`, rótulos simples, "Termos usados" | Todos os rótulos de situação, efeito e polo cobertos; PDF sem caracteres trocados por "?" |
| **E8** ✅ 2026-12-10 ([0026](../sintese/docs/0026-verificacao-da-olhadinha-e-escore-v4.md); ver 9.7) | **Verificação:** regras da seção 8 (`vigencia_conflitante` e `efeito_sem_amparo` já entraram na E3, com o escore v3), escore v4 | Um positivo e um negativo por regra; escores antigos preservados |
| **E9** ✅ 2026-12-10 ([0030](../sintese/docs/0030-gabarito-com-casos-reais-e-de-exemplo.md)) ([0027](../sintese/docs/0027-gabarito-da-olhadinha-fora-do-git.md); ver 9.8) | **Gabarito:** casos da seção 11 no conjunto do C4 | Resultado medido e registrado |

E1 a E4 já melhoram a síntese atual (vigência e "Situação atual") antes de o quadro existir.

### 9.1 Medição da E2 (2026-12-10)

Três sínteses geradas no dev, visão neutra. Modelos: `deepseek/deepseek-v4-flash-0731` na análise das
peças e `anthropic/claude-haiku-5.5` nos outros três perfis. A temperatura dos perfis foi alterada no mesmo
dia, então nenhuma análise veio do cache (0006).

| Execução | Processo | Partes | Resultado |
|---|---|---|---|
| 9 | 0007405-10.2026.8.27.2731 (AUTOR × RÉU) | 2 | Consolidada: 1 fase, 9 itens |
| 10 | 0003627-38.2026.8.27.2729 (AGRAVANTE × 3 AGRAVADOS, Terceiro) | 5 | Consolidada: 1 fase, 5 itens; uma nova tentativa por `[doc:]` na descrição (regra anterior, sem relação com os polos) |
| 11 | 5000976-87.2013.8.27.2733 | — | **Falhou na análise das peças**, antes da consolidação: 7 de 27 unidades recusadas (4 por trecho não literal, 3 por resposta cortada no limite de tokens), entre elas duas sentenças. A síntese anterior do mesmo processo (execução 3) tinha passado; o perfil só difere na temperatura. Fora do escopo da E2; causa e decisão na ADR 0017 |

- **Polos:** os 14 itens têm o polo coerente com o `envolvido` (conferência manual). Determinações e
  obrigações: 6 de 8 com polo, **75%**, abaixo da meta de 90%. Os 2 sem polo (`nao_identificado`) são ofícios à
  ENERGISA, que **não é parte** do processo: o modelo agiu certo ao não inventar polo. Contando só o que se
  dirige a partes, juízo ou serventia, 6 de 6. Decidido em seguida (0016): valor fixo `nao_parte` para quem
  recebe ordem sem ser parte (empresa oficiada, banco, perito, órgão), que conta como polo identificado; com
  ele, a amostra teria 8 de 8.
- **Efeitos:** nenhum declarado; os dois processos não tinham revogação, reconsideração etc. Ainda sem teste
  real.
- **Custo:** o esquema da versão 2 pesa **537 tokens a mais** na entrada de cada chamada do
  `sintese-consolidar` (o plano estimava cerca de 120), mais cerca de 10 no índice e 19 a 43 de saída. Isso dá
  **3,1% e 1,9% do custo da consolidação** (US$ 0,00008 e US$ 0,00012), ou **0,26% e 0,28% da execução**. A
  meta de < 3% da consolidação ficou no limite no processo menor. O peso é fixo por chamada; pode cair
  encurtando as descrições do esquema.
- **Execução 14** (mesmo processo 5000976-87.2013.8.27.2733, ponto de vista do autor, depois das ADRs
  0017 a 0020): 56 documentos, 49 análises do cache, nenhuma peça sem análise; 4 fases (3 redigidas), 25
  itens. Determinações e obrigações: **16 de 16 com polo** (9 PA, 5 AT, serventia, juízo; 2 `nao_parte`:
  polícia e cadeia pública). Um pedido de advogado ficou `nao_identificado`: o índice não diz quem ele
  representa. **Primeiro efeito real:** a regressão ao regime fechado `substituida` a decisão de progressão ao
  semiaberto; as 16 decisões continuam "vigente" até a E3 usar os efeitos. Custo US$ 0,17, a maior parte na
  vinculação (42 chamadas, 21 vínculos indeterminados); o esquema da versão 2 fica perto de 1% da
  consolidação.
- **Amostra pequena:** três execuções. A medição deve ser repetida no C4.

### 9.2 Entrega da E3 (2026-12-10)

- **Tabela código → efeito** em `sintese/dados/vigencia.toml`, montada da TPU oficial (2026-11-05), com o nome de
  cada código conferido por teste. Para a revisão do responsável, código a código:
  - `[decisao]` (efeito sobre a decisão do "Refer. ao Evento"; 39 códigos): **revogada**: 945 Decisão anterior e
    os filhos de 157 "Revogação" que revogam um ato (prisão, tutela, liminar, gratuidade, livramento, sursis,
    detração/remição, medidas protetivas e cautelares, ANPP, suspensão condicional do processo, transação
    penal, internação, menagem…); **reconsiderada**: 190 Reforma de decisão anterior; **modificada por
    embargos**: 198, 871, 15162, 15163 (embargos de declaração acolhidos, inteira ou em parte); **anulada**:
    11373 Anulação de sentença/acórdão; **suspensa**: 151 Concessão de efeito suspensivo, 394 Recurso recebido
    com efeito suspensivo; **restabelecida**: 944 Homologação de desistência de recurso; **nenhum**: 200, 15164,
    15408, 15409 (embargos não acolhidos ou não conhecidos) e 1059 (recurso sem efeito suspensivo).
  - `[processo]` (138 códigos): **suspenso**: 25 e 11025 "Suspensão ou Sobrestamento" e todos os filhos deles
    (898 por decisão judicial, 263 réu revel citado por edital, 264 suspensão condicional do processo, 275 força
    maior, 11012, 11013…), 1015, 12065, 12184, 12274, 15422, 11395; **em andamento**: 12066/12067/12068
    levantamento da suspensão, 14974 e filhos (levantamento da causa suspensiva), 893 desarquivamento, 849
    reativação, e as revogações 11002, 12737 e 15025 (que também revogam a decisão); **extinto**: 456 e filhos
    (extinção sem mérito, inclusive 463 desistência), 973 e filhos (extinção da punibilidade ou da pena), 196,
    10964, 15252, 15253, 466 e 14099 (homologação de transação ou acordo); **transitado em julgado**: 848;
    **arquivado**: 861 e filhos (245 provisório, 246 definitivo, 14997, 14998), 228 e filhos, 1063, 12430, 22
    Baixa definitiva.
  - **Ficaram de fora**, para o responsável decidir: 12733 e 12738 (homologação de ANPP e de transação penal: o
    processo aguarda o cumprimento, mas o tribunal não o marca como suspenso), 12768 e 15203 (manutenção de
    decisão em juízo de retratação) e 12172/12179 (suspensão de precatório ou RPV, que não suspende o processo).
- **Equivalências:** "reformada" (recurso provido) não conflita com cassada, anulada, substituída nem modificada
  por embargos; revogada e reconsiderada também não conflitam entre si.
- **Conferência a seco no dev** (sem modelo; execuções 202 a 209, estados da versão 1, sem efeitos lidos):
  nenhuma decisão muda de situação pelos movimentos (o dev não tem revogação, anulação nem embargos
  codificados) e nenhum conflito. Situação do processo: 5000976-87.2013.8.27.2733 **arquivado** (evento 160, Baixa
  Definitiva, depois da baixa por migração ao SEEU no 147 e da reativação no 149); os outros, em andamento.
- **Ainda sem teste real** dos efeitos sobre decisões: os casos 1 a 3 do gabarito estão como testes sintéticos
  (`sintese/tests/test_vigencia.py`). Gerar uma síntese nova do 5000976-87.2013.8.27.2733 mostraria a regressão
  `substituida` da execução 14 já aplicada na vigência.

### 9.3 Entrega da E4 (2026-12-10)

- `fonte.intimacoes`: só as pendentes do dono; ligação ao polo pelo documento da parte, pelo do representante
  (polo das partes representadas) e pelo nome normalizado; destinatário em dois polos fica sem ligação. O número
  do documento não sai do `fonte`.
- Cópia em `Execucao.intimacoes` na montagem (migração 0013), com a hora da última consulta completa e
  bem-sucedida aos avisos do ambiente; a de só urgentes não conta. Citação: o documento do evento; sem ele,
  "Não foi possível localizar o documento do evento". Nunca a data final nem os parâmetros do aviso.
- **Conferência a seco no dev:** das 482 intimações pendentes, 148 ligam pelo documento (145 AT, 3 PA); as 334
  restantes são ao "MINISTÉRIO PÚBLICO" em processos em que ele não é parte cadastrada (inquéritos, sobretudo) e
  ficam em "Intimações pendentes em seu nome". **Decisão em aberto para a E6:** ligar essas ao valor fixo
  `ministerio_publico`. Os três processos com síntese no dev não têm intimação pendente.

### 9.4 Entrega da E5 (2026-12-10)

- `sintese/olhadinha.py` e `dados/olhadinha.toml` (provisório): o quadro é **gerado a cada exibição** dos dados
  imutáveis da execução, não gravado. Na tela, num quadro acima do texto; nos arquivos, antes da primeira seção.
  Só em execuções com as intimações copiadas (E4 em diante).
- **Conferência a seco** no 5000976-87.2013.8.27.2733 (execução 206, anterior à E3, por isso sem a situação do
  processo): aviso de incompletude pelas 15 decisões não ingeridas; último ato relevante a decisão do evento 151.1;
  37 linhas em "continua valendo" e 15 em "pendente", cortadas em 5; a última fase consolidada é a 3, e a 4
  (encerramento, evento 160) não tem peça.
- **Observação para a E7:** as descrições dos itens vêm da consolidação e podem ser longas; a obrigação em aberto
  aparece nas perguntas 2 e 3, como manda a seção 5.

### 9.5 Entrega da E6 (2026-12-10)

- Perguntas 5 e 6 por polo, pela mesma função na visão do polo e no grupo dele na neutra; destaque dos itens do
  polo nas perguntas 2 a 4. Testes: as três visões com os mesmos fatos, os grupos iguais às visões, cada regra
  de risco e nunca "não precisa fazer nada".
- **Divergências do texto do plano**, registradas na 0024: "pedido contra o polo" ficou só na pergunta 6 (o estado
  diz quem pediu, não contra quem); as lacunas viram uma linha por tipo de alerta.
- **Conferência a seco** no 5000976-87.2013.8.27.2733 (execução 206, estado da versão 1, sem polos nos itens):
  nada dirigido a polo; a pergunta 6 mostra só a lacuna das 15 decisões não ingeridas, numa linha. Falta ver as
  perguntas 5 e 6 numa execução real gerada depois da E2.
- **Continua em aberto:** ligar ao valor `ministerio_publico` as intimações ao MP que não é parte (0022).

### 9.6 Entrega da E7 (2026-12-10)

- `dados/glossario.toml` (provisório, para revisão): rótulos simples por categoria de item, decisão, efeito,
  situação do processo, resultado e polo; 20 termos explicados. "Termos usados" ao fim do quadro, só com os que
  aparecem. Testes: todos os valores com rótulo; tudo em Windows-1252 (PDF sem "?").
- Itens sem envolvido mostram para quem se dirigem, pelos polos: "(para o juízo)".
- **Conferência a seco** no 5000976-87.2013.8.27.2733 (execução 206): "aceito em parte pelo juiz", "ainda não
  cumprida", "vale", "aguardando decisão"; termos usados: despacho, evento, juízo, polo ativo, polo passivo.
- **Continua em aberto** (a observação da 9.4): as descrições dos itens vêm da consolidação, longas e às vezes
  técnicas ("reeducando", "SEEU"); encurtá-las por código cortaria o sentido, e pelo modelo custaria uma chamada.

### 9.7 Entrega da E8 (2026-12-10)

- Seis regras e o escore versão 4; um positivo e um negativo por regra; escores antigos preservados.
- **Divergências do texto da seção 8**, registradas na 0026: `polo_incompativel` confere o autor da peça (o polo de
  quem a escreveu não está na extração); `pendencia_com_decisao_posterior` só alerta quando a decisão posterior tem
  resultado e nenhum pedido da peça a cita (como escrita, dava 2 a 8 avisos falsos por execução).
- As intimações passam a ser copiadas antes da verificação.
- **Conferência a seco** nas execuções 202 a 209: nenhum alerta novo (estados sem polos; pendências já explicadas
  pela consolidação).

### 9.8 Preparação da E9 (2026-12-10)

- **Testes de unidade da seção 11** completados: polo com duas partes (um grupo só), `TC` sem descrição, `CI`
  ("Outros participantes") e as classes execução fiscal, inquérito, reclamação e mandado de segurança, com os
  nomes do tribunal nos títulos. Achado e corrigido: polo sem descrição dava o título "O que  (terceiro) precisa
  fazer?" (`perspectiva.nome_do_polo` agora usa o nome do MNI).
- **Conferência:** `manage.py conferir_olhadinha`, formato em `sintese/avaliacao/exemplo.toml`, casos reais em
  `sintese/avaliacao/real/`, fora do git (0027).
- **Candidatos no banco de desenvolvimento** (8 processos com documentos baixados), pelos movimentos e partes:

  | Caso | Candidato |
  |---|---|
  | 1. Embargos que alteram a sentença | nenhum (sem movimento 198, 871, 15162, 15163) |
  | 2. Recurso não conhecido | nenhum (sem 235) |
  | 3. Cassada, reconsiderada, suspenso | suspenso: 0016392-33.2024.8.27.2722 e 0017576-87.2025.8.27.2722; cassada e reconsiderada: nenhum |
  | 4. Resultado só no fim de documento longo | a escolher na leitura |
  | 5. Prazo comum e MP fiscal da lei | nenhum com polo `FL` |
  | 6. Dois réus | 0013563-11.2026.8.27.2722, 0016392-33.2024.8.27.2722, 0017576-87.2025.8.27.2722 e outros |
  | 7. Sem pendências, com decisão não ingerida | nenhum: as 15 decisões do 5000976-87.2013.8.27.2733 foram ingeridas depois da execução 206 |
  | 8. Intimação pendente com e sem documento | a escolher entre os avisos pendentes |
  | 9. Três visões | qualquer um dos acima |

- **Primeira medição (2026-12-10)**, sínteses autorizadas, US$ 0,24 no total (a estimativa dava até US$ 0,69):

  | Caso | Processo (execução) | Resultado |
  |---|---|---|
  | 3. Suspenso | 0016392-33.2024.8.27.2722 (210) | confere (13 conferências) |
  | 6. Dois réus | 0013563-11.2026.8.27.2722 (211) | confere depois da 0029 (antes, a audiência designada não aparecia como pendente) |
  | 9. Três visões | 5000976-87.2013.8.27.2733 (212) | confere depois do ajuste 1 da 0028 |

  Ajustes na 0028: a situação do processo passou a ser o primeiro ponto de atenção (no arquivado, o limite de 5
  linhas a cortava) e o termo de audiência deixou de dar `polo_incompativel` para pedido oral.
- **Caso 6 resolvido pela 0029:** a ordem de marcar a audiência está cumprida, mas a audiência está pendente até
  ser realizada; a linha "Audiência marcada" sai das movimentações, por código, nas perguntas 3, 5 e 6.
  Resultado: 3 de 3 casos conferem.
- **Casos sem processo real** (nenhum nos 351 processos do banco): cobertos por casos de exemplo nos testes (0030):
  1, 5, 7 e 8 em `test_olhadinha.CasosDeExemplo`; 2 e 3 em `test_vigencia`; 4 em `test_juncao` e `test_unidades`.
  Processo real que aparecer entra em `sintese/avaliacao/real/`.
- **Pendências que ficam para depois do plano:**
  - revisar as tabelas provisórias: códigos da vigência (9.2), glossário (9.6) e anotações em
    `sintese/avaliacao/real/`;
  - intimações ao MP que não é parte: ligar ao valor `ministerio_publico` ou não (0022);
  - data e hora da audiência marcada: o retrato não guarda os complementos do movimento (0029);
  - descrições longas dos itens (9.6).

---

## 10. Confirmações

- **C-a. Formato do P5: PDF** (confirmado em 2026-12-10). É o que já existe, mais o Markdown; nada novo.
- **C-b. Leitura da IA na vigência (P7): aceita** (confirmado em 2026-12-10). Os efeitos declarados pela
  consolidação entram, abaixo dos movimentos do tribunal e conferidos pelo código (3.2).
- **C-c. Tabela TPU de efeitos: decidida** (2026-12-10). O tipo do movimento sai só do código exato, sem
  herança pela árvore e sem o nome (3.2). A tabela código → efeito é montada a partir da TPU oficial e vai
  na entrega da E3, código a código, para o responsável ver. A herança foi descartada porque a árvore engana:
  o 157 "Revogação" tem como filhos o 11002 "Revogação da Suspensão do Processo" (o processo **volta** a
  andar) e o 1016 "Suspensão Condicional da Pena".

---

## 11. Testes e gabarito

**Unidade:**
- regras das seções 5 e 6;
- efeitos sobre decisões (3.2);
- ligação das intimações;
- invariância da perspectiva;
- "Não foi possível localizar";
- nenhuma data final;
- polo com duas partes, representante, polo `TC` sem descrição e `CI`;
- classes de execução fiscal, inquérito, reclamação e mandado de segurança.

**Gabarito** (C4, processos reais anotados):
1. Embargos de declaração que alteram a sentença.
2. Recurso não conhecido (a decisão continua valendo).
3. Liminar cassada em agravo; decisão reconsiderada; processo suspenso.
4. Documento longo com o resultado só no fim ([0013](../sintese/docs/0013-juncao-das-faixas-de-um-documento.md)).
5. Prazo comum a todos e prazo só para o MP fiscal da lei.
6. Dois réus com defesas diferentes; intimação "à defesa".
7. Processo sem pendências, mas com decisão não ingerida.
8. Intimação pendente do usuário com e sem documento no evento.
9. A mesma execução vista pelo polo ativo, pelo passivo e neutra.

---

## 12. Riscos

- **Polo errado pela IA:** mitigado por `polo_incompativel`, pelo gabarito e pela preferência por
  `nao_identificado`.
- **Efeito errado sobre decisão (P7):** a fonte da IA fica abaixo dos movimentos do tribunal; mitigado por
  `efeito_sem_amparo` e `vigencia_conflitante`.
- **Falsa segurança na pergunta 5:** mitigada pelo texto fixo, pela caixa de incompletude e pelo aviso de
  que a síntese não substitui as intimações.
- **Polo heterogêneo:** dois réus em situações diferentes ficam juntos no recorte. Sem código por parte
  (P1), a linha mostra o `envolvido` em texto, quando houver.
- **Intimações velhas:** a cópia é da hora da montagem; o quadro diz quando foram consultadas.
- **Avaliação lida como parecer:** mitigada pela nota fixa, sem probabilidade nem recomendação.
