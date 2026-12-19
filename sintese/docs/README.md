# Decisões do módulo de síntese

Registro das decisões de arquitetura e de produto do módulo `sintese` (ADR), no mesmo formato
das [decisões da ingestão](../../ingestao/docs/README.md): uma decisão registrada não é apagada
nem reescrita. Se mudar, uma nova decisão a substitui.

O plano de implementação, com os marcos, as regras (R1–R15) e as decisões de produto, está em
[planos/sintese.md](../../planos/sintese.md).

O fluxo completo da síntese (da solicitação à revisão do dono), em diagramas, está em
[fluxo-da-sintese.md](fluxo-da-sintese.md).

## Índice

| Nº | Decisão | Status | Data |
|----|---------|--------|------|
| [0001](0001-pipeline-da-sintese.md) | Pipeline da síntese: etapas determinísticas e etapas com LLM, em map-reduce | Aceita | 2026-12-04 |
| [0002](0002-fan-in-por-contador-no-banco.md) | Fan-in por contador no banco, sem `chord` | Aceita | 2026-12-04 |
| [0003](0003-confirmacao-como-estado-persistido.md) | Confirmação do dono como estado persistido, sem motor de workflow | Aceita | 2026-12-04 |
| [0004](0004-escopo-ingeridos-mais-metadados.md) | Escopo: documentos ingeridos + metadados completos do processo | Aceita | 2026-12-04 |
| [0005](0005-identidade-e-numero-do-evento.md) | Identidade pelo `id_documento`; número oficial do evento pelo `idMovimento` | Aceita | 2026-12-04 |
| [0006](0006-cache-por-usuario-e-retrato-do-perfil.md) | Cache das extrações por usuário e por retrato do perfil | Aceita | 2026-12-04 |
| [0007](0007-teto-de-sigilo-com-zdr.md) | Teto de sigilo ≤ 2 só para perfis com ZDR + deny, com falha fechada | Aceita | 2026-12-04 |
| [0008](0008-llm-pelo-openrouter-com-perfis-por-etapa.md) | LLM só pelo `openrouter`, um perfil por etapa, esquema de saída fora do prompt | Aceita | 2026-12-04 |
| [0009](0009-acompanhamento-visual-das-etapas.md) | Acompanhamento visual das etapas, peça por peça (em processamento marcado no cache) | Aceita | 2026-12-08 |
| [0010](0010-preparada-refeita-apos-nova-ingestao.md) | Execução preparada é refeita quando documentos são ingeridos depois da preparação | Aceita | 2026-12-09 |
| [0011](0011-documento-da-sintese-confirmada.md) | Documento da síntese confirmada em Markdown e PDF, gerado na hora pelo fpdf2 | Aceita | 2026-12-10 |
| [0012](0012-perspectiva-escolhida-pelo-usuario.md) | Perspectiva da síntese escolhida pelo usuário entre as partes do processo | Aceita | 2026-12-10 |
| [0013](0013-juncao-das-faixas-de-um-documento.md) | Junção das extrações de um documento dividido em faixas de páginas | Aceita | 2026-12-10 |
| [0014](0014-perspectiva-como-ponto-de-vista.md) | Perspectiva como ponto de vista: pendências, obrigações e riscos da parte escolhida (substitui em parte a 0012) | Aceita | 2026-12-10 |
| [0015](0015-perspectiva-pelo-polo-e-riscos-por-regras.md) | Perspectiva pelo polo; riscos por regras, só na Olhadinha (decide os pontos em aberto da 0014) | Aceita | 2026-12-10 |
| [0016](0016-decisoes-da-olhadinha.md) | Decisões de produto da Olhadinha: polo nos itens, intimações, quadro não editável, vigência ampla | Aceita | 2026-12-10 |
| [0017](0017-temperatura-do-perfil-de-analise.md) | Temperatura e limite de saída do perfil de análise das peças | Aceita | 2026-12-10 |
| [0018](0018-documentos-da-ultima-ingestao.md) | A última ingestão terminada define os documentos da síntese | Aceita | 2026-12-10 |
| [0019](0019-referencia-a-anexo-do-mesmo-evento.md) | A análise aceita referência a anexo do mesmo evento | Aceita | 2026-12-10 |
| [0020](0020-citacao-literal-por-letras-e-numeros.md) | A citação literal é conferida pelas letras e números | Aceita | 2026-12-10 |
| [0021](0021-vigencia-ampliada-e-situacao-do-processo.md) | Vigência ampliada das decisões (movimentos, leitura das peças, recursos) e situação do processo | Aceita | 2026-12-10 |
| [0022](0022-intimacoes-pendentes-na-execucao.md) | Intimações pendentes do dono copiadas para a execução, ligadas ao polo | Aceita | 2026-12-10 |
| [0023](0023-quadro-da-olhadinha.md) | Quadro da Olhadinha gerado na exibição, perguntas 1 a 4 | Aceita | 2026-12-10 |
| [0024](0024-perguntas-5-e-6-e-recorte-pelo-polo.md) | Perguntas 5 e 6 da Olhadinha e o recorte pelo polo | Aceita | 2026-12-10 |
| [0025](0025-linguagem-simples-e-glossario-da-olhadinha.md) | Linguagem simples e glossário da Olhadinha | Aceita | 2026-12-10 |
| [0026](0026-verificacao-da-olhadinha-e-escore-v4.md) | Verificação dos polos e da Olhadinha, escore versão 4 | Aceita | 2026-12-10 |
| [0027](0027-gabarito-da-olhadinha-fora-do-git.md) | Gabarito da Olhadinha: conferência por comando, casos reais fora do git | Aceita | 2026-12-10 |
| [0028](0028-ajustes-da-primeira-medicao-da-olhadinha.md) | Ajustes da primeira medição da Olhadinha com processos reais | Aceita | 2026-12-10 |
| [0029](0029-audiencia-marcada-pelas-movimentacoes.md) | Audiência marcada pelas movimentações do tribunal | Aceita | 2026-12-10 |
| [0030](0030-gabarito-com-casos-reais-e-de-exemplo.md) | Gabarito da Olhadinha: três casos reais e o resto por casos de exemplo | Aceita | 2026-12-10 |
| [0031](0031-modo-degradado-linha-do-tempo.md) | Modo degradado: a linha do tempo sem IA, por escolha e como reserva | Aceita | 2026-12-11 |
| [0032](0032-replay-com-o-retrato-gravado.md) | Replay de uma execução com o retrato gravado dos perfis | Aceita | 2026-12-11 |
| [0033](0033-atualizacao-recompondo-da-fase-afetada.md) | Atualização da síntese: documentos novos pela tela do processo e recomposição a partir da fase afetada | Aceita | 2026-12-11 |
| [0034](0034-avaliacao-com-casos-sinteticos.md) | Avaliação da síntese com casos sintéticos, gerados com o modelo de verdade só sob pedido | Aceita | 2026-12-11 |
| [0035](0035-vigencia-do-termo-que-decide-e-situacao-precisa.md) | Termo de audiência que decide tem vigência, a situação genérica cede à precisa, e regra nova não reaproveita fase | Aceita | 2026-12-11 |
| [0036](0036-mp-que-nao-e-parte-e-data-da-audiencia.md) | Intimações ao MP que não é parte em grupo próprio; data, hora e local da audiência marcada | Aceita | 2026-12-11 |
| [0037](0037-trechos-da-fase-de-cumprimento.md) | Fase de cumprimento em trechos: marcos da execução penal e divisão por tamanho | Aceita | 2026-12-11 |
| [0038](0038-peca-que-trata-do-contexto-do-processo.md) | Peça que trata do contexto do processo não é ligação indeterminada | Aceita | 2026-12-11 |
| [0039](0039-peca-sobre-ato-excluido-nao-vai-ao-modelo.md) | Peça sobre ato excluído ou cancelado é contexto, resolvida sem o modelo | Aceita | 2026-12-11 |
| [0040](0040-documentos-citados-e-nao-ingeridos.md) | Documentos citados por peças lidas e não ingeridos: aviso preciso e ingestão sugerida | Aceita | 2026-12-11 |
| [0041](0041-prompt-do-mapear-reescrito.md) | Prompt padrão do sintese-mapear reescrito, campo a campo | Aceita | 2026-12-11 |
| [0042](0042-prompt-do-vincular-reescrito.md) | Prompt padrão do sintese-vincular reescrito: hierarquia de decisão e desempate | Aceita | 2026-12-11 |
| [0043](0043-prompt-do-narrar-reescrito.md) | Prompt padrão do sintese-narrar reescrito; fechamento e ressalvas fora da conferência de ordem | Aceita | 2026-12-11 |
| [0044](0044-prompt-do-consolidar-reescrito.md) | Prompt padrão do sintese-consolidar reescrito; o efeito lido no texto é sempre registrado | Aceita | 2026-12-11 |
| [0045](0045-temperatura-por-etapa.md) | Temperatura por etapa: zero na extração, ligação e estado; 0,15 na redação | Aceita | 2026-12-11 |
| [0046](0046-ligacao-sugere-ingerir-documento-nao-ingerido.md) | A ligação pela IA sugere ingerir o documento não ingerido a que a peça responde | Aceita | 2026-12-14 |
| [0047](0047-cache-das-analises-sem-validade-por-tempo.md) | Cache das análises sem validade por tempo: a chave já cobre texto e configuração do perfil | Aceita | 2026-12-14 |
| [0048](0048-ordem-dos-documentos-do-evento-pelo-modelo.md) | O modelo de IA ordena os documentos de cada evento antes da indexação (exceção à R2 dentro do evento) | Aceita | 2026-12-14 |
| [0049](0049-resultado-de-cada-referencia.md) | Cada referência da peça leva o resultado do seu comando; "aprecia" é decidir | Aceita | 2026-12-14 |
| [0050](0050-pagina-do-trecho-corrigida.md) | Trecho literal em outra página: a página é corrigida, não a resposta recusada | Substituída em parte por 0053 | 2026-12-14 |
| [0051](0051-anexo-depois-do-principal-na-ordem-do-evento.md) | Na ordem do evento, o anexo fica logo depois do documento que o juntou | Aceita | 2026-12-15 |
| [0052](0052-referencia-que-decide-prevalece.md) | A referência que decide prevalece; "indeterminado" na referência volta ao resultado da peça | Aceita | 2026-12-15 |
| [0053](0053-pagina-corrigida-so-para-trecho-unico.md) | A página do trecho só é corrigida quando o trecho aparece uma vez no texto enviado (substitui em parte a 0050) | Aceita | 2026-12-15 |
| [0054](0054-esforco-de-raciocinio-no-mapear.md) | Nível de esforço "high" no perfil de mapear, no lugar do teto de raciocínio, que o Haiku 5.5 ignora | Aceita | 2026-12-18 |
| [0055](0055-arvore-da-tpu-pelo-modulo-tpu.md) | A árvore da TPU vem do módulo tpu, atualizado a partir do SGT do CNJ pelo admin (substitui em parte a S6) | Aceita | 2026-12-18 |
| [0056](0056-leitura-vazia-lida-de-novo.md) | Leitura vazia do MAP: pedida de novo uma vez, aceita com ressalva se o modelo insistir, e avisada (`leitura_vazia`) | Aceita | 2026-12-18 |
| [0057](0057-anexo-complementa-a-peca.md) | O anexo (vinculado pelo tribunal ou documento de apoio no mesmo evento) complementa a peça que o juntou | Aceita | 2026-12-18 |
| [0058](0058-candidatos-do-evento-citado-primeiro.md) | Na ligação pelo modelo, os documentos dos eventos citados no texto vêm primeiro entre os candidatos | Aceita | 2026-12-18 |

