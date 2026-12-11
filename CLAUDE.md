# EloJudicial: regras para o Claude

## Idioma
Responder sempre em português do Brasil, inclusive nos documentos, ADRs, comentários e mensagens de commit.

## Decisões viram ADR
Toda decisão de arquitetura, produto ou dependência é registrada como ADR no `docs/` do módulo afetado
(ex.: `sintese/docs/`, `ingestao/docs/`), no mesmo trabalho em que é tomada, sem esperar pedido:
- um arquivo `NNNN-titulo.md` por decisão, com Status, Data, Origem, Contexto, Decisão, Motivo,
  Alternativas consideradas e Consequências;
- atualizar o índice `README.md` do diretório;
- decisão que muda outra não reescreve a antiga: cria uma nova e marca a antiga como "Substituída por NNNN";
- indicar a origem (escolha do responsável pelo projeto ou proposta técnica aceita), sem nomes de pessoas.

Motivo: o raciocínio, sobretudo as alternativas descartadas, se perde com o tempo.

## Processos pelo número
Citar um processo só pelo número CNJ formatado (`NNNNNNN-DD.AAAA.J.TR.OOOO`, campo
`judicial.Processo.numero`), nunca pelo id interno do banco. Vale para respostas, planos e ADRs. Números de
execução da síntese podem aparecer quando necessários.

## Trabalho em andamento
- **O que falta concluir: `planos/pendencias.md`** (ler primeiro ao retomar).
- Plano da Olhadinha: `planos/olhadinha.md`, implementado (E1 a E9); pendências na seção 9.8. Gabarito:
  `manage.py conferir_olhadinha`, casos reais em `sintese/avaliacao/real/` (fora do git).
- Fluxo da síntese: `sintese/docs/fluxo-da-sintese.md`; decisões em `sintese/docs/README.md`.

## Ambiente
- Testes: `docker compose exec -T web python manage.py test`.
- O contêiner `web` não escreve no repositório: para criar migração, rodar `makemigrations --dry-run -v 3` e
  copiar o arquivo gerado.
- Mudança no código da síntese só vale nos workers depois de `docker compose restart worker-ia`.
- Gerar síntese de verdade gasta com o modelo de IA: pedir autorização antes.
