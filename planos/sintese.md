# Plano de Implementação para Agente de IA — App `sintese` do EloJudicial

> **Para quem é:** o agente de IA de programação que vai implementar a síntese cronológica de processos no repositório `PauloTorresApps/EloJudicial`.
> **Documento-base:** `plano-map-reduce.md` (arquitetura e justificativas). Este plano o adapta ao código que já existe.
> **Revisão 4 (2026-12-04):** conferida com o commit `e661fdb`, que já inclui o módulo `openrouter` (`f251d32`, ADRs `openrouter/0001` e `0002`), e com o código-fonte do eproc. Mudanças em relação à revisão 3:
> - a camada de LLM usa o módulo `openrouter`: perfis editáveis no admin guardam modelo, reservas, parâmetros **e os prompts**; `Geracao` registra as chamadas. Saíram `provedores/`, `prompts/<etapa>/vN.md` e o modelo `ChamadaLLM`;
> - o teto de sigilo ≤ 2 vale só para perfis **com ZDR e `data_collection = deny`** (decisão de 2026-12-04);
> - o número oficial do evento e o sufixo do rótulo foram confirmados no código do eproc, mas a leitura do sufixo precisa separar a sigla (`AUDIO_MP3` + `2` = `AUDIO_MP32`);
> - a regra de ordem já roda sobre os modelos persistidos (`judicial/sincronizacao.py`): o S1.2 altera essa regra, sem criar outra função;
> - a numeração nova vale só para os lotes novos: nenhum arquivo já ingerido é renomeado.
>
> O escopo é o do plano completo (S0–S11), sem corte de MVP (decisão de 2026-12-04).

---

## 0. Como o agente deve usar este plano

1. Execute os marcos **na ordem**. Um marco só começa quando os critérios de aceite do anterior passam.
2. **Siga as convenções do repositório** (seção 2). Elas valem acima de qualquer preferência do agente, exceto onde a seção 1.3 diz explicitamente que o plano prevalece.
3. Cada tarefa (`Sx.y`) é uma entrega: código + testes + migração + ADR quando houver decisão. Um commit por tarefa, citando o ID.
4. **Pontos de parada (🛑)** são obrigatórios: o agente para, relata e espera a resposta.
5. Na dúvida, não invente: registre em `sintese/docs/README.md`, na seção "Decisões em aberto" (o padrão do projeto), e siga só com o que não depende dela.

---

## 1. O que o EloJudicial já tem (reconhecimento feito)

| Necessidade do pipeline | O que já existe | Onde |
|---|---|---|
| Ler o MNI 2.2.2 e 3.0 | Clientes, parsers e normalização das duas versões | `judicial/mni/` (`v222.py`, `v300.py`, `comum.py`) |
| Processo, partes, polos, representantes | Modelos completos, **por usuário** (`Processo.usuario`) | `judicial/models_processos.py` |
| Movimentos com código TPU | `Movimento` (`id_movimento`, `codigo_nacional`, `data_hora`, `nivel_sigilo`, `ids_documentos`) | idem |
| Metadados dos documentos | `DocumentoProcesso` (`id_documento`, `principal` → anexos, `id_movimento`, `tipo_codigo` nacional, `tipo_local`, `rotulo`, `data_hora`, `nivel_sigilo`, `hash` + `algoritmo_hash`, `mimetype`) | idem |
| Ordem do processo | `organizar_processo`: evento = posição do movimento por data (1 = mais antigo); sequência no evento pela `dataHora` de juntada. Roda sobre a resposta do MNI **e** sobre os modelos persistidos (`judicial/sincronizacao.py`, que remonta as dataclasses e a chama) | `judicial/mni/comum.py`, ADR `ingestao/0023` |
| Download dos documentos | `LoteIngestao` + `ArquivoIngerido`: documentos **escolhidos pelo usuário**; `evento`, `sequencia`, `sha256` | `ingestao/models.py` |
| Texto por página | `PaginaExtraida`: texto, situação (com texto, em branco, digitalizada, ruim, ilegível), qualidade (0–1), confiança do OCR, método, leituras | idem, `ingestao/extracao.py` |
| OCR | Tesseract → RapidOCR, worker próprio, blocos de 50 páginas, reaproveitamento por SHA-256 dentro do mesmo usuário | `ocr/`, `ingestao/tasks.py`, ADRs `0018`–`0022` |
| Celery | Broker Redis persistente (AOF, `noeviction`), `acks_late`, `reject_on_worker_lost`, prefetch 1, `visibility_timeout` 2 h, **`CELERY_TASK_IGNORE_RESULT = True`**, estado no PostgreSQL, mensagens só com ids | `config/settings.py`, ADRs `ingestao/0002`–`0006` |
| **Acesso a LLMs** | **Módulo `openrouter`:** catálogo de modelos liberados pela administração; **perfis de uso editáveis no admin** (modelo principal, reservas tentadas em ordem, prompt de sistema, temperatura, `max_tokens`, parâmetros extras, roteamento entre provedores, `data_collection = deny` por padrão, ZDR opcional); `servico.completar(perfil, mensagens, usuario=, origem=, **parametros)`; cada chamada vira uma `Geracao` (modelo usado, provedor, tokens, custo em USD, duração, erro), **sem prompt nem resposta**; chave só em `OPENROUTER_API_KEY`; timeout de 180 s; cliente sobre `urllib`, sem SDK | `openrouter/`, ADRs `openrouter/0001` e `0002` |
| Acesso | Lote, arquivo e processo pertencem ao usuário; views filtram por `usuario=request.user`; de outro usuário → 404 | ADR `ingestao/0009` |
| Interface | Templates Django + Unfold + htmx + Alpine; acompanhamento por polling de 3 s | `templates/`, `templates/ingestao/_andamento.html` |
| Testes | `manage.py test` (Django `TestCase`), fixtures MNI, `captureOnCommitCallbacks` | `judicial/tests/`, `ingestao/tests/`, `openrouter/tests/` |
| Decisões | ADRs por app em `<app>/docs/NNNN-titulo.md`, índice no `README.md`, nunca reescritos | `ingestao/docs/README.md` |
| Dependências | Versão exata de tudo, só versões com ≥ 2 semanas e testadas no **Python 3.14** | ADR `ingestao/0012` |

