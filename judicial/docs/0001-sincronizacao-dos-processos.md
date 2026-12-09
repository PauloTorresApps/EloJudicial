# 0001. Sincronização dos processos

- **Status:** Aceita (implementada em 2026-11-29: `judicial/models_processos.py`,
  `judicial/sincronizacao.py`, `judicial/tasks.py`, migração `0016`)
- **Nota de conferência (2026-12-09):** revisão das ADRs contra o código. A seção "Tabelas" difere do
  implementado nestes pontos, e vale o implementado:
  - os nomes reais das tabelas são os padrões do Django, sem o sublinhado entre as palavras do modelo:
    `judicial_orgaojulgador`, `judicial_processoassunto`, `judicial_processoparametro`,
    `judicial_processovinculado`, `judicial_processodeslocamento`, `judicial_pessoadocumento`,
    `judicial_pessoarelacionamento`; a de documentos é `judicial_documentoprocesso` (modelo
    `DocumentoProcesso`);
  - **não existem**, por decisão do responsável pelo projeto, o `CHECK` de código nacional ou local em
    assuntos e movimentos nem o `UNIQUE (processo, numero, vinculo)` dos vinculados. Motivo: a gravação
    apaga e recria cada conjunto a cada sincronização, e o eproc às vezes manda dados fora do esquema (ele
    já repete entradas do histórico de deslocamento). Com as restrições, um dado assim faria falhar a
    gravação do cabeçalho inteiro do processo. Nos dados do desenvolvimento, nenhum registro as violaria;
  - o `CHECK` da parte exige **pelo menos** uma das duas (pessoa ou interesse público), não exatamente
    uma;
  - o `vinculo` dos vinculados é texto livre (até 2 caracteres), sem choices;
  - o processo tem também `orgao_julgador_nome` (nome do órgão, inclusive quando o tribunal só informa o
    nome em `outroParametro orgaoJulgador`) e `prioridades_tribunal` (as descrições das prioridades dadas
    pelo tribunal, ao lado dos códigos MNI em `prioridades`); `sincronizado_em` e `na_fila_desde` vêm da
    [0004](0004-validade-e-fila-de-sincronizacao.md).
- **Data:** 2026-11-29
- **Origem:** pedido do responsável pelo projeto (estrutura, uso do `consultarAlteracao` e dos
  campos `incluir*`); detalhamento técnico proposto pela análise

## Contexto

Hoje o `consultarProcesso` (MNI 3.0 e 2.2.2) é interpretado só para exibição: os dataclasses de
`judicial/mni/comum.py` guardam o necessário para a tela e descartam o resto (documentos de
identificação das pessoas, situação da parte, assistência judiciária, partes relacionadas,
processos vinculados, histórico de deslocamento etc.). Nada fica no banco, e cada acesso ao
processo é uma consulta completa ao tribunal.

A partir de agora:
1. todo processo consultado é gravado em tabelas relacionadas, a partir de uma tabela `processo`;
2. a cada sincronização, o `consultarAlteracao` é chamado e os três hashes que ele devolve
   (cabeçalho, movimentações e documentos) são gravados no processo, cada um na sua coluna;
3. quando o processo é acessado de novo, o `consultarAlteracao` é chamado. Só os conjuntos
   cujo hash mudou são pedidos de novo ao `consultarProcesso`, com `true` apenas nos campos
   `incluir*` correspondentes.

Fontes analisadas:
- `intercomunicacao-3.0.0.xsd` e `ConversorTiposMNI.php` do eproc (`eproc2/web/ws/intercomunicacao3.0`):
  o esquema do serviço que responde ao TJTO e o que ele de fato preenche;
- `intercomunicacao-2.2.2.xsd` (CNJ, 2014);
- os parsers `judicial/mni/v300.py` e `judicial/mni/v222.py`.

Restrições que pesam:
- **Acesso por credencial** ([ingestao/0009](../../ingestao/docs/0009-arquivos-pertencem-ao-usuario.md)):
  o tribunal decide, para cada credencial, o que o usuário vê. Isso inclui o próprio processo
  sigiloso e dados pessoais das partes (filiação, documentos, endereços).
- **Nenhuma requisição a mais ao tribunal** ([ingestao/0016](../../ingestao/docs/0016-uma-requisicao-por-vez-ao-tribunal.md)):
  a sincronização aproveita a consulta que o usuário já fez.
- **PostgreSQL em produção e SQLite como fallback:** nada de `ArrayField`. Listas simples, sem
  atributos próprios, ficam em `JSONField`.

## O `consultarAlteracao` no eproc

Requisição: `consultante` + `numeroProcesso` (3.0); `idConsultante`, `senhaConsultante`,
`numeroProcesso` (2.2.2). Resposta: `recibo` + `hashCabecalho`, `hashMovimentacoes`,
`hashDocumentos`. No 3.0, cada um é um `tipoHash` (`hash` + `algoritmo`); no 2.2.2, cada um é
uma string. O eproc 3.0 apenas repassa a chamada para a implementação 2.2
(`IntercomunicacaoWSServer.class.php`) e marca SHA-1.

O que cada hash cobre no eproc v2 (`ws/intercomunicacao/ConsultarAlteracao.class.php` e
`ProcessoBD::consultarAlteracao`):

| Hash | Cálculo | Muda quando | Não detecta |
|---|---|---|---|
| `hashCabecalho` | `sha1(id da situação de parte + id do último log do processo + soma dos ids dos procuradores ativos)` | alteração registrada no log do processo (classe, órgão, sigilo, partes…), entrada ou saída de procurador | nada relevante conhecido |
| `hashMovimentacoes` | `sha1(seq_evento)`: o número do **último** evento | evento novo | edição de evento antigo (ex.: complemento) |
| `hashDocumentos` | `sha1` da concatenação dos hashes de **todos** os documentos do processo | documento juntado, excluído ou substituído | — (mas muda também com documentos que o usuário não pode ver: a consulta não filtra por usuário) |

Cuidados vistos no código:
- O hash do cabeçalho vem de uma consulta com `INNER JOIN` em partes com procurador ativo: num
  processo sem nenhum procurador ativo, a operação falha ("Processo não encontrado"). Nesse caso
  vale a consulta completa (ver "Sincronização").
