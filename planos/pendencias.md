# O que falta concluir

Situação em 2026-12-11. Ponto de partida para retomar o trabalho em qualquer computador.

## Onde paramos

- O plano da Olhadinha ([olhadinha.md](olhadinha.md)) está **implementado** (E1 a E9). As decisões estão nas
  ADRs 0021 a 0030 de [sintese/docs](../sintese/docs/README.md).
- O plano da síntese ([sintese.md](sintese.md)) tem **S0 a S11 prontas**; falta o C4. A S10 (2026-12-11):
  atualização com recomposição (ADR 0033, `judicial/0019`, `ingestao/0025`), `estatisticas_sintese`,
  `replay_sintese` (0032), modo degradado com a linha do tempo sem IA (0031) e `SINTESE['LIMITES']`. A S11
  (2026-12-11, ADR 0034): 8 casos sintéticos e `avaliar_sintese`.
- Suíte: 977 testes, 4 pulados, todos verdes (`docker compose exec -T web python manage.py test`).
- Migrações novas da síntese: 0014 (modo degradado) e 0015 (replay). Depois de puxar, `migrate` e
  `docker compose restart worker worker-ia`.

## 1. Plano da síntese, na ordem sugerida

1. **Fases da execução penal.** No 5000976-87.2013.8.27.2733, a primeira fase ia do evento 1 ao 146 e a
   narrativa omitia decisões. A proposta é dividir as fases de cumprimento por marcos (progressão, regressão,
   unificação de penas...). **Falta o responsável definir os marcos**; depois, implementar e regerar esse
   processo para comparar com as execuções 206 e 212 (gasto com o modelo: pedir autorização). O `replay_sintese`
   serve para essa comparação (mesmos perfis; a recomposição não vale no replay).
2. **Validar a S10 com um processo real** (gasta com o modelo: pedir autorização): uma atualização de ponta a ponta
   ("Buscar documentos novos" → ingerir → gerar), conferindo o alerta `fases_reaproveitadas` e o custo; e o modo
   degradado por escolha (sem custo). No banco deste computador não havia par de execuções comparável (as antigas
   são de versões anteriores da consolidação, que nunca servem de base).
3. **Avaliação com o modelo:** primeira rodada em 2026-12-11 (execuções 25 a 32, US$ 0,093): 6 de 8 conferiram;
   as duas falhas de vigência foram corrigidas no código (ADR 0035) e o gabarito do caso 5 ajustado. Falta
   regerar os casos 3 e 5 para confirmar (gasta pouco: pedir autorização; reiniciar o `worker-ia` antes) e
   tratar o que a leitura do caso 5 mostrou além do gabarito: a narrativa diz que a sentença "não foi lida na
   íntegra" e cria a pendência de "alvará de soltura" para réu que respondeu solto (prompts de consolidar/narrar).
4. **C4: conjunto de avaliação.** De 30 a 50 processos anotados por alguém com formação jurídica, revisão dos
   prompts dos perfis e mínimos em `limiares.yaml`. Depende do responsável.
5. **Melhorias da S10 que ficaram de fora:** a estimativa de custo não desconta as fases e ligações que a
   recomposição vai copiar (continua para mais); sem a leitura das peças, a linha do tempo trata como decisão tudo
   o que a tabela de tipos chama de decisório (despachos e termos de audiência aparecem como "vigente").

## 2. Pendências da Olhadinha ([olhadinha.md](olhadinha.md), seção 9.8)

- Revisar as tabelas provisórias: códigos da vigência (`sintese/dados/vigencia.toml`, seção 9.2), glossário
  (`sintese/dados/glossario.toml`, seção 9.6) e as anotações dos casos reais em `sintese/avaliacao/real/`.
- Decidir se as intimações ao MP que não é parte vão para o polo "Ministério Público" (ADR 0022); hoje aparecem
  como "sem polo identificado".
- Mostrar a data e a hora da audiência marcada: o retrato não guarda os complementos do movimento (ADR 0029).
- Para movimentação sem documento (audiência marcada), trocar "Não foi possível localizar o documento" por algo
  como "conforme a movimentação do evento N"? (sugestão ainda não respondida).
- Descrições longas dos itens, como o modelo as escreve.

## 3. Assuntos antigos que esperam decisão ou validação

- **Decisões** (ADR `judicial/docs/0004`, "Questão em aberto"): fila do Celery própria para a sincronização;
  gunicorn com threads; ingestão cedendo a vez às telas; quantas partes mostrar na lista de processos.
- **Validações no eproc do TJTO real**, sempre sem rajadas de requisições: abertura de prazo, fila de
  sincronização, Painel e urgentes, nomes sequenciais dos arquivos baixados (ADR `ingestao` 0023).
- **Sem decisão:** aviso de dilação de prazo (não é intimação; hoje ainda mostra "Abrir prazo"); cliente próprio
  do Projudi do TJAM (adiado até ser pedido).

## Observações para retomar em outro computador

- Os casos reais do gabarito (`sintese/avaliacao/real/*.toml`) ficam **fora do git**: só existem no computador
  onde foram escritos. Sem eles, `manage.py conferir_olhadinha` não acha casos; as execuções 210 a 212 também
  só existem no banco daquele computador.
- Mudança nas tabelas `sintese/dados/*.toml` só vale depois de `docker compose restart web worker-ia`.