### 1.1 Consequências imediatas para o plano

1. **Não há etapa de ingestão nem de OCR no módulo.** O módulo **consome** `PaginaExtraida` e os metadados de `judicial`.
2. **Não há gateway de LLM a construir do zero.** O módulo pede pelo perfil (`openrouter.servico.completar`), e o `openrouter` cuida de modelo, reservas, roteamento, política de dados dos provedores e registro de custo. O módulo acrescenta só o que é seu: retrato da configuração, orçamento, filtro de sigilo, minimização, esquema de saída e validação.
3. **O escopo de entrada é o que o usuário ingeriu, não o processo inteiro.** A síntese usa os **metadados completos** (`Movimento` + `DocumentoProcesso`) como índice. Assim, consegue apontar, de forma determinística, os atos decisórios **não ingeridos**.
4. **Acesso = dono.** Não há papéis nem revisores separados. O "revisor" do gate é **o próprio dono**.

### 1.2 Riscos encontrados no código existente

- **O número do evento é calculado pelo sistema, não lido do tribunal.** `organizar_processo` atribui `mv.numero = i`, a posição do movimento na lista ordenada por data (`judicial/mni/comum.py`). No processo eletrônico não existe juntada retroativa: um documento esquecido entra como evento novo, no fim. A única hipótese de mudança é a **exclusão de um evento pelo tribunal**: aí a posição calculada dos posteriores diminui em 1 e diverge da numeração oficial, que é a que as peças citam ("evento 42").
  **Confirmado no código do eproc:** `IdentificadorMovimento = $arrEvento['SeqEvento']` e, no documento, `Movimento = $evento['SeqEvento']` (`~/eproc2/web/rn/MniTiposRN.php`, linhas 289 e 1107). O `idMovimento` **é** o número sequencial oficial do evento. **Decisão:** usar o `idMovimento` como número do evento quando todos os do processo forem inteiros (eproc); a posição calculada fica como fallback e conferência (S1.2). **A confirmar nos outros sistemas** (PJe, e-SAJ, Projudi), em que o `idMovimento` pode ser um identificador interno (D7).
- **Ordem dos documentos dentro do evento.** Na amostra real (TJTO), vários documentos do mesmo evento têm o **mesmo `dataHora`, no mesmo segundo**, e a regra atual desempata pela ordem da resposta.
  **Confirmado no código do eproc:** o rótulo é `SigTipoDocumento . SeqDocumento` (`MniTiposRN.php`, linha 1089), isto é, a sigla do tipo seguida do ordinal do documento. **Armadilha:** a sigla pode terminar em dígito. `AUDIO_MP3` + `2` vira `AUDIO_MP32`; lido como "dígitos finais", dá 32, não 2, e a ordem sai errada (`P_FLAGRANTE9` antes de `AUDIO_MP32`). O ordinal só pode ser lido separando a sigla (S1.2). **A confirmar (D7):** se `SeqDocumento` recomeça em 1 a cada evento e como numera os anexos.
- **Lotes antigos têm a numeração por posição** (ADR `0023`, ainda "Proposta"), e alguns nem têm `evento`/`sequencia`. **Decisão (2026-12-04):** a numeração oficial vale só para os lotes novos; os arquivos existentes **não são renomeados**. A síntese identifica tudo pelo `id_documento` e emite `numeracao_mudou` quando o número gravado no arquivo divergir.
- **O mesmo documento pode estar em vários lotes** do usuário.
- **Exclusão em cascata × trilha de auditoria:** tudo pende do usuário em `CASCADE`. Se a trilha também pender, apagar o usuário apaga a prova da confirmação. `Geracao.usuario` é `SET_NULL`: o custo sobrevive ao usuário, sem conteúdo.
- **Execução síncrona fora do Docker:** sem `REDIS_FILA_URL`, `CELERY_TASK_ALWAYS_EAGER = True` vale **fora dos testes também** (`config/settings.py`). Para o pipeline de IA, isso significa **a requisição web ficar minutos presa chamando a LLM**.
- **Modo eager nos testes esconde concorrência:** os testes de fan-in e de transição precisam simular explicitamente a concorrência.
- **`visibility_timeout` de 2 h com broker Redis:** retries com `countdown`/ETA longos e tarefas que passem de 2 h são reentregues. Toda espera do módulo precisa ficar bem abaixo disso.
- **Perfil editável durante uma execução.** O admin pode trocar o modelo, o prompt ou os parâmetros de um perfil a qualquer momento, sem deploy (é a vantagem dele). Sem cuidado, metade das unidades de uma execução seria mapeada com uma configuração e metade com outra, e o cache e o replay perderiam o sentido. Resolvido com o **retrato da configuração** (S3.1).
- **Reservas e roteamento trocam o modelo sem aviso.** Com reservas, o OpenRouter pode responder com outro modelo. O modelo efetivamente usado está em `Geracao.modelo_usado`, e é ele que entra no registro da extração.
- **Modelos que raciocinam esgotam `max_tokens` no raciocínio** e devolvem texto vazio com `finish_reason = "length"` (observado no dev). Os perfis da síntese precisam limitar o raciocínio (`parametros_extras: {"reasoning": {"max_tokens": N}}`), e o módulo trata resposta vazia como falha de esquema, não como "nada a extrair".
- **ZDR pode deixar o perfil sem provedor.** Com `somente_zdr`, se nenhum provedor do modelo atender, a requisição falha. O módulo trata isso como erro de configuração (alerta claro, sem retry em laço), não como falha transitória.
- **Limites da chave do OpenRouter.** O OpenRouter não passa pelo limitador do MNI; os limites são os da chave. Respostas 429 pedem retry com espera curta, dentro do orçamento de tempo.