- O acesso respeita o sigilo (`sf_verificaAcesso`): sem acesso, a operação falha, e os dados
  guardados não são alterados.
- Os hashes são opacos: só a igualdade importa. O valor e o algoritmo são guardados como vieram.

No `consultarProcesso` 3.0 do eproc (`ConsultarProcesso.class.php`), cada `incluir*` é
`== true`: campo ausente vale `false`. Por isso todos são sempre enviados, explicitamente.

## Análise do `tipoCabecalhoProcesso`

Os dados básicos se dividem em sete conjuntos. Cada um vira uma tabela ou um grupo de colunas:

| Conjunto | Elementos do XSD | Cardinalidade | Destino |
|---|---|---|---|
| Identificação e classificação | `numero`, `classeProcessual`, `competencia`, `codigoLocalidade`, `nivelSigilo`, `dataAjuizamento`, `valorCausa`, `intervencaoMP`, `tamanhoProcesso`, `processoFisico`, `pedidoLiminarPendente` | 1 | colunas de `processo` |
| Listas simples | `prioridade`, `outrosNumeros`, `magistradoAtuante` | 0..n texto | `JSONField` em `processo` |
| Órgão julgador | `orgaoJulgador` (com `orgaoColegiado` recursivo) | 1 | `orgao_julgador`, compartilhada por ambiente |
| Assuntos | `assunto` (nacional **ou** local, `principal`) | 1..n | `processo_assunto` |
| Parâmetros livres | `outroParametro` (nome/valor, nomes repetidos) | 0..n | `processo_parametro` (os conhecidos também viram colunas) |
| Vínculos e trâmite | `processoVinculado`, `historicoDeslocamento` (só no 3.0) | 0..n | `processo_vinculado`, `processo_deslocamento` |
| Polos e partes | `polo` > `parte` > `pessoa` / `advogado` / `pessoaProcessualRelacionada` | 0..n | `polo`, `parte`, `pessoa`, `representante`, `representacao`, … |

### O conjunto das partes

É o mais rico e o que exige mais cuidado:

```
polo (AT, PA, TC, FL, TJ, AD, VI)
└── parte [1..n]                       situacao, assistenciaJudiciaria, intimacaoPendente,
    │                                  relacionamentoProcessual, complemento[]
    ├── pessoa | interessePublico      (escolha: uma das duas)
    │   ├── dadosBasicos               nome, qualificacaoPessoa, documento principal ou justificativa
    │   ├── documento [0..n]           CI, CNH, TE, PAS, OAB, RJC…
    │   ├── endereco [0..n]
    │   ├── pessoaRelacionada [0..n]   tutoria, curadoria, representação dos pais… (outra pessoa)
    │   └── pessoaVinculada [0..1]     autoridade → ente que ela representa (outra pessoa)
    ├── advogado [0..n]                tipoRepresentante (A, E, M, D, P), inscricao, intimacao
    │   └── endereco [0..n]
    └── pessoaProcessualRelacionada [0..n]   outra parte (recursiva): curador, representante…
```

Conclusões que moldam as tabelas:
1. **Pessoa ≠ parte.** A parte é o *papel* no processo. A pessoa aparece também em lugares que não
   são partes (`pessoaRelacionada`, `pessoaVinculada`). Por isso a pessoa tem tabela própria.
2. **O representante pertence ao processo, não à parte.** O mesmo advogado ou a mesma Defensoria
   costuma representar várias partes. No XML ele se repete dentro de cada parte, mas é uma única
   entidade. O atributo `intimacao` é da *relação* (intimar este advogado por esta parte), então
   fica na tabela de ligação `representacao`.
3. **Os representantes são categorizados pelo `tipoRepresentante`:** A (advogado), E (escritório),
   M (Ministério Público), D (Defensoria), P (advocacia pública). É um campo com valores fixos,
   e não uma tabela por tipo: os atributos são os mesmos para todos.
4. **Partes relacionadas são partes:** `pessoaProcessualRelacionada` é um `tipoParte` completo
   aninhado. Vira uma linha de `parte` no mesmo polo, com `parte_principal` apontando para a
   parte de cima.
5. **Endereço é um conjunto reutilizado** por pessoa e representante. Fica numa tabela única, com
   exatamente um dos dois donos.

### Diferenças entre as versões (normalizadas na gravação)

| Dado | MNI 3.0 | MNI 2.2.2 | Gravado como |
|---|---|---|---|
| Campos do cabeçalho | elementos | atributos | colunas |
| Número e classe | `dadosBasicos/dadosBasicos/numero` | `@numero` | `numero` (20 dígitos) |
| Datas | ISO 8601 com fuso | `AAAAMMDDHHMMSS` sem fuso (Brasília) | `DateTimeField` (UTC) |
| Tipo de pessoa | `FIS JUR AUT ORP EDP` | `fisica juridica autoridade orgaorepresentacao` | códigos do 3.0 |
| Órgão julgador | `codigo`, `nome`, `instancia`, `codigoLocalidade`, `orgaoColegiado` | `@codigoOrgao`, `@nomeOrgao`, `@instancia`, `@codigoMunicipioIBGE` | `orgao_julgador` com a união dos campos |
| `interessePublico` | boolean | texto | texto (`'true'` ou a descrição) |
| `situacao` da parte | `A I B S` (obrigatória) | não existe | vazio no 2.2.2 |
| Prioridade | 1 código + `outroParametro prioridade` do eproc | 0..n textos | lista de códigos + parâmetros |
| `historicoDeslocamento`, `escolaridade`, `justificativaAusenciaDocumentoPrincipal`, `pedidoLiminarPendente`, `processoFisico` | existem | não existem | vazios no 2.2.2 |
| `estadoNatural` | dentro de `cidadeNatural` | `@estadoNatural` | `uf_natural` |
| `@polo` | obrigatório | opcional | vazio quando ausente |

### Conferência com uma resposta real (eproc TJTO, MNI 3.0)

O WSDL do eproc (`servico-intercomunicacao-3.0.0.wsdl`) importa exatamente o
`intercomunicacao-3.0.0.xsd` analisado acima. Uma resposta real de `consultarProcesso`
(Juizado Especial Cível, 2025) confirmou a estrutura e mostrou o que o esquema não diz:

