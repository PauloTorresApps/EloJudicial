# O que falta concluir

Situação em 2026-12-11. Ponto de partida para retomar o trabalho em qualquer computador.

Cada item diz **o que é**, **por que importa**, **o que precisa vir de você** e **o que acontece depois**. Os itens
estão agrupados pelo tipo de providência: decisão, material, autorização de gasto e teste no tribunal. A seção F
reúne o que pode ser feito sem você.

---

## Onde paramos

- **Síntese** ([sintese.md](sintese.md)): etapas S0 a S11 prontas. Falta o C4 (item B1). As decisões estão em
  [sintese/docs](../sintese/docs/README.md), até a ADR 0035.
- **Olhadinha** ([olhadinha.md](olhadinha.md)): implementada (E1 a E9). Em 2026-12-11 entraram o grupo do MP que
  não é parte, a data e o local da audiência marcada e o "conforme a movimentação do evento N" (ADR 0036).
  "Abrir prazo" fica no pedido de dilação, e outros tribunais seguem adiados (`judicial/0020`).
- **Avaliação com casos fictícios**: os 8 casos conferem (ADRs 0034 e 0035). Para rodar de novo:
  `docker compose exec -T web python manage.py avaliar_sintese` (sem custo) ou com `--gerar` (gasta).
- **Testes**: 981, todos verdes (`docker compose exec -T web python manage.py test`).

---

## A. Precisa de uma decisão sua

### A1. Marcos que dividem as fases da execução penal (proposta aguardando aprovação)
- **O que é:** hoje, um processo de execução penal fica quase inteiro numa fase só, "Cumprimento e execução". No
  5000976-87.2013.8.27.2733, essa fase foi do evento 1 ao 146, e a narrativa deixou decisões de fora porque o
  trecho era grande demais.
- **Proposta:** dentro da fase de cumprimento, cada decisão abaixo abre um trecho novo, com a sua própria
  redação. Os códigos são da tabela do CNJ, e o trecho leva o nome do marco, por exemplo "Cumprimento e execução
  (desde a progressão de regime, evento 89)".

  | # | Marco | Código TPU | No 5000976 |
  |---|---|---|---|
  | 1 | Progressão de regime concedida | 1002 | evento 89 |
  | 2 | Regressão de regime | 1014 | eventos 111 e 127 |
  | 3 | Unificação e soma de penas; unificação de execuções | 12144, 12736 | — |
  | 4 | Livramento condicional concedido / revogado | 819 / 1004 | — |
  | 5 | Suspensão condicional da pena (sursis) concedida / revogada | 1017 / 1016 | — |
  | 6 | Prisão domiciliar concedida | 12148 | — |
  | 7 | Conversão da pena (ex.: restritiva em privativa) | 821 | — |
  | 8 | Indulto / comutação concedidos | 11554 / 11415 | — |
  | 9 | Extinção da pena ou da punibilidade (cumprimento, indulto, prescrição) | 973 e filhos | — |

  Ficam **dentro** do trecho, sem abrir outro: homologação de cálculo, remição e detração, saídas temporárias,
  trabalho externo, transferências, audiência de justificação e decretação de prisão.
- **Duas perguntas que acompanham a lista:**
  1. **Extinção (item 9):** hoje ela abre um novo ciclo de "Julgamento" dentro da execução, porque o código fica
     sob "Julgamento" na tabela do CNJ. A proposta é que ela abra um trecho do próprio cumprimento.
  2. **Trecho longo sem marco:** no 5000976, o trecho do evento 1 ao 88 continuaria grande. Proposta: quando um
     trecho passar de um limite (por exemplo, 40 eventos com peças), ele é dividido por tamanho, com o nome
     "(continuação)".
- **Depois da aprovação:** implemento, sem custo, e, com a sua autorização (gasta pouco), gero de novo o 5000976
  para comparar com as execuções 206 e 212.

### A5. Decisões antigas de infraestrutura (ADR `judicial/docs/0004`)
Ficaram em aberto desde o começo, e nenhuma bloqueia o uso atual:
- uma fila própria para a sincronização dos processos, para não disputar com outras tarefas;
- o servidor web com mais de uma tarefa ao mesmo tempo (gunicorn com threads);
- a ingestão de documentos ceder a vez às telas, quando o tribunal está lento;
- quantas partes mostrar na lista de processos.
- **O que preciso de você:** dizer se algum desses incomoda no uso. O que não incomoda pode ficar como está.
  (Ainda sem resposta.)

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

---

## D. Precisa de teste no tribunal real (eproc do TJTO)

Itens que funcionam em homologação, mas ainda não foram vistos em produção. Devem ser testados em uso normal,
**sem disparar muitas consultas seguidas**:
- abertura de prazo;
- fila de sincronização dos processos;
- Painel e intimações urgentes;
- nomes sequenciais dos arquivos baixados (ADR `ingestao/0023`);
- reingestão sem baixar de novo o que já foi baixado (ADR `ingestao/0025`): ingerir um documento, depois ingerir
  de novo junto com outro, e confirmar que o primeiro aparece pronto na hora.

**O que preciso de você:** usar essas funções no dia a dia e me contar o que estranhar.

---

## E. Limitações conhecidas (sem ação imediata)

- A estimativa de custo da atualização não desconta o que será reaproveitado: ela sempre mostra um valor maior
  que o real.
- No modo "só a linha do tempo", sem a leitura da IA, despachos e termos de audiência aparecem como decisões
  "vigentes".
- As descrições dos itens da Olhadinha às vezes ficam longas, porque saem como o modelo as escreve.

---

## F. O que posso fazer sem você

- Acrescentar ao gabarito do caso 5 a proibição do "não foi lida na íntegra" (sem custo; a próxima avaliação vai
  mostrar a falha até os prompts serem ajustados).

---

## Observações para retomar em outro computador

- Os casos reais do gabarito da Olhadinha (`sintese/avaliacao/real/*.toml`) e as execuções 206, 210, 211 e 212
  só existem no outro computador: estão fora do git e no banco de lá. Sem eles, `conferir_olhadinha` não acha
  casos.
- Depois de puxar o código: `docker compose exec -T web python manage.py migrate` e
  `docker compose restart web worker worker-ia`.
- Mudança nas tabelas `sintese/dados/*.toml` só vale depois de `docker compose restart web worker-ia`.
- Os casos fictícios rodam no usuário `avaliacao-sintese`, que não entra no sistema. Para ler as sínteses:
  `avaliar_sintese --mostrar`.