### 1.3 Pontos de atenção: abordagem do sistema × abordagem do plano

**"Sistema"** significa manter o que já existe; **"Plano"** significa que o módulo segue o plano, mesmo que diferente do que o sistema faz ou sugere hoje.

| # | Ponto | Sistema faz / sugere | Plano propunha | Vence | Motivo |
|---|---|---|---|---|---|
| 1 | Broker | Redis com AOF e `noeviction`, separado do cache | RabbitMQ "preferencial" | **Sistema** | Já atende: persistência e nenhuma mensagem descartada. Basta respeitar o `visibility_timeout` (S0.3). |
| 2 | Orquestração dos agentes | `README` da ingestão (item 7) sugeria `chain`/`chord` | Fan-in por contador no banco | **Plano** | `chord` exige result backend, e o sistema tem `IGNORE_RESULT = True` porque o estado fica no PostgreSQL (ADR `0004`). O contador no banco é coerente com a `0004`. |
| 3 | Aprovação humana | ADR `0002` sugere avaliar Temporal se houver "aprovação humana entre etapas" | Gate como estado persistido | **Plano** | O estado fica no banco e a confirmação enfileira a próxima etapa. Temporal seria mais um serviço sem necessidade. |
| 4 | Extração de texto e qualidade | Por página, com situação, qualidade, confiança, método e leituras | Escore por documento | **Sistema** | Mais fino e já instrumentado. O módulo só agrega as páginas em sinal por unidade. |
| 5 | PDF | pypdf (texto) e pypdfium2 (imagem) | PyMuPDF / pdfplumber | **Sistema** | Licenças permissivas e já em uso. |
| 6 | Cache e reaproveitamento | OCR reaproveitado por SHA-256 **só dentro do mesmo usuário** | Cache de extração por hash | **Sistema** | Compartilhar entre usuários quebraria a ADR `0009`. |
| 7 | Número do evento | Posição por data, recalculada a cada consulta | Chave estável por identificador | **Número oficial do tribunal** | No eproc, `idMovimento` = `SeqEvento` (confirmado no código). Identidade continua sendo o `id_documento`; o número exibido passa a ser o oficial. Alteração em `judicial`, com ADR (S1.2). Só para lotes novos. |
| 7b | Ordem dentro do evento | `dataHora` do upload, com a ordem da resposta no empate | — | **Plano** (decisão do responsável, 2026-12-05) | No eproc, o ordinal `SeqDocumento` vem no rótulo, depois da sigla, e é a ordem que o eproc exibe: ele **define** a sequência (não só desempata). Nos processos medidos, contradizia o `dataHora` em 9 eventos. ADR `judicial/0007`. |
| 8 | Regra de ordem | `organizar_processo`, aplicada à resposta do MNI e aos modelos persistidos | Função pura reutilizável | **Sistema** | Já é reutilizada: `judicial/sincronizacao.py` remonta as dataclasses a partir do banco e a chama. O módulo usa esse caminho; não há função nova a extrair. |
| 9 | Escopo | O usuário escolhe o que ingerir (toggles) | O processo inteiro | **Sistema**, com complemento | Baixar tudo gera carga no tribunal (ADR `0016`) e custo. O plano acrescenta o alerta de **decisões não ingeridas**. |
| 10 | Acesso e revisores | Só o dono; 404 para os demais | Papéis e segregação de funções | **Sistema** | Não há equipe no modelo atual. |
| 11 | Exclusão de dados | `CASCADE` a partir do usuário | Trilha de auditoria imutável | **Nenhum, por enquanto** | Decisão de produto (D3). O módulo segue o `CASCADE` e registra a pendência. |
| 12 | Modo eager fora do Docker | Tarefas na própria requisição sem `REDIS_FILA_URL` | — | **Plano** (regra nova) | O módulo **recusa** iniciar uma execução em eager fora dos testes (S0.1). |
| 13 | Tarefas periódicas | Não há beat | Supervisor periódico | **Sistema, com complemento** | O módulo verifica execuções paradas na tela de acompanhamento e ao gerar de novo. Beat só com ADR (D6). |
| 14 | Testes | `manage.py test`, `TestCase`, `captureOnCommitCallbacks` | pytest, factory_boy, ruff, mypy | **Sistema** | Uma só ferramenta no projeto. |
| 15 | Dependências | Versão exata, ≥ 2 semanas, testada no 3.14 | "Mínimas, com ADR" | **Sistema** | O módulo acrescenta só o registro da **licença** na ADR. |
| 16 | Logs | Texto simples por logger | structlog/JSON | **Sistema**, com complemento | Logger `sintese`, com `execucao=<id>` em toda mensagem. |
| 17 | Interface | Templates + Unfold + htmx, polling de 3 s | Templates Django | **Sistema** | Mesmo padrão da tela do lote. |
| 18 | Estrutura de app | Apps na raiz, módulos planos | Catorze subpacotes e camada anticorrupção | **Sistema** | `fonte.py` concentra a leitura de `judicial` e `ingestao` (ADR `0015`: simplicidade). |
| 19 | ADRs | Por app, com índice e "decisões em aberto" | `docs/adr/` | **Sistema** | Mesmo formato em todo o projeto. |
| 20 | Hash do documento | `DocumentoProcesso.hash` (do tribunal) e `ArquivoIngerido.sha256` (calculado) | Um hash | **Sistema: usar o `sha256` calculado e conferir com o do tribunal** | Quando o algoritmo do tribunal for SHA-256, divergência vira `integridade_divergente`. |
| 21 | Dados pessoais no prompt | Modelos guardam CPF, filiação, endereços | Minimização antes do provedor | **Plano** | Só nomes e polos; documentos de identificação, endereços e filiação nunca vão ao provedor (S3.4). |
| 22 | Gateway, provedores e roteamento | Módulo `openrouter`: perfil → modelo, reservas, `provider` | `llm.py` + `provedores/` + roteador e cascata próprios | **Sistema** | Já existe e já foi testado com chamadas reais. Trocar de modelo é configuração. O módulo não fala HTTP com nenhum provedor. |
| 23 | Prompts | `Perfil.prompt_sistema`, editável no admin | Arquivos versionados `prompts/<etapa>/vN.md` | **Sistema** (decisão do responsável, 2026-12-04; ADR `openrouter/0002`) | Mais fácil de configurar e ajustar sem deploy. A reprodutibilidade vem do **retrato da configuração** gravado em cada execução (S3.1); o texto inicial dos prompts fica no repositório só como semente do comando que cria os perfis. |
| 24 | Registro das chamadas | `Geracao` (sem conteúdo) | `ChamadaLLM` | **Sistema** | Mesmos dados. O módulo liga suas extrações à `Geracao` por FK e usa `origem = "sintese:<execucao>:<etapa>"`. |
| 25 | Esquema de saída | — (o `openrouter` repassa `response_format`) | Pydantic | **Plano, sem Pydantic** | A ADR `openrouter/0001` recusou o SDK para não trazer pydantic. Esquemas em `dataclasses` + JSON Schema, enviados em `response_format` e revalidados localmente. Nenhuma dependência nova. |
| 26 | Sigilo × provedor | `negar_coleta_dados` (padrão) e `somente_zdr` (opcional) no perfil | Teto ≤ 2 condicionado a contrato | **Plano, com os campos do sistema** (decisão do responsável, 2026-12-04) | Nível 1–2 só vai a perfis com **ZDR + deny**. Sem os dois, o teto efetivo é 0. Verificado a cada chamada, sobre o retrato. |