| Observado | Consequência na gravação |
|---|---|
| `pessoa/dadosBasicos/qualificacaoPessoa` vem **vazio**; o valor (`FIS`) está em `pessoa/qualificacaoPessoa`, que o eproc repete fora do `dadosBasicos` junto com `numeroDocumentoPrincipal` | ler o `dadosBasicos` e, se vazio, o nível da pessoa. **O parser atual só lê o `dadosBasicos`**: na tela, o tipo de pessoa sai vazio no eproc |
| `<pessoaRelacionada xsi:nil="true"/>` e `<prioridade/>` vazios | elementos nulos ou vazios são ignorados, e não viram linhas nem códigos vazios |
| Endereços chegam para pessoas **e** advogados (um advogado com 8 endereços, alguns idênticos, outros com telefone no `complemento`, ex.: "Atos Whatsapp") | `judicial_endereco` sem unicidade (a repetição é do tribunal); ver a LGPD nas decisões em aberto |
| `relacionamentoProcessual` = `RP` em todas as partes, inclusive as principais | é o valor padrão do `ConversorTiposMNI.php`, não um dado real: gravado, mas não exibido como "representante processual" |
| `situacao` = `A` | o fixture `processo_resposta.xml` usa `ATIVO`, que não existe no XSD: corrigir o fixture |
| `historicoDeslocamento/numeroProcesso` = `458062120258272729` (18 dígitos: zeros à esquerda perdidos) e entradas repetidas com o mesmo horário | completar com zeros até 20 dígitos; sem unicidade, mantida a `ordem` |
| Órgão julgador repetido no `dadosBasicos` simples e no completo; `codigo` alfanumérico (`TO0000790`); `codigoLocalidade` do órgão = IBGE (`1721000`), diferente do `codigoLocalidade` do processo (`2729`) | usar o do cabeçalho completo (o simples como reserva); `codigo` em texto; os dois `codigo_localidade` ficam em colunas separadas |
| Sem `desClasse`, `desAssunto` nem `desTipoParte*`: o exemplo não pediu `incluirDescricoes` | as colunas de descrição podem ficar vazias. A descrição do assunto pode vir do `consultarAssuntos` do eproc, em cache como as competências (passo futuro) |
| `prioridade` do eproc só em `outroParametro` ("Justiça Gratuita - Requerida", "Opção por Juízo 100% Digital"); também `juizoDigital`, `antecipacaoTutela` | ficam em `processo_parametro`; `prioridades` (códigos MNI) pode ficar vazia |
| `magistradoAtuante` com três CPFs | lista em `magistrados_atuantes` |
| Datas: `dataNascimento` `AAAA-MM-DD`; `dataAutuacao` `AAAAMMDDHHMMSS` sem fuso; demais ISO com fuso | `data_local()` para a autuação (Brasília) |
| Advogado com `numeroDocumentoPrincipal` (CPF) e `inscricao` `TO0006311A` | `chave` = `oab:TO0006311A` |