## Decisões em aberto

As decisões de produto pendentes (D3 a D8) estão na seção 9 do
[plano](../../planos/sintese.md). Pontos levantados durante a implementação entram aqui.

- **Sigilo dos movimentos** (S1.5, 2026-12-05): o eproc do TJTO nunca informa o nível de sigilo dos
  movimentos (2119 de 2119 vazios no desenvolvimento), e informa sempre o dos documentos. A falha
  fechada da [0007](0007-teto-de-sigilo-com-zdr.md) vale para os documentos (sem nível, bloqueados);
  o movimento sem nível entra no índice, e só o com nível acima do teto aparece como "evento sigiloso".
  Confirmado pelo responsável em 2026-12-05.
- **Complementos dos eventos no índice** (S1.5): "Movimentado por:" e "Responsável:" (nomes de
  servidores, advogados e magistrados) ficam fora (`dados/indice.toml`), pela minimização do plano.
  "Refer. ao Evento N" e prazos ficam: servem à vinculação (S5). Confirmado em 2026-12-05.
- **Tabelas em TOML**, não YAML: o `tomllib` é da biblioteca padrão; o PyYAML seria dependência nova
  ([ingestao/0012](../../ingestao/docs/0012-versoes-das-dependencias.md)). Confirmado em 2026-12-05.