---

## 2. Convenções obrigatórias do repositório

- **Python 3.14, Django 5.2, Celery 5.7, PostgreSQL 17.** Testes com `docker compose exec web python manage.py test`.
- **App na raiz, módulos planos** (`models.py`, `tasks.py`, `views.py`, um arquivo por responsabilidade), como `ingestao/`.
- **Tarefas:** `@shared_task(name='sintese.<nome>')`, mensagens só com ids, enfileiradas em `transaction.on_commit`, idempotentes (relendo o estado com `select_for_update`), com `soft_time_limit` bem abaixo do `visibility_timeout` de 2 h (e acima do `OPENROUTER_TIMEOUT` de 180 s) e retries com espera curta.
- **LLM:** só por `openrouter.servico`, pedindo pelo perfil. Nunca pelo identificador do modelo, nunca com HTTP próprio.
- **Testes:** `TestCase`, base `judicial.tests.test_processos.Base`, fixtures MNI, `captureOnCommitCallbacks(execute=True)` para o que depende de commit. Respostas da LLM simuladas com `mock.patch('openrouter.cliente.completar_chat')`, como em `openrouter/tests/`.
- **Interface:** `templates/sintese/`, estendendo `layouts/app.html`, com Unfold, htmx e Alpine.
- **ADRs** em `sintese/docs/`, no formato e com o índice do `ingestao/docs/README.md`.
- **Dependências** só pela ADR `ingestao/0012`, registrando também a licença.
- **`__str__` sem dados do processo**; modelos do módulo fora do admin; logger `sintese` sem conteúdo de documento.

---

## 3. Regras inegociáveis

**R1. Etapas determinísticas não chamam LLM.** Fonte, índice, ordem, unidades, fases, vigência, estado, verificação e execução não importam `sintese.llm` nem `openrouter`, e um teste garante isso.
**R2. Ordem pelos metadados do tribunal**, com a regra do sistema, e **identidade por `id_documento`**. Nunca por datas extraídas pela LLM. Exceção (ADR [0048](../sintese/docs/0048-ordem-dos-documentos-do-evento-pelo-modelo.md), 2026-12-14): dentro de um evento, a ordem dos documentos é avaliada pelo modelo, depois da aprovação do custo e antes da análise das peças; a ordem dos eventos continua a do tribunal.
**R3. Nada de inventar dados de domínio** (TPU, tipos de documento, regras processuais, limiares). A estrutura é configurável e o conteúdo fica provisório até o C3.
**R4. Saídas da LLM e decisões do usuário são imutáveis.** Correção = nova versão. A configuração dos perfis é editável, mas **o retrato usado em cada execução é imutável** e fica gravado nela.
**R5. Fila só com ids.**
**R6. Escritas idempotentes** com restrição de unicidade.
**R7. Testes sem rede e sem chave real** (o `openrouter` já zera a chave nos testes; as respostas são simuladas no cliente).
**R8. Sem segredos no repositório.**
**R9. Logs sem conteúdo de documento.**
**R10. O agente nunca liga a confirmação automática.**
**R11. Nada de frameworks de agentes, banco vetorial ou cache semântico.**
**R12. Isolamento entre usuários (ADR `0009`):** toda consulta filtra pelo dono; cache de extração por usuário.
**R13. Sigilo antes do provedor:** teto de envio **`nivel_sigilo` ≤ 2**, configurável em `SINTESE['SIGILO_MAXIMO_PROVEDOR']`, que **só vale se o retrato do perfil tiver `somente_zdr` e `negar_coleta_dados` ligados**; senão, o teto efetivo é 0. O filtro roda antes de toda chamada, mesmo que hoje o MNI não devolva níveis acima de 2. Documento acima do teto, ou com nível ausente/inválido, **não vai** ao provedor e vira lacuna declarada (falha fechada). Nível ausente gera o alerta `sigilo_nao_informado`, distinto de `bloqueado_por_sigilo`, para não esconder um tribunal que simplesmente não preenche o campo.
**R14. Alterações em `judicial`/`ingestao`/`openrouter` são permitidas**, desde que mínimas, testadas, com ADR no app alterado e a suíte inteira verde.
**R15. Sem LLM dentro de requisição web:** em modo eager fora dos testes, o módulo se recusa a iniciar a execução.

---

## 4. Estrutura do app