Fora dos dados básicos, mas útil para os próximos passos: cada `documento` traz `tamanhoConteudo` e
`conteudo/hash` (SHA-256 calculado pelo tribunal), que pode ser comparado ao SHA-256 já guardado
pela ingestão ([ingestao/0007](../../ingestao/docs/0007-armazenamento-em-volume-em-disco.md)). Os
`complemento` dos movimentos seguem padrões ("Movimentado por: …", "Prazo: … - Status: … -
Parte: …") que podem ser lidos depois.

O exemplo real **não** vai para o repositório, porque contém nomes, CPFs, filiação e endereços
reais. O fixture de teste será uma versão anonimizada com a mesma estrutura.

## Decisão

### Propriedade

O processo gravado **pertence ao usuário que o consultou**, num ambiente: chave única
`(usuario, ambiente, numero)`. É a mesma regra dos avisos e dos lotes. Todas as tabelas-filhas
pendem do processo, com `CASCADE`. A exceção é `orgao_julgador`: a estrutura do tribunal é
pública e não depende da credencial, então é compartilhada por ambiente.

O ambiente entra na chave porque o mesmo número tem cabeçalhos diferentes no 1º e no 2º grau
(órgão, classe, partes).

### Diagrama

```mermaid
erDiagram
    USUARIO ||--o{ PROCESSO : consulta
    AMBIENTE ||--o{ PROCESSO : "tramita em"
    AMBIENTE ||--o{ ORGAO_JULGADOR : possui
    ORGAO_JULGADOR |o--o{ ORGAO_JULGADOR : "colegiado de"
    ORGAO_JULGADOR |o--o{ PROCESSO : julga
    PROCESSO ||--o{ PROCESSO_ASSUNTO : tem
    PROCESSO ||--o{ PROCESSO_PARAMETRO : tem
    PROCESSO ||--o{ PROCESSO_VINCULADO : "vincula-se a"
    PROCESSO ||--o{ PROCESSO_DESLOCAMENTO : "tramitou por"
    PROCESSO ||--o{ POLO : tem
    POLO ||--|{ PARTE : contém
    PARTE |o--o{ PARTE : "relacionada a"
    PROCESSO ||--o{ PESSOA : "pessoas citadas"
    PESSOA |o--o{ PARTE : "é"
    PESSOA ||--o{ PESSOA_DOCUMENTO : tem
    PESSOA ||--o{ PESSOA_RELACIONAMENTO : "relaciona-se"
    PESSOA |o--o{ PESSOA : "vinculada a"
    PROCESSO ||--o{ REPRESENTANTE : atua
    PARTE ||--o{ REPRESENTACAO : "representada por"
    REPRESENTANTE ||--o{ REPRESENTACAO : representa
    PESSOA ||--o{ ENDERECO : tem
    REPRESENTANTE ||--o{ ENDERECO : tem
    PROCESSO ||--o{ MOVIMENTO : "conjunto movimentações"
    PROCESSO ||--o{ DOCUMENTO : "conjunto documentos"
    DOCUMENTO |o--o{ DOCUMENTO : "vinculado a"
```

Os conjuntos seguem os três hashes do `consultarAlteracao`: **cabeçalho** (o processo e tudo o
que pende dele, menos movimentos e documentos), **movimentações** e **documentos**.

### Tabelas

Convenções: os nomes seguem o padrão do app (`judicial_…`). "MNI" indica o elemento de origem.
`ordem` guarda a posição em que o tribunal enviou a linha, para exibir na mesma ordem. Códigos
de valores fixos usam `TextChoices` com as descrições que já estão em `comum.py`.

#### `judicial_processo`: dados básicos

| Coluna | Tipo | MNI | Observação |
|---|---|---|---|
| `id` | PK | | |
| `usuario_id` | FK usuário, CASCADE | | dono |
| `ambiente_id` | FK `Ambiente`, PROTECT | | |
| `numero` | char(20) | `numero` | só dígitos, DV validado |
| `classe_codigo` | int | `classeProcessual` | TPU (Res. 46) |
| `classe_descricao` | char(255) | `outroParametro desClasse` | eproc |
| `competencia` | int, nulo | `competencia` | |
| `competencia_descricao` | char(255) | `consultarCompetencias` | 3.0, já em cache |
| `codigo_localidade` | char(20) | `codigoLocalidade` | |
| `orgao_julgador_id` | FK `orgao_julgador`, PROTECT, nulo | `orgaoJulgador` | |
| `nivel_sigilo` | smallint | `nivelSigilo` | check 0..5 |
| `data_ajuizamento` | datetime, nulo | `dataAjuizamento` | |
| `data_autuacao` | datetime, nulo | `outroParametro dataAutuacao` | eproc; hoje sobrescreve o ajuizamento na tela, aqui fica separado |
| `valor_causa` | decimal(18,2), nulo | `valorCausa` | o XSD usa double; dinheiro não |
| `intervencao_mp` | bool, nulo | `intervencaoMP` | nulo = não informado |
| `processo_fisico` | bool, nulo | `processoFisico` | só 3.0 |
| `pedido_liminar_pendente` | bool, nulo | `pedidoLiminarPendente` | só 3.0 |
| `tamanho_bytes` | bigint, nulo | `tamanhoProcesso` | |
| `situacao` | char(100) | `outroParametro situacao` | eproc (ex.: MOVIMENTO, BAIXADO) |
| `rito` | char(100) | `outroParametro ritoProcessual` | eproc |
| `prioridades` | JSON (lista) | `prioridade` | códigos MNI (IDOSO, REU_PRESO…) |
| `outros_numeros` | JSON (lista) | `outrosNumeros` / `outrosnumeros` | |
| `magistrados_atuantes` | JSON (lista) | `magistradoAtuante` | CPFs |
| `versao_mni` | char(10) | | `3.0` / `2.2.2` |
| `xml_cabecalho` | text | `dadosBasicos` | elemento original, como em `AvisoPendente.xml` |
| `hash_cabecalho` | char(128) | `consultarAlteracao` `hashCabecalho` | vazio = nunca obtido |
| `hash_movimentos` | char(128) | `hashMovimentacoes` | |
| `hash_documentos` | char(128) | `hashDocumentos` | |
| `algoritmo_hash` | char(10) | `hash*/algoritmo` | `SHA-1` no eproc; vazio no 2.2.2 |
| `cabecalho_sincronizado_em` | datetime, nulo | | última gravação do cabeçalho e das partes |
| `movimentos_sincronizados_em` | datetime, nulo | | última gravação dos movimentos |
| `documentos_sincronizados_em` | datetime, nulo | | última gravação dos documentos |
| `verificado_em` | datetime, nulo | | último `consultarAlteracao` bem-sucedido |
| `criado_em` | datetime | | |

Restrições: `UNIQUE (usuario, ambiente, numero)`; `CHECK nivel_sigilo BETWEEN 0 AND 5`.
Índice em `(ambiente, numero)` para casar com avisos e lotes.

Cada hash só é gravado na mesma transação em que o seu conjunto foi gravado. Assim, hash e dados
nunca se contradizem: um hash guardado sempre corresponde aos dados guardados.

#### `judicial_orgao_julgador`: compartilhada por ambiente

| Coluna | Tipo | MNI 3.0 / 2.2.2 |
|---|---|---|
| `ambiente_id` | FK `Ambiente`, CASCADE | |
| `codigo` | char(50) | `codigo` / `@codigoOrgao` (alfanumérico no eproc: `TO0000790`) |
| `nome` | char(255) | `nome` / `@nomeOrgao` |
| `instancia` | choices `ORIG REV ESP EXT ADM` | `instancia` |
| `codigo_localidade` | char(20) | `codigoLocalidade` (3.0) |
| `codigo_municipio_ibge` | char(7) | `@codigoMunicipioIBGE` (2.2.2) |
| `colegiado_id` | FK self, SET_NULL | `orgaoColegiado` (recursivo) |
| `atualizado_em` | datetime | |

`UNIQUE (ambiente, codigo)`. A cada sincronização é feito um *upsert*: o nome atual prevalece.

#### `judicial_processo_assunto`

| Coluna | Tipo | MNI |
|---|---|---|
| `processo_id` | FK, CASCADE | |
| `ordem` | smallint | |
| `principal` | bool | `@principal` |
| `codigo_nacional` | int, nulo | `codigoNacional` (Tabelas Processuais Unificadas do CNJ) |
| `codigo_local` | int, nulo | `assuntoLocal/@codigoAssunto` |
| `codigo_pai_nacional` | int, nulo | `assuntoLocal/@codigoPaiNacional` |
| `codigo_local_pai` | int, nulo | `assuntoLocal/assuntoLocalPai/@codigoAssunto` |
| `descricao` | char(500) | `assuntoLocal/@descricao` ou `desAssunto` (principal) |

`CHECK (codigo_nacional IS NOT NULL OR codigo_local IS NOT NULL)`: o XSD exige um dos dois.
Só o pai imediato é guardado. A cadeia inteira de `assuntoLocalPai` continua no `xml_cabecalho`.

#### `judicial_processo_parametro`

| Coluna | Tipo | Observação |
|---|---|---|
| `processo_id` | FK, CASCADE | |
| `ordem` | smallint | |
| `escopo` | choices `cabecalho`, `simples` | `outroParametro` do `tipoCabecalhoProcesso` ou do `tipoCabecalhoProcessoSimples` (3.0) |
| `nome` | char(100) | |
| `valor` | text | sem limite: o eproc manda ali `informacoesPrecatorio` codificado |

Guarda **todos** os parâmetros, inclusive os que também viraram colunas. Os nomes se repetem
(ex.: duas `prioridade`), por isso não há unicidade.

#### `judicial_processo_vinculado`

| Coluna | Tipo | MNI |
|---|---|---|
| `processo_id` | FK, CASCADE | |
| `numero` | char(20) | `@numeroProcesso` |
| `vinculo` | choices `AP AR CD CT CX DP OG OR PU RG RR` | `@vinculo` |

`UNIQUE (processo, numero, vinculo)`. Sem FK para o outro processo, que pode não ter sido
consultado. A ligação é feita pelo número, quando existir.

#### `judicial_processo_deslocamento`: só MNI 3.0

| Coluna | Tipo | MNI (`historicoDeslocamento`) |
|---|---|---|
| `processo_id` | FK, CASCADE | |
| `ordem` | smallint | |
| `justica` | smallint | `unidadeJudiciaria/justica` |
| `tribunal` | char(2) | `unidadeJudiciaria/tribunal` |
| `unidade` | char(4) | `unidadeJudiciaria/unidade` |
| `recebido_em` | datetime | `dataAjuizamento` |
| `numero` | char(20) | `numeroProcesso` |
| `numero_interno` | char(100) | `numeroInterno` |
| `classe_codigo` | int | `classeProcessual` |

#### `judicial_polo`

| Coluna | Tipo | MNI |
|---|---|---|
| `processo_id` | FK, CASCADE | |
| `codigo` | choices `AT PA TC FL TJ AD VI`, vazio permitido | `@polo` (opcional no 2.2.2) |
| `descricao` | char(100) | `outroParametro desTipoParte{codigo}` (ex.: AUTOR, RÉU) |
| `ordem` | smallint | |

`UNIQUE (processo, codigo)`. Se o tribunal mandar dois `<polo>` com o mesmo código, as partes
são reunidas num só.

#### `judicial_pessoa`

Pertence ao processo, não é um cadastro global: os dados pessoais vistos num processo
(filiação, documentos) não podem aparecer em outro, nem para outro usuário. A busca de uma
pessoa entre processos é feita pelo índice em `documento_principal`.

| Coluna | Tipo | MNI |
|---|---|---|
| `processo_id` | FK, CASCADE | |
| `nome` | char(500) | `dadosBasicos/nome` / `@nome` |
| `qualificacao` | choices `FIS JUR AUT ORP EDP` | `qualificacaoPessoa` / `@tipoPessoa` (normalizado) |
| `documento_principal` | char(14), índice | `numeroDocumentoPrincipal` (CPF, CNPJ ou RIC) |
| `justificativa_sem_documento` | char(500) | `justificativaAusenciaDocumentoPrincipal` (3.0) |
| `sexo` | choices `M F D` | `sexo` |
| `data_nascimento` | date, nulo | `dataNascimento` |
| `data_obito` | date, nulo | `dataObito` |
| `nome_genitor` | char(500) | `nomeGenitor` |
| `nome_genitora` | char(500) | `nomeGenitora` |
| `nacionalidade` | char(2) | ISO 3166-1 |
| `cidade_natural` | char(255) | `cidadeNatural/municipio` / `@cidadeNatural` |
| `uf_natural` | char(2) | `cidadeNatural/unidadeFederacao` / `@estadoNatural` |
| `ibge_natural` | char(7) | `cidadeNatural/codigoIBGE` |
| `escolaridade` | smallint 1..7, nulo | `escolaridade` (3.0) |
| `outros_nomes` | JSON (lista) | `outroNome` |
| `pessoa_vinculada_id` | FK self, SET_NULL | `pessoaVinculada` (autoridade → ente) |

#### `judicial_pessoa_documento`

| Coluna | Tipo | MNI (`tipoDocumentoIdentificacao`) |
|---|---|---|
| `pessoa_id` | FK, CASCADE | |
| `tipo` | choices `CI CNH TE CN CC PAS CT RIC CMF PIS_PASEP CEI NIT CP IF OAB RJC RGE` | `@tipoDocumento` |
| `codigo` | char(50) | `@codigoDocumento` |
| `emissor` | char(100) | `@emissorDocumento` |
| `nome` | char(500) | `@nome` (só se diferente do nome usual) |

`UNIQUE (pessoa, tipo, codigo)`.

#### `judicial_pessoa_relacionamento`

| Coluna | Tipo | MNI (`pessoaRelacionada`) |
|---|---|---|
| `pessoa_id` | FK `pessoa`, CASCADE | pessoa de origem |
| `relacionada_id` | FK `pessoa`, CASCADE | `pessoaRelacionada/pessoa` |
| `modalidade` | choices `P AP SP T C`, vazio | `@modalidadeRelacionamento` |

O eproc ainda não envia este elemento (está comentado no `ConversorTiposMNI.php`), mas o XSD
o prevê e outros sistemas podem enviá-lo.

#### `judicial_parte`

| Coluna | Tipo | MNI (`tipoParte`) |
|---|---|---|
| `polo_id` | FK, CASCADE | |
| `ordem` | smallint | |
| `pessoa_id` | FK `pessoa`, PROTECT, nulo | `pessoa` |
| `interesse_publico` | char(500) | `interessePublico` (escolha exclusiva com `pessoa`) |
| `parte_principal_id` | FK self, CASCADE, nulo | preenchido quando a parte veio de `pessoaProcessualRelacionada` |
| `relacionamento_processual` | choices `CP RP TF AT AS`, vazio | `relacionamentoProcessual` |
| `situacao` | choices `A I B S`, vazio | `situacao` (3.0) |
| `assistencia_judiciaria` | bool, nulo | `assistenciaJudiciaria` |
| `intimacao_pendente` | int, nulo | `intimacaoPendente` |
| `complementos` | JSON (lista) | `complemento` |

`CHECK ((pessoa_id IS NOT NULL) <> (interesse_publico <> ''))`: exatamente uma das duas, como
o `<choice>` do XSD. A regra "a parte relacionada está no mesmo polo da principal" é garantida
pelo código da sincronização (não cabe numa constraint de linha).

#### `judicial_representante`

| Coluna | Tipo | MNI (`tipoRepresentanteProcessual`) |
|---|---|---|
| `processo_id` | FK, CASCADE | |
| `tipo` | choices `A E M D P` | `@tipoRepresentante` |
| `nome` | char(500) | `@nome` |
| `inscricao_oab` | char(10), índice | `@inscricao` (`UF9999999X`) |
| `documento_principal` | char(14) | `@numeroDocumentoPrincipal` |
| `chave` | char(100) | identidade dentro do processo |

`UNIQUE (processo, chave)`. A `chave` é `oab:<inscricao>`, senão `doc:<documento>`, senão
`nome:<tipo>:<nome normalizado>`. É ela que junta numa só linha o advogado repetido em
várias partes.

#### `judicial_representacao`: ligação parte ↔ representante

| Coluna | Tipo | MNI |
|---|---|---|
| `parte_id` | FK, CASCADE | |
| `representante_id` | FK, CASCADE | |
| `intimacao` | bool | `advogado/@intimacao`: preferencial para intimações desta parte |
| `ordem` | smallint | |

`UNIQUE (parte, representante)`.

#### `judicial_endereco`

| Coluna | Tipo | MNI (`tipoEndereco`) |
|---|---|---|
| `pessoa_id` | FK, CASCADE, nulo | |
| `representante_id` | FK, CASCADE, nulo | |
| `ordem` | smallint | |
| `cep` | char(8) | `cep` |
| `logradouro`, `numero`, `complemento`, `bairro` | char | idem |
| `cidade` | char(255) | `cidade/municipio` (3.0) / `cidade` (2.2.2) |
| `uf` | char(2) | `cidade/unidadeFederacao`, `unidadeFederacao` / `estado` |
| `codigo_ibge` | char(7) | `cidade/codigoIBGE` |
| `pais` | char(2) | `pais` |

`CHECK ((pessoa_id IS NULL) <> (representante_id IS NULL))`: um dono, e só um.

#### `judicial_movimento`: conjunto "movimentações"

| Coluna | Tipo | MNI (`tipoMovimentoProcessual`) |
|---|---|---|
| `processo_id` | FK, CASCADE | |
| `id_movimento` | char(50) | `@idMovimento` (3.0) / `@identificadorMovimento` (2.2.2); no eproc, o número do evento |
| `data_hora` | datetime | `@dataHora` |
| `nivel_sigilo` | smallint, nulo | `@nivelSigilo` |
| `codigo_nacional` | int, nulo | `movimentoNacional/@codigoNacional` |
| `codigo_local` | bigint, nulo | `movimentoLocal/@codigoMovimento` (o eproc chega a `2147483647`) |
| `codigo_pai_nacional` | int, nulo | `movimentoLocal/@codigoPaiNacional` |
| `descricao` | char(500) | `movimentoLocal/@descricao` |
| `complementos` | JSON (lista) | `complemento` e `movimentoNacional/complemento` |
| `ids_documentos` | JSON (lista) | `idDocumentoVinculado` |

`UNIQUE (processo, id_movimento)` quando `id_movimento` não é vazio.
`CHECK (codigo_nacional IS NOT NULL OR codigo_local IS NOT NULL)` (escolha do XSD).

#### `judicial_documento`: conjunto "documentos" (só os metadados)

| Coluna | Tipo | MNI (`tipoDocumento`) |
|---|---|---|
| `processo_id` | FK, CASCADE | |
| `id_documento` | char(100) | `idDocumento` |
| `principal_id` | FK self, CASCADE, nulo | preenchido no `documentoVinculado` (o documento de cima) |
| `id_movimento` | char(50) | `idMovimento` (3.0) / `@movimento` (2.2.2) |
| `tipo_codigo` | int, nulo | `codigoTipoDocumento` (nacional) |
| `tipo_local` | char(20) | `codigoTipoDocumentoLocal` (base do `TipoDocumentoMarcado`) |
| `descricao` | char(500) | `descricao` |
| `rotulo` | char(50) | `outroParametro rotulo` (eproc, ex.: `DECDESPA1`) |
| `data_hora` | datetime, nulo | `dataHora` |
| `nivel_sigilo` | smallint, nulo | `nivelSigilo` |
| `mimetype` | char(100) | `conteudo/mimetype` / `@mimetype` |
| `encoding` | char(30) | `conteudo/encoding` |
| `tamanho` | bigint, nulo | `tamanhoConteudo` / `outroParametro tamanho` |
| `hash` | char(128) | `conteudo/hash/hash` (SHA-256 do tribunal) |
| `algoritmo_hash` | char(10) | `conteudo/hash/algoritmo` |
| `parametros` | JSON (lista nome/valor) | demais `outroParametro` |
| `ordem` | smallint | |

`UNIQUE (processo, id_documento)`. O conteúdo nunca é gravado aqui: o arquivo continua sendo da
ingestão, por usuário ([ingestao/0009](../../ingestao/docs/0009-arquivos-pertencem-ao-usuario.md)).

**Movimento ↔ documento sem FK**, de propósito: os dois conjuntos são atualizados de forma
independente (hashes diferentes). Uma FK obrigaria a regravar documentos sempre que os
movimentos mudam, e vice-versa. A associação é a do tribunal, pelos ids guardados nos dois lados
(`movimento.ids_documentos` e `documento.id_movimento`), e é montada na leitura pelo
`organizar_processo` que já existe.

### Os três conjuntos e os campos `incluir*`

| Conjunto (hash) | Tabelas que o conjunto substitui | MNI 3.0 `true` | MNI 2.2.2 `true` |
|---|---|---|---|
| Cabeçalho (`hashCabecalho`) | colunas do processo, `orgao_julgador` (*upsert*), assuntos, parâmetros, vínculos, deslocamentos, polos, partes, pessoas, representantes, representações, endereços | `incluirCabecalho` **e** `incluirPartes` | `incluirCabecalho` |
| Movimentações (`hashMovimentacoes`) | `movimento` | `incluirMovimentos` | `movimentos` |
| Documentos (`hashDocumentos`) | `documento` | `incluirDocumentos` | `incluirDocumentos` |

- `incluirPartes` acompanha o `incluirCabecalho`: os polos ficam dentro do cabeçalho, e o hash do
  eproc cobre partes e procuradores. Com o cabeçalho sem partes, a regravação apagaria as partes.
- `incluirEnderecos` segue a decisão de produto (hoje `false`), sempre enviado.
- `parametros incluirDescricoes=true` vai sempre que cabeçalho ou movimentos forem pedidos.
- Os campos dos conjuntos que não mudaram vão como `false` explícito.

### Sincronização

**Regra de ouro:** a gravação substitui **apenas os conjuntos pedidos**. Um conjunto que não
foi pedido nunca é tocado, mesmo que venha ausente da resposta. Por exemplo, uma resposta sem
movimentos porque `incluirMovimentos=false` não apaga os movimentos guardados.

**Primeira sincronização: o `consultarProcesso` primeiro, e o `consultarAlteracao` 5 s depois, em
segundo plano, só para capturar os hashes** (escolha do responsável pelo projeto). As duas
requisições nunca saem em sequência na mesma tela. A captura é a tarefa `judicial.capturar_hashes`,
na fila `ingestao` (o worker que já fala com os tribunais). Login e hash da senha ficam no cache sem
persistência, como na ingestão ([ingestao/0005](../../ingestao/docs/0005-acesso-ao-tribunal-pelo-worker.md)).
A mensagem da fila leva só o id do processo.

Consequência aceita: se o processo mudar no tribunal nesses 5 s, o hash capturado já é o novo, e
os dados guardados são os de antes. Essa mudança só aparece quando houver outra alteração no mesmo
conjunto, ou numa sincronização completa.

Fluxo em `views_processos.processo_dados` (`sincronizacao.acessar`), sempre pelo limitador
([ingestao/0016](../../ingestao/docs/0016-uma-requisicao-por-vez-ao-tribunal.md)), nunca em
paralelo:

```mermaid
flowchart TD
    A[Acesso ao processo] --> B{Gravado e com os três hashes?}
    B -- não --> D[consultarProcesso com os três conjuntos]
    D --> G[Grava os conjuntos, hashes vazios]
    G --> T[Agenda a captura: consultarAlteracao em 5 s, só grava os hashes]
    B -- sim --> E[consultarAlteracao]
    E --> F{Algum hash diferente do gravado?}
    F -- não --> H[Atualiza verificado_em]
    F -- sim --> I[consultarProcesso só com os conjuntos que mudaram]
    I --> J[Grava só esses conjuntos + os hashes novos deles]
    T --> K[Exibe a partir do banco]
    H --> K
    J --> K
```

1. **Primeira sincronização**, ou processo gravado sem algum hash (porque a captura falhou, por
   exemplo): `consultarProcesso` completo, que grava tudo com os hashes vazios e agenda a captura.
2. **Processo gravado com os três hashes:** ao ser acessado, só o `consultarAlteracao`. Se nada
   mudou, a tela é montada do banco sem mais nenhuma chamada. Se algo mudou, um `consultarProcesso`
   com `true` só nos `incluir*` dos conjuntos que mudaram.
3. **Gravação de um conjunto:** numa transação, com `select_for_update` no processo (duas abas
   não gravam ao mesmo tempo): apaga as linhas do conjunto, recria com `bulk_create` e grava o
   hash e o `*_sincronizado_em` desse conjunto. Substituir em vez de comparar é intencional: o MNI
   não dá identificador estável a partes, pessoas nem representantes.
4. **`consultarAlteracao` recusado ou sem hashes** (operação ausente no ambiente, ou processo
   sem procurador ativo no eproc): no acesso, segue-se direto para o `consultarProcesso` completo,
   sem agendar captura. Os hashes ficam vazios, e o próximo acesso volta ao passo 1.
   Na captura: nada é gravado, e o próximo acesso volta ao passo 1.
5. **Tribunal fora do ar ou timeout** no acesso de um processo já guardado: a tela mostra os
   dados locais com o aviso "não foi possível verificar atualizações (dados de dd/mm hh:mm)".
6. **Recusa** (`sucesso=false`, sem acesso): os dados guardados não são alterados, e a tela
   mostra a mensagem do tribunal, como hoje.
7. **Resposta grande demais** (`documentos_omitidos`): o conjunto de documentos não é gravado e
   o hash dele não é atualizado. O próximo acesso tenta de novo.
8. **Leitura completa:** cada versão (`v300.py`, `v222.py`) extrai os conjuntos inteiros para
   dataclasses neutros, já normalizados. A gravação (`judicial/sincronizacao.py`) não conhece
   versões do MNI. O cliente ganha `consultar_alteracao()`, e `envelope_consultar_processo()`
   passa a receber os conjuntos desejados no lugar de `incluir_documentos`.
9. Os modelos não são registrados no admin, como as credenciais e os avisos
   ([ingestao/0009](../../ingestao/docs/0009-arquivos-pertencem-ao-usuario.md)).

### Entrada pelos avisos pendentes

O `consultarAvisosPendentes` é a segunda porta de entrada dos processos. O `processo` de cada aviso
não basta para sincronizar: no MNI 3.0 é um `tipoCabecalhoProcessoSimples` (número, classe, órgão
julgador e `outroParametro`: rito, situação, autuação), sem partes, movimentos nem documentos. No
2.2.2 é o `tipoCabecalhoProcesso` completo.

> **Substituída** pela [0004](0004-validade-e-fila-de-sincronizacao.md): os processos dos avisos agora
> entram numa fila de sincronização em segundo plano. O registro leve continua.

Decisão (escolha do responsável pelo projeto): **registro leve, sem nenhuma requisição a mais.**
- Ao gravar os avisos (`judicial/avisos.py`), cada processo é registrado com o que o aviso traz, e
  o aviso passa a apontar para ele (`AvisoPendente.processo`). Vários avisos do mesmo processo geram
  um único registro.
- Nenhum conjunto é marcado como sincronizado e nenhum hash é gravado. O primeiro acesso ao
  processo cai no passo 1 do fluxo: consulta completa e captura dos hashes 5 s depois.
- Um processo já sincronizado não é alterado pelo aviso, porque os dados dele são mais completos.
- O registro acontece fora da transação dos avisos. Uma falha nele não custa avisos, que o tribunal
  não entrega de novo.
- Se a consulta completa do primeiro acesso falhar, a tela mostra o erro, e não o registro leve como
  se fosse "dados guardados".
- Avisos recebidos antes de o processo existir ganham o vínculo quando o processo é gravado.

Alternativas descartadas: sincronizar em fila todos os processos novos dos avisos (com 50 avisos,
cerca de 100 requisições seguidas ao tribunal: risco de banimento do IP) e não registrar nada até o
aviso ser aberto (o processo não existiria no banco até ser acessado).

## Alternativas consideradas

- **Processo compartilhado entre usuários** (chave `ambiente, numero`): uma consulta serviria a
  todos. Descartada: os dados gravados seriam os que o último usuário pôde ver, e um usuário
  sem acesso ao segredo de justiça leria partes e dados pessoais liberados para outro. É o mesmo
  motivo da [ingestao/0009](../../ingestao/docs/0009-arquivos-pertencem-ao-usuario.md).
- **Cadastro global de pessoas e advogados** (deduplicação por CPF/OAB entre processos): daria
  "todos os processos desta pessoa" direto por FK. Descartada pelo mesmo vazamento entre
  processos, e porque os dados mudam de processo para processo (endereços, nome usado). A busca
  entre processos continua possível pelos índices de `documento_principal` e `inscricao_oab`.
- **Representante como filho da parte** (uma linha por `<advogado>`): fiel ao XML e mais simples,
  mas duplica o advogado em cada parte e impede saber que é a mesma pessoa. Descartada em favor
  de `representante` + `representacao`.
- **Partes direto no processo, com o polo como coluna:** menos uma tabela, mas a descrição do
  polo dada pelo tribunal (`desTipoParteAT` = AUTOR, INVESTIGADO…) ficaria repetida em cada parte.
- **Tudo num `JSONField`:** trivial de gravar, mas sem integridade, sem constraints e sem
  consulta eficiente por parte ou advogado. O XML original já cumpre o papel de "tudo".
- **Tabelas para prioridades, outros números e magistrados:** são listas de textos, sem
  atributos e sem uso previsto em junções. Ficam em `JSONField`. Se surgir a busca "processos
  em que o magistrado X atuou", vira tabela.
- **Comparar e atualizar linha a linha (*diff*):** preservaria os ids das linhas, mas sem
  identificador estável no MNI o casamento seria heurístico e sujeito a erro.
- **Hash calculado pelo EloJudicial** (SHA-256 do XML recebido): só evita regravar *depois* de
  baixar o processo inteiro. Não economiza nenhuma chamada ao tribunal. Substituído pelos hashes
  do `consultarAlteracao`.
- **Só movimentos novos, com `dataInicial`** = data do último movimento guardado: a resposta
  seria menor, e é coerente com o hash do eproc (que só muda com evento novo). Mas a gravação
  passaria a acrescentar em vez de substituir, e um evento antigo editado ou excluído nunca seria
  corrigido. Fica como otimização futura, se processos com milhares de eventos pesarem.
- **Verificar em segundo plano (Celery) e exibir os dados locais na hora:** a tela abriria mais
  rápido, mas mostraria dados possivelmente desatualizados sem o usuário saber. Fica para depois,
  se a espera do `consultarAlteracao` incomodar.
- **FK entre movimento e documento:** ver "Movimento ↔ documento sem FK" acima.

## Consequências

- **A tela passa a ler do banco.** Os modelos são convertidos para os dataclasses de exibição
  que já existem (`Processo`, `Polo`, `Movimento`, `Documento`…), e os templates não mudam.
- **Menos carga no tribunal:** o acesso a um processo sem novidade custa um `consultarAlteracao`
  no lugar de um `consultarProcesso` completo. O primeiro acesso, e todo acesso com novidade,
  custa uma requisição a mais, com o intervalo do limitador (2 s) de espera.
- Os parsers passam a extrair muito mais campos: os testes de `test_processos.py` e
  `test_mni222.py` precisam de fixtures com pessoas completas, partes relacionadas, vários
  representantes, `historicoDeslocamento` e respostas parciais (só movimentos, só documentos).
  Também precisam de fixtures do `consultarAlteracao` nas duas versões.
- **A validar em produção:** que o eproc do TJTO respeita cada `incluir*` isoladamente
  (`incluirCabecalho=false` devolve só o número; `incluirMovimentos=false` devolve sem
  movimentos). A homologação não tem documentos (ver a memória do projeto), e os outros sistemas
  (PJe, e-SAJ, Projudi) e o MNI 2.2.2 de cada tribunal precisam da mesma conferência, inclusive
  se implementam o `consultarAlteracao`.
- Cada usuário tem a sua cópia do processo. Dois promotores no mesmo processo geram duas cópias.
- Os dados refletem a **última consulta**: não há histórico das partes. Se for preciso saber
  quando alguém entrou ou saiu do processo, é necessária uma nova decisão (tabela de alterações).
- Se o usuário perder o acesso ao processo, os dados antigos continuam guardados até uma
  política de retenção, que ainda não existe (ver as decisões em aberto da ingestão).
- `LoteIngestao` pode ganhar a FK para `processo`, e o `documento.hash` (SHA-256 do tribunal)
  pode ser comparado ao SHA-256 da ingestão para evitar baixar de novo um arquivo igual.

## Decisões em aberto

- **Endereços:** o EloJudicial pede `incluirEnderecos=false`, e o eproc respeita o parâmetro
  (`ConsultarProcesso.class.php`). Com ele ligado, como no exemplo real, chegam vários endereços
  por pessoa e por advogado, inclusive telefones. Ligar o parâmetro é uma decisão de produto e de
  LGPD (minimização de dados pessoais). A tabela já fica pronta para isso.
- **Intervalo mínimo entre verificações:** todo acesso a um processo gravado chama o
  `consultarAlteracao`. Recarregar a página várias vezes gera uma chamada por vez, espaçadas pelo
  limitador (2 s). Se isso pesar, pode-se pular a verificação quando `verificado_em` tiver menos de
  1 minuto.
- **Guardar `xml_cabecalho`:** recomendado, para reprocessar quando a leitura melhorar, como já
  se faz com os avisos. O conteúdo pessoal é o mesmo das tabelas.