- **Tipos decisórios** (`dados/tipos_decisorios.toml`): provisórios até o C3, reconhecidos pela
  descrição do tipo informada pelo tribunal (no eproc, o `tipo_codigo` é o código local).
- **Enums da extração** (S4, `esquemas.ExtracaoPeca`): tipos de ato, autores, resultados e relações
  entre peças são provisórios até o C3. Mudar um valor é subir `VERSAO_EXTRACAO_PECA`; as extrações
  antigas deixam de ser reaproveitadas. Validados no C3 em 2026-12-05 (versão 2), para todas as
  competências judiciais; o significado dos valores menos óbvios vai na descrição do esquema, não no
  prompt do perfil.
- **Falha parcial do MAP** (S4, `execucao.concluir_mapeamento`): peça de natureza bloqueante
  (`dados/naturezas_bloqueantes.toml`: sentença, acórdão) sem análise derruba a execução; as demais viram o
  alerta `peca_nao_analisada` (aviso) e a execução segue. Também falha se nenhuma peça analisável foi
  analisada. Validado no C3 (2026-12-05), que estendeu o bloqueio à preparação: sentença ou acórdão não
  ingerido, acima do teto de sigilo ou sem texto leva a execução a FALHOU já em `preparar`, com o alerta
  `peca_essencial_indisponivel` (erro). Não adotado: bloquear também pelo ramo 193 (Julgamento) da TPU.