```
sintese/
├── apps.py, models.py, urls.py (sob /sinteses/), views.py, tasks.py
├── fonte.py            # ÚNICO lugar que lê judicial e ingestao
├── indice.py           # índice do processo (texto estável)
├── ordem.py            # retrato e chave de ordenação (usa a regra de judicial, S1.2)
├── unidades.py
├── llm.py              # ÚNICO lugar que chama openrouter: retrato do perfil, orçamento, sigilo, minimização, validação
├── esquemas.py         # dataclasses + JSON Schema das saídas
├── prompts_padrao/     # <perfil>.md: só semente para criar os perfis; o prompt vivo fica no Perfil
├── mapeamento.py, vinculos.py, vigencia.py, fases.py, estado.py, consolidacao.py
├── verificacao.py, execucao.py, gate.py
├── dados/              # tpu_fases.toml, tipos_formais.toml, tipos_decisorios.toml, regras_vinculo.toml, naturezas_bloqueantes.toml, indice.toml
│                       #   (TOML: lido pelo tomllib da biblioteca padrão, sem dependência nova)
├── avaliacao/          # sinteticos/, real/ (após C4), limiares.toml
├── management/commands/  # criar_perfis_sintese, avaliar_sintese, replay_sintese, estatisticas_sintese
├── docs/               # README.md + ADRs
└── tests/
```

Nome do app: `sintese`, com URL `/sinteses/`. **Não usar "analise"**: `/analises/` já é a URL da ingestão.

### 4.1 Perfis da síntese

Um perfil por etapa que chama LLM, com chaves fixas no código e conteúdo editável no admin:

| Chave | Etapa |
|---|---|
| `sintese-mapear` | MAP: extração estruturada por unidade (S4) |
| `sintese-vincular` | resíduo de vinculação por LLM (S5) |
| `sintese-consolidar` | estado e delta por fase (S7) |
| `sintese-narrar` | narrativa da fase com citações (S7) |

- `manage.py criar_perfis_sintese --modelo <identificador>` cria os perfis que faltam, com o prompt de `prompts_padrao/`, ZDR e deny ligados, e **não sobrescreve** perfis existentes. O modelo precisa estar liberado no catálogo.
- O prompt do perfil traz só as instruções. O formato da saída **não** fica no prompt editável: vai em `response_format` (JSON Schema de `esquemas.py`) e é revalidado localmente. Editar o prompt não pode quebrar o contrato de saída.
- Ao gerar, o módulo confere se todos os perfis existem, estão ativos, têm modelo utilizável e se o modelo anuncia suporte a saída estruturada (`Modelo.parametros_suportados`). Se faltar algo, recusa com mensagem clara, antes de gastar.

---

## 5. Modelo de dados

| Modelo | Conteúdo essencial | Observações |
|---|---|---|
| `Sintese` | dono, `ambiente`, `numero_processo`, FK `judicial.Processo` | Uma por (usuário, ambiente, número). |
| `Execucao` | síntese, estado, contadores, orçamento, **retrato de cada perfil usado** (JSON + hash), versões de fórmula e política | Uma rodada do pipeline. O retrato é gravado no início e não muda. |
| `TransicaoExecucao` | de, para, autor, motivo, data | Imutável. |
| `DocumentoAnalisado` | `id_documento`, `id_movimento`, FK opcional `ArquivoIngerido` (`SET_NULL`), sha256, tipo nacional e local, rótulo, descrição, `nivel_sigilo`, evento (oficial) e sequência **de exibição**, `chave_ordem`, situação (pronto, parcial, sem texto, **não ingerido**, bloqueado por sigilo), qualidade média | O retrato do processo. Imutável. Inclui os documentos não ingeridos (só metadados). |
| `UnidadeAnalise` | documento, faixa de páginas, ordem, formal, tokens | |
| `Extracao` | dono, sha256 da unidade, **hash do retrato do perfil**, versão do esquema, resultado, situação, FK `openrouter.Geracao` (`SET_NULL`), **modelo usado** (copiado da geração) | Única por (dono, sha256 da unidade, hash do retrato, versão do esquema) (R12). Imutável. Editar o perfil invalida o cache: a próxima execução paga de novo. |
| `Vinculo` | origem, destino (`id_documento`), tipo, evidência, confiança, trecho | Destino sempre anterior. |
| `StatusDecisao` | `id_documento`, vigência, decisão que alterou | |
| `Fase`, `EstadoFase`, `NarrativaFase` | tipo e ordem; estado após a fase; narrativa versionada (com FK `Geracao`) | `EstadoFase` é a base da recomposição. |
| `VersaoSintese` | número, Markdown, origem, versão base, último documento considerado, sigilo máximo das fontes | Imutável. |
| `Alerta` | regra, nível, documentos, mensagem | |
| `DecisaoGate` | versão avaliada e resultante, decisão, usuário ou sistema, comentário, escore, versões, alertas, data, decisão corrigida | Imutável. Exclusão: D3. |

Não há `ChamadaLLM`: o registro de cada chamada é a `Geracao` do `openrouter`. Custo de uma execução = soma das `Geracao` com `origem` começando por `sintese:<execucao>:`.

---

## 6. Marcos e tarefas

### S0 — Fundação

**S0.1 App e configuração.** Criar o app, as URLs em `/sinteses/`, o logger `sintese` em `LOGGING` e o dict `SINTESE`, com `HABILITADO` vindo do `.env` (padrão `False`). Implementar a R15 (recusa em modo eager fora dos testes).
*Aceite:* suíte inteira verde; com o flag desligado, 404 e nenhuma tarefa enfileirada; teste da R15.

**S0.2 ADRs fundadoras.** `README.md` do módulo e as ADRs: `0001` pipeline; `0002` fan-in por contador, sem `chord` (citando `ingestao/0002` e `0004`); `0003` gate como estado persistido, sem Temporal; `0004` escopo = ingeridos + metadados completos; `0005` identidade por `id_documento` e número oficial do evento pelo `idMovimento`; `0006` cache por usuário e por retrato do perfil; `0007` teto de sigilo ≤ 2 só para perfis com ZDR + deny, com falha fechada (citando `openrouter/0002`); `0008` LLM só pelo `openrouter`, perfis por etapa e esquemas fora do prompt editável. Cada uma com as alternativas da tabela 1.3.

