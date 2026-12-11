# O que falta concluir

Situação em 2026-12-10, ao fim do dia. Ponto de partida para retomar o trabalho em qualquer computador.

## Onde paramos

- O plano da Olhadinha ([olhadinha.md](olhadinha.md)) está **implementado** (E1 a E9). As decisões estão nas
  ADRs 0021 a 0030 de [sintese/docs](../sintese/docs/README.md).
- O plano da síntese ([sintese.md](sintese.md)) tem **S0 a S9 prontas**; faltam a S10, o C4 e a S11.
- Suíte: 926 testes, 4 pulados, todos verdes (`docker compose exec -T web python manage.py test`).
- Execuções de teste no banco de desenvolvimento: 210, 211 e 212 (a primeira medição real da Olhadinha).

## 1. Plano da síntese, na ordem sugerida

1. **Fases da execução penal.** No 5000976-87.2013.8.27.2733, a primeira fase ia do evento 1 ao 146 e a
   narrativa omitia decisões. A proposta é dividir as fases de cumprimento por marcos (progressão, regressão,
   unificação de penas...). **Falta o responsável definir os marcos**; depois, implementar e regerar esse
   processo para comparar com as execuções 206 e 212 (gasto com o modelo: pedir autorização).
2. **S10: atualização, métricas, reexecução e modo degradado.** Atualizar a síntese quando chegam documentos
   novos (pelo `LoteIngestao` existente, recompondo a partir da fase afetada); `estatisticas_sintese`;
   `replay_sintese`; modo degradado com a linha do tempo sem IA; limites de tempo das tarefas.
3. **S11 com casos de exemplo:** formato de anotação, pelo menos 8 casos de exemplo (inclusive "lote sem a
   sentença"), `avaliar_sintese` com código de saída. Pode andar antes do C4.
4. **C4: conjunto de avaliação.** De 30 a 50 processos anotados por alguém com formação jurídica, revisão dos
   prompts dos perfis e mínimos em `limiares.yaml`. Depende do responsável.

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