- **Escalonamento do MAP** (S4): quando o `sintese-mapear` esgota as novas tentativas de esquema, a
  unidade é tentada uma vez no perfil opcional `sintese-mapear-reforco` (mesmas instruções, outro
  modelo), se ele existir. Não por identificador de modelo: o plano proíbe pedir à LLM fora de perfil.
- **Cache sem o índice** (S4): a chave da [0006](0006-cache-por-usuario-e-retrato-do-perfil.md) não
  inclui o índice, para a análise sobreviver a documentos novos. Uma extração reaproveitada pode citar
  documento que saiu do processo; a vinculação (S5) confere as referências de novo contra o índice da
  execução.
- **Extracao só guarda as válidas** (S4): as falhas ficam em `MapeamentoUnidade` (por execução), para
  não bloquearem pela restrição de unicidade uma nova tentativa numa próxima execução.
- **Fases pela TPU** (C3, 2026-12-05, `dados/tpu_fases.toml`): o plano previa `Movimento.codigo_nacional`,
  mas o eproc do TJTO manda todo movimento como local (0 de 2119 com código nacional no desenvolvimento);
  o código TPU vem em `codigo_pai_nacional` (2119 de 2119). A S6 usa o nacional quando houver e, senão, o
  pai nacional; a árvore da TPU (download público do PDPJ) entra no repositório para os códigos valerem
  com os descendentes. Citação não é marco: o eproc manda toda "Ciência" com os códigos de citação
  eletrônica (12287, 12288). Reabertura volta à fase inicial da classe; a classe ANPP começa em
  cumprimento; instrução separada da postulação. Escolhas do responsável.
- **Regras de vínculo** (C3, 2026-12-05, `dados/regras_vinculo.toml`): quatro camadas (estrutural do eproc,
  extração, regras processuais que só propõem, resíduo por LLM). A estrutural segue os "Refer. ao(s)
  Evento(s)" dos complementos, atravessando intimações sem documento (até 3 saltos); no desenvolvimento,
  958 referências e 1226 eventos citados, todos existentes e anteriores. Regex do PJe adiada até haver
  processo do PJe para conferir (R3).
- **Vinculação** (S5, 2026-12-07; `vinculos.py`, camadas 1–3, sem LLM; `residuo.py`, camada 4): a
  camada 4 saiu de `vinculos.py` para `residuo.py`, para as camadas determinísticas ficarem fora da regra de
  exceção do teste de arquitetura (R1). Os complementos dos eventos não são copiados para o retrato: o
  `MovimentoAnalisado` guarda só os números dos eventos citados (e só os anteriores) e o código TPU
  (`codigo_tpu`: o nacional ou, no eproc, o pai nacional). Escolhas da implementação, a conferir:
  - a origem é a peça principal do evento (o primeiro documento não formal); documento formal nunca é
    origem. Como destino, o formal serve de elo quando o evento dele cita outro e, quando não cita, ele
    mesmo é o destino: é o que dá "certidão do mandado devolvido cumpre o mandado" (no desenvolvimento,
    "Expedido Mandado" e "Expedida intimação" nunca trazem "Refer.");
  - a regra processual (camada 3) confirma qualquer vínculo das camadas 1–2 com o mesmo destino (só
    acrescenta a evidência); sem confirmação, o destino vai primeiro na lista de candidatos da camada 4;
  - vão à camada 4 só as peças analisadas pelo MAP (o texto vai ao modelo) que não têm vínculo e têm
    alguma peça anterior. O modelo vê o começo da peça (a primeira unidade analisada) e, de cada
    candidato, a linha do índice e o resumo da extração. A resposta tem, além de `vinculado` e
    `indeterminado`, `sem_vinculo` (a peça não se refere a peça anterior, como a inicial), que não vira
    alerta; `indeterminado` vira o alerta `vinculo_indeterminado` (aviso) e a falha da chamada, o mesmo
    alerta como informação. A vinculação nunca derruba a execução;
  - a camada 4 não tem cache entre execuções (a 0006 é só das extrações): cada execução paga de novo as
    peças sem vínculo;
  - sem vínculo pelo documento principal (anexos): nenhum processo do desenvolvimento tem anexos (D7).