**S0.3 Fila e worker.** Fila `ia`, serviço `worker-ia` no `compose.yaml` (`-Q ia`, `IA_CONCORRENCIA`, padrão 2, no mesmo padrão do `worker-ocr`), rota `'sintese.*': {'queue': 'ia'}`. As etapas determinísticas rodam na mesma fila.
*Aceite:* teste de roteamento; `worker-ia` sobe no compose.

**S0.4 Teste de arquitetura** (R1; "só `fonte.py` lê `judicial`/`ingestao`"; "só `llm.py` importa `openrouter`").

**S0.5 Utilidades:** mixin de imutabilidade, `criar_idempotente`, estimador de tokens.

### 🛑 C1 — Processos reais no dev

Pelo menos 5 processos sincronizados, com lotes ingeridos **depois do S1.2** (numeração oficial), cobrindo: sentença, recurso e acórdão; anexos; documento sigiloso; PDF digitalizado; um evento com vários documentos no mesmo segundo; e um lote **sem** alguma decisão. O agente gera fixtures **anonimizadas** a partir deles.

### S1 — Fonte, ordem e retrato

**S1.1 `fonte.py`:** dados básicos (só nomes e polos), movimentos, documentos com metadados e, por `id_documento`, a melhor ocorrência ingerida do usuário (o `ArquivoIngerido` mais recente pronto ou parcial) com as páginas. A ordem vem do caminho que já existe (`judicial/sincronizacao.py` → `organizar_processo`).
*Aceite:* o mesmo documento em dois lotes; documento não ingerido; isolamento entre usuários.

**S1.2 Número oficial do evento e desempate pelo ordinal (altera `judicial`).** Mudar a regra **dentro de `organizar_processo`** (`judicial/mni/comum.py`), que já atende à resposta do MNI e aos modelos persistidos:
- **número do evento = `int(idMovimento)`** quando todos os ids do processo forem inteiros (eproc); senão, a posição por data, como hoje;
- **ordem dentro do evento** pelo ordinal do rótulo (eproc); sem ordinal legível, `dataHora` → ordem da resposta (decisão de 2026-12-05: o ordinal prevalece sobre o `dataHora`);
- com a numeração oficial, **o evento de um documento é o do seu `idMovimento`**, mesmo que eventos anteriores o citem;
- **leitura do ordinal:** o rótulo é `sigla + SeqDocumento`, e a sigla pode terminar em dígito. Não usar "os dígitos finais". Escolher, para os documentos do evento, os cortes que deixam ordinais distintos e coerentes com o `dataHora`, e de preferência formando 1..N. Se houver mais de um corte possível ou nenhum, não usar o ordinal nesse evento (cai na ordem da resposta) e emitir o alerta de conferência. Se surgir uma lista de siglas do eproc, ela pode resolver os casos ambíguos (registrar em `dados/`).

Alertas de conferência: id inteiro que não segue a ordem das datas; ordinal que contradiz o `dataHora`; ordinal ambíguo; lacuna na numeração oficial (indício de evento excluído ou sigiloso não visível para a credencial).
**Lotes antigos não são renomeados** (decisão de 2026-12-04): a nova numeração vale para os arquivos ingeridos a partir desta mudança.
*Aceite:* testes existentes ajustados só onde a numeração mudar por causa da regra nova (documentado na ADR); fixture da amostra real do evento 1 (anonimizada), verificando a ordem `P_FLAGRANTE1`, `AUDIO_MP32`…`AUDIO_MP38`, `P_FLAGRANTE9` (ordinais 1, 2…8, 9, **não** 32…38); fixture com lacuna de numeração; teste de que um lote antigo mantém os nomes; ADR `judicial/docs/0007` (e nota no índice da `ingestao/0023`, que passa a ser parcialmente substituída para os lotes novos).

**S1.3 Retrato.** `DocumentoAnalisado` de **todos** os documentos, com `chave_ordem` e números de exibição. Divergência com `ArquivoIngerido.evento`/`sequencia` → alerta `numeracao_mudou` (esperado nos lotes antigos). Documento presente numa execução anterior e ausente nos metadados atuais → alerta `documento_excluido_pelo_tribunal`; na atualização (S10.1), a fase que o continha é recomposta.
*Aceite:* teste com **exclusão de um evento intermediário** (no eproc os posteriores **mantêm** o número oficial; no fallback por posição, mudam; as citações por `id_documento` continuam certas e os alertas disparam).

**S1.4 Lacunas de cobertura.** Atos decisórios não ingeridos → `decisao_nao_ingerida` (ERRO para sentença/acórdão); sigilo acima do permitido → `bloqueado_por_sigilo`; sigilo não informado → `sigilo_nao_informado`.

**S1.5 Índice do processo**, estável byte a byte; sigilosos só com o tipo.

### S2 — Unidades

Tipos formais sem LLM; divisão de documentos longos pelas `PaginaExtraida`, com sobreposição; páginas `ilegivel`/`sem_texto` como sinal; autos digitalizados só detectados.

### 🛑 C2 — Modelos e custos

O provedor (OpenRouter) e a política de sigilo (ZDR + deny) já estão decididos. O humano entrega:
- os modelos liberados no catálogo e o modelo de cada perfil da síntese (`criar_perfis_sintese`), conferindo que há provedores com ZDR para eles (**Testar perfil** no admin);
- o teto de custo por execução e por usuário por mês (D4) e a política de confirmação de custo (D5);
- o registro do tratamento de dados (LGPD) com o OpenRouter: **adiado pelo responsável (2026-12-04)**. Até lá, vale só a condição técnica ZDR + deny; o registro não bloqueia nenhum marco.

### S3 — Camada de LLM sobre o `openrouter`

**S3.1 Retrato da configuração (altera `openrouter`).** Acrescentar ao `openrouter.servico` uma função que devolve a configuração efetiva de um perfil como dict serializável (modelo, reservas utilizáveis, prompt de sistema, temperatura, `max_tokens`, parâmetros extras, `provider`, ZDR, deny) e seu hash. `completar` passa a aceitar esse retrato no lugar do perfil, para que todas as chamadas de uma execução usem a mesma configuração, mesmo que o admin edite o perfil no meio. Com ADR `openrouter/0003` e testes no `openrouter`.

**S3.2 `sintese/llm.py`:** a única porta do módulo para o `openrouter`. Antes de cada chamada: filtro de sigilo (R13, sobre o retrato), minimização (S3.4) e orçamento (estimativa pelo preço do `Modelo` e soma das `Geracao` da execução). Depois: `finish_reason = "length"` ou texto vazio → falha de esquema; parse e validação contra `esquemas.py`; retry de esquema limitado; 429 e erros transitórios com espera curta; "nenhum provedor ZDR" → erro de configuração, sem retry.

**S3.3 Esquemas:** `dataclasses` + JSON Schema enviados em `response_format` e revalidados localmente (tabela 1.3, nº 25).

**S3.4 Minimização:** só nomes e polos das partes; nada de documentos de identificação, endereços ou filiação; o texto das peças passa por minimização antes do envio.

**S3.5 Perfis:** comando `criar_perfis_sintese` e a verificação prévia da seção 4.1.

*Aceite:* todos os caminhos com `openrouter.cliente.completar_chat` simulado; edição do perfil durante uma execução não muda as chamadas dela; sigiloso com perfil sem ZDR não sai (teste); custo da execução calculado a partir das `Geracao`.

### S4 — MAP

Esquema `ExtracaoPeca` com enums fechados; prompt de sistema vindo do perfil `sintese-mapear` e o índice no começo da mensagem de dados; validação semântica (referência existente e anterior, trecho literal presente); tarefa `sintese.mapear_unidade` com cache por usuário e por retrato, retry de esquema e escalonamento; fan-in por contador; política de falha parcial por natureza do ato.
*Aceite:* todos os caminhos com o cliente simulado; reexecução com o mesmo retrato custa zero; com o perfil editado, a reexecução paga de novo; transição única sob concorrência (simulada explicitamente, ver seção 1.2).
*Feito (2026-12-05):* escalonamento pelo perfil opcional `sintese-mapear-reforco`; falhas da unidade em `MapeamentoUnidade`, não na `Extracao`; transições em `TransicaoExecucao` (única por destino). Pontos provisórios em `sintese/docs/README.md`.

### 🛑 C3 — Tabelas jurídicas

TPU→fase, tipos formais, tipos decisórios, regras de vínculo, naturezas bloqueantes, validados por um humano.

### S5 — Vinculação e vigência

Camadas: estrutural (`principal`, movimento), regex (eproc, PJe), extração, regras processuais (só propõem), resíduo por LLM com candidatos, pelo perfil `sintese-vincular` (`indeterminado` é válido); vigência por varredura ordenada; autos apartados a partir de `ProcessoVinculado` e dos movimentos.

### S6 — Fases

Por `Movimento.codigo_nacional` via `tpu_fases.yaml`, com fallback por tipo de documento; ciclos repetidos geram fases novas.

### S7 — Consolidação

Estado e delta estruturados (perfil `sintese-consolidar`); aplicação por código, com a vigência prevalecendo; contexto por fase dirigido pelo grafo; narrativa com citações `[doc:<id_documento>]` (perfil `sintese-narrar`); fases encadeadas em `on_commit`; situação atual só a partir do estado final; montagem por template. Na exibição, a citação vira "evento N.S" (número oficial) com link para as views existentes `ingestao:original` e `ingestao:texto`, que já checam o dono.

### S8 — Verificação e confiança

Regras: `citacao_inexistente`, `citacao_natureza_incompativel`, `omissao_ato_decisorio`, `decisao_nao_ingerida`, `contradicao_resultado`, `vigencia_incorreta`, `ordem_narrativa`, `insumo_baixa_qualidade` (a partir de `PaginaExtraida`), `falha_extracao`, `bloqueado_por_sigilo`, `sigilo_nao_informado`, `vinculo_indeterminado`, `numeracao_mudou`, `ordinal_ambiguo`, `integridade_divergente`, `bloco_nao_segmentado`, `autos_apartados`. Escore versionado; Reflection desligado.

### S9 — Execução, confirmação e telas

Máquina de estados com transição única; política "sempre confirmação do dono"; decisão com controle otimista (confirmar, editar, rejeitar com comentário, descartar). Telas:
- **"Gerar síntese"** nas telas do processo e do lote, com estimativa de custo (preços do catálogo) e lista de decisões não ingeridas (com atalho para ingeri-las);
- acompanhamento por polling, com o custo acumulado das `Geracao`;
- revisão com alertas no topo, citações clicáveis e diff;
- histórico, mostrando o modelo usado e um resumo do retrato de cada execução.

Porta única para usos futuros: `sintese_confirmada(usuario, processo)`.

### S10 — Atualização, métricas, replay, degradação

Atualização sempre iniciada pelo usuário: os documentos novos são baixados **pelo `LoteIngestao` existente** (senha do usuário, ADR `0005`, e limitador do MNI, ADR `0016`; nunca download próprio do módulo), recompondo a partir da fase mais antiga afetada; `estatisticas_sintese` (só contagens); `replay_sintese` (reexecuta com o retrato gravado, não com o perfil atual); modo degradado com a linha do tempo determinística; timeouts em `SINTESE['LIMITES']`, abaixo de 2 h.
*Feito (2026-12-11):* S10.1 atualização ("Buscar documentos novos" → tela do processo com a seleção sugerida, `judicial/0019`; documento já baixado com o mesmo hash não vai ao tribunal, `ingestao/0025`; recomposição pela assinatura das fases, ADR 0033); S10.2 `estatisticas_sintese`; S10.3 `replay_sintese` (ADR 0032); S10.4 modo degradado, por escolha e como reserva (ADR 0031); S10.5 `SINTESE['LIMITES']`.