- **Vigência** (S5, 2026-12-07, `dados/vigencia.toml`): só pelo recurso, escolha do responsável. Decisão
  recorrida fica com recurso pendente; o julgamento do recurso a deixa reformada, parcialmente reformada ou
  mantida, pelo resultado da extração. Revogação, reconsideração e embargos ficam para a S7. Escolhas da
  implementação: aceitam-se como "recorre" também `impugna` e o `responde` do vínculo estrutural, e como
  "aprecia" também o `responde` estrutural, porque o tipo padrão do "Refer." é `responde`.
- **Autos apartados** (S5): adiados para a S8 (verificação), por escolha do responsável em 2026-12-07.
- **Fases** (S6, 2026-12-07; `fases.py`, `dados/tpu/`; a árvore em arquivos foi substituída pela [0055](0055-arvore-da-tpu-pelo-modulo-tpu.md)): calculadas na preparação, junto com o retrato,
  porque dependem só dos metadados (classe, movimentos e tipos de documento) e não da LLM nem dos vínculos.
  A árvore da TPU fica no repositório em TSV (código, pai, situação, nome), gerada por
  `manage.py gerar_tpu` a partir do download público do PDPJ, sem acesso à rede no comando. O download de
  2026-12-07 traz itens até 2026-11-05, mais novo que a versão 2025-09-11 em que a tabela foi montada no
  C3; todos os códigos da tabela continuam na árvore (um teste confere). Escolhas da implementação:
  vale o ancestral mais próximo que estiver na tabela; marco no primeiro evento substitui a fase da
  classe; dois marcos no mesmo evento, vale o primeiro; documento sem evento cai na última fase. No
  desenvolvimento (190 processos): inquérito → investigação; ação penal → postulação → instrução; três
  processos reativados depois da baixa voltam à fase inicial da classe.
- **Consolidação** (S7, 2026-12-07; `consolidacao.py` com LLM, `estado.py` e `montagem.py` sem LLM): o
  estado tem cinco listas (pedidos, determinações, medidas, obrigações ou condenações, questões em aberto),
  escolhidas pelo responsável em 2026-12-07; cada item tem chave estável, situação válida para a categoria
  (`esquemas.SITUACOES_POR_CATEGORIA`), os documentos e o histórico por fase. Escolhas da implementação:
  - a LLM devolve só o delta (itens novos e mudanças por chave); o código confere (chave nova não repete,
    situação válida, documento existente e não posterior à fase; mudança citando peça da própria fase) e
    aplica. As decisões não são itens: a vigência da S5, calculada até o fim de cada fase, vai no estado e
    no contexto, e prevalece;
  - ao modelo vão as extrações do MAP (tipo, autor, resultado, resumo, itens), os vínculos e a vigência das
    peças da fase, e o resumo das peças anteriores ligadas a elas pelo grafo; o texto bruto das peças não vai;
  - fase sem peça analisada não chama a LLM: repete o estado e lista as peças; falha do delta derruba a
    execução (as fases seguintes dependem dele); falha da narrativa (sem citação em algum parágrafo,
    citação inexistente ou posterior à fase) vira a lista das peças com o alerta `narrativa_automatica`;
  - as fases rodam uma de cada vez (`consolidar_fase`, encadeada em `on_commit`); a versão 1 da síntese
    sai de `templates/sintese/sintese.md`, com a situação atual só do estado final e as citações ainda como
    `[doc:<id>]` (a tela da S9 as troca pelo número do evento);
  - sem cache da consolidação entre execuções; sem limite de tamanho do contexto de uma fase (uma fase
    com centenas de peças pode passar do contexto do modelo: medir antes de dividir).
- **Citação para o usuário** (2026-12-07, pedido do responsável): o texto que o usuário lê nunca traz o
  `id_documento`. A síntese montada cita "[evento 8.1, 0008_001_DECDESPA1]": o evento e o nome do arquivo
  como a ingestão o grava (`ArquivoIngerido.nome_ordenado`), também para documentos não ingeridos. Os
  motivos de falha e os alertas passam pela mesma troca (`montagem.sem_ids`). O `[doc:<id>]` continua só
  nos registros internos e nas mensagens ao modelo (identidade, [0005](0005-identidade-e-numero-do-evento.md)).
- **Verificação** (S8, 2026-12-07; `verificacao.py`, sem LLM; `dados/verificacao.toml`, provisório até o
  C4): roda ao fim da consolidação, antes da montagem, para os alertas entrarem no texto. As regras do plano
  que nascem antes ficam onde nascem (retrato, unidades, MAP, vinculação); `falha_extracao` é o
  `peca_nao_analisada` do MAP. As novas conferem a saída da LLM pelas citações e situações, sem listas de
  palavras: `citacao_inexistente` (erro), `citacao_natureza_incompativel` (pedido decidido citando só peça
  que não é ato do juízo), `contradicao_resultado` (pedido decidido ao contrário do resultado da extração
  da decisão citada; não vale para decisão que, na mesma fase, leva pedidos a situações diferentes: no 189,
  a decisão do evento 26.1 indeferiu a absolvição sumária e deferiu o prosseguimento),
  `omissao_ato_decisorio` (decisão analisada que a narrativa da fase não cita), `vigencia_incorreta` (erro;
  estado final diferente da vigência calculada), `ordem_narrativa` (parágrafo que volta a peça anterior à
  do parágrafo precedente) e `insumo_baixa_qualidade` (unidade analisada com página sem texto aproveitável).
  Escore: 100 menos 20 por erro e 5 por aviso (versão 1, gravada na execução).
- **Autos apartados** (S8, 2026-12-07, escolha do responsável): todo processo vinculado (MNI) vira um
  alerta `autos_apartados` de informação, com o número e o código do vínculo; não pesa no escore.
- **Confirmação do dono e telas** (S9, 2026-12-07): "Gerar síntese" (botão por template tag nas telas do
  processo e do lote, que só carregam a tag) cria a execução, fixa os perfis e prepara na fila; PREPARADA
  espera a aprovação da estimativa de custo (preços do catálogo, para mais, descontando as unidades já no
  cache; tokens por etapa provisórios em `llm.py`) e mostra as decisões não ingeridas. Aprovar é a
  transição PREPARADA → MAPEANDO, com o autor gravado. CONSOLIDADA = aguardando revisão; a decisão
  (`DecisaoGate`: confirmar, editar, rejeitar com comentário obrigatório, descartar) vale para a versão que
  o usuário viu (controle otimista: outra versão no meio é recusada). Editar cria nova versão e continua
  pedindo confirmação. Estados finais: CONFIRMADA, REJEITADA, DESCARTADA. Porta única para usos futuros:
  `execucao.sintese_confirmada(usuario, processo)`. A síntese é mostrada por um conversor próprio do
  subconjunto de Markdown do template (sem dependência nova; escapa tudo antes), com as citações
  "[evento N.S, arquivo]" como links para o texto extraído (ou o original) pela ingestão.
- **Trecho literal na virada de página** (2026-12-07, execução 205): a frase que começa no fim de uma página e
  termina na seguinte, com a numeração impressa ("Página 16 de 16") no meio, é cópia literal. A conferência
  (`mapeamento.Paginas.confere`, também usada pelo resíduo) aceita o trecho na página indicada ou atravessando
  a virada dela, desconsiderando a numeração impressa; o trecho precisa tocar a página indicada. Antes, duas
  sentenças falharam três vezes cada por isso e derrubaram a execução.
- **Escore v2 e contradição** (2026-12-07, execução 206): `decisao_nao_ingerida` não pesa no escore (mede a
  entrada, já mostrada na estimativa; 15 despachos não ingeridos zeravam o escore). `contradicao_resultado` só
  quando todas as decisões citadas com resultado contrariam a situação do pedido: o item pode citar a decisão
  que deferiu e uma posterior que decidiu outra coisa (progressão deferida no evento 89.1; regressão no 127.1,
  que indeferiu a justificativa da falta grave). A seco na 206: escore de 0 para 75.