### 🛑 C4 — Conjunto de avaliação

De 30 a 50 processos anotados por alguém com formação jurídica, revisão dos prompts dos perfis e mínimos em `limiares.yaml`.

### S11 — Avaliação

Formato de anotação; pelo menos 8 casos sintéticos (incluindo "lote sem a sentença"); `avaliar_sintese` com código de saída, registrando o hash do retrato de cada perfil avaliado; relatório de calibração que só apoia a decisão humana.
*Feito (2026-12-11, ADR 0034):* 8 casos em `sintese/avaliacao/sinteticos/` (formato no LEIA-ME), `avaliar_sintese` (`--gerar` com o modelo de verdade, sob confirmação), limiares provisórios em `sintese/avaliacao/limiares.toml` (TOML, não YAML: sem dependência nova). Falta rodar com o modelo (pedir autorização).

---

## 7. Definição de pronto (por tarefa)

- [ ] Testes no padrão do projeto; **`manage.py test` inteiro verde**.
- [ ] R1–R15 respeitadas; teste de arquitetura passando.
- [ ] Migrações só em `sintese` (ou alteração em `judicial`/`ingestao`/`openrouter` com ADR).
- [ ] Settings em `SINTESE`; variáveis novas no `.env.example`.
- [ ] Dependência nova pela ADR `0012`, com licença.
- [ ] Provisórios marcados; dúvidas em "Decisões em aberto".
- [ ] `__str__` e logs sem dados do processo.
- [ ] Um commit por tarefa.

## 8. Definição de pronto do MVP

S0–S9, S10.2, S10.4 e S11 com sintéticos; **zero citações inexistentes**; fluxo real validado (lote → gerar → acompanhar → revisar → confirmar); flag desligado sem efeito no sistema; `worker-ia` sem impacto nas filas `ingestao` e `ocr`.

## 9. Decisões de produto

| ID | Decisão | Situação |
|---|---|---|
| **D1** | Provedor e modelos | **Decidida:** OpenRouter (ADR `openrouter/0001`). Modelos (2026-12-05): os quatro perfis com `openai/gpt-6-luna`, versão fixa (não o apelido `~openai/gpt-luna-latest`, que muda sozinho). A escolha inicial de `qwen/qwen3.7-flash` para mapear e vincular caiu no teste real: nenhum provedor dele tem ZDR ("No endpoints found matching your data policy"); o Luna respondeu com ZDR pela OpenAI. Trocar é editar o perfil; a lista de endpoints com ZDR está em `GET /endpoints/zdr` do OpenRouter. |
| **D2** | Níveis de sigilo enviáveis | **Decidida (2026-12-04):** teto ≤ 2, **só para perfis com ZDR + deny**; sem isso, teto 0. Registrar como ADR do módulo (S0.2) e em `openrouter/0002`. Revisar se algum tribunal passar a devolver níveis acima de 2. |
| **D12** | Contrato / registro LGPD com o OpenRouter | **Adiada pelo responsável (2026-12-04).** Enquanto isso, conteúdo de nível 1–2 vai só a perfis com ZDR + deny (D2). |
| **D3** | Retenção da síntese e da trilha ao apagar usuário ou lote | Aberta. `CASCADE` apaga a prova; reter conflita com o direito de exclusão. |
| **D4** | Teto de custo por execução e por usuário/mês | **Decidida (2026-12-05):** US$ 1,00 por execução e US$ 20 por usuário por mês (`SINTESE['ORCAMENTO']`). |
| **D5** | Confirmação de custo sempre ou só acima de um valor | **Decidida (2026-12-05):** sempre; toda geração mostra a estimativa e pede confirmação (S9). |
| **D6** | Adotar beat? | Aberta. |
| **D7** | Número e ordinal por sistema | **Eproc confirmado no código e nos 39 processos do dev** (ADR `judicial/0007`): `idMovimento` = `SeqEvento`; rótulo = sigla + `SeqDocumento`, que recomeça em 1 a cada evento (1..N em todos os 1017 eventos). Falta: (a) PJe, e-SAJ e Projudi; (b) como numera os anexos (vinculados; nenhum nos processos medidos); (c) se movimentos sigilosos invisíveis para a credencial aparecem como lacuna na numeração. |
| **D8** | Mídias (áudio e vídeo) | Aberta. Na amostra, 7 dos 9 documentos do evento 1 são áudios. Fora do escopo, a síntese declara "N áudios não analisados". |
| **D9** | Prompts versionados no código × perfis editáveis | **Decidida (2026-12-04):** perfis editáveis (ADR `openrouter/0002`), com retrato por execução. |
| **D10** | Numeração dos lotes já ingeridos | **Decidida (2026-12-04):** só lotes novos usam a numeração oficial; nenhum arquivo é renomeado. |
| **D11** | Escopo do MVP | **Decidida (2026-12-04):** plano completo (seção 8). |

## 10. Checkpoints

| Checkpoint | Quando | O que o humano entrega |
|---|---|---|
| **C1** | Antes do S1.3 com dados reais | Processos reais sincronizados e lotes ingeridos no dev, depois do S1.2. |
| **C2** | Antes de usar os perfis da síntese com chave real | Modelos dos perfis (com provedores ZDR), D4 e D5. O registro LGPD foi adiado (D12). |
| **C3** | Antes de S5/S6 com tabelas reais | Tabelas jurídicas validadas. |
| **C4** | Antes da avaliação com dados reais | Conjunto anotado, prompts dos perfis revisados, mínimos. |

## 11. Fora do escopo

Análise por perspectiva, cálculo de prazos (o sistema já tem a abertura de prazo, `judicial/docs/0003`), transcrição de mídia, segmentação de autos digitalizados, camada multimodal do OCR (é da ingestão), RAG, Group Chat, confirmação automática e compartilhamento entre usuários.
