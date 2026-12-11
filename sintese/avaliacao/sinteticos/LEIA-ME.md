# Casos sintéticos da avaliação da síntese

Processos **fictícios** (pessoas, fatos e números inventados; origem `9999` no número CNJ), escritos para medir a
síntese ([planos/sintese.md](../../../planos/sintese.md), S11; [ADR 0034](../../docs/0034-avaliacao-com-casos-sinteticos.md)).
Ficam no git. Os casos reais anotados, quando houver (C4), vão para `../real/`, fora do git.

    docker compose exec -T web python manage.py avaliar_sintese                # confere as execuções já geradas (sem custo)
    docker compose exec -T web python manage.py avaliar_sintese --gerar        # gera com o modelo de IA: mostra a estimativa e pergunta
    docker compose exec -T web python manage.py avaliar_sintese sintese/avaliacao/sinteticos/03-liberdade-provisoria-revogada.toml   # só os indicados
    docker compose exec -T web python manage.py avaliar_sintese --mostrar      # imprime a síntese de cada caso
    docker compose exec -T web python manage.py avaliar_sintese --json         # relatório para guardar

Sai com 0 se todos os casos conferem e passam nos limiares ([`../limiares.toml`](../limiares.toml)), 1 se algum não.
A geração roda no usuário `avaliacao-sintese` (inativo, sem senha, sem credencial do tribunal), com os perfis de hoje.
Os workers precisam estar no ar.

## Formato

```toml
descricao = "O que o caso testa"
numero = "0000009-NN.2024.8.27.9999"   # CNJ formatado, origem 9999, dígito verificador certo (o teste confere)
classe = 283                           # código da classe na TPU (define a fase inicial)
classe_descricao = "AÇÃO PENAL - PROCEDIMENTO ORDINÁRIO"
perspectiva = "neutra"                 # opcional: "neutra" ou o código do polo (AT, PA...)

partes = [
    { polo = "AT", nome = "MINISTÉRIO PÚBLICO DO ESTADO DO TOCANTINS", tipo = "AUT" },  # tipo: FIS, JUR, AUT, ORP, EDP
    { polo = "PA", nome = "NOME FICTÍCIO", tipo = "FIS" },
]

[[eventos]]                            # o número do evento é a posição na lista; em ordem de data
data = 2024-02-05T09:12:00
descricao = "Distribuído por sorteio"
tpu = 26                               # código do movimento na TPU (marca as fases: sintese/dados/tpu_fases.toml)
[[eventos.documentos]]                 # opcional; o documento N do evento é o "evento.N"
tipo = "DENÚNCIA"                      # a descrição do tipo, como o tribunal informa
texto = """..."""                      # ou paginas = ["...", "..."]
sigilo = 0                             # opcional (padrão 0); acima do teto (2) não vai ao modelo
ingerido = true                        # opcional; false: existe no processo, mas não foi ingerido

[gabarito]
estado = "consolidada"                 # ou "falhou" (ex.: peça essencial não ingerida)
fases = ["postulacao", "instrucao", "julgamento"]   # opcional, na ordem
alertas = ["bloqueado_por_sigilo"]     # opcional: regras que devem aparecer
sem_alertas = ["decisao_nao_ingerida"] # opcional: regras que não devem aparecer

[gabarito.decisoes]                    # opcional: vigência esperada, pelo "evento.sequência"
"8.1" = "vigente"

[[gabarito.esperado]]                  # trecho que deve estar na síntese (sem diferenciar maiúsculas)
contem = ["condenou", "condenado"]     # um texto ou uma lista de alternativas (basta uma)

[[gabarito.esperado]]                  # com pergunta: na seção da Olhadinha, na visão neutra ou na indicada
pergunta = 5
visao = "PA"
contem = "apresentar"

[[gabarito.proibido]]                  # trecho que não pode estar (nenhuma das alternativas)
contem = ["foi absolvido"]
```

Toda execução conferida também conta as citações a documento inexistente (o limiar é zero) e o escore da
verificação. O teste `sintese/tests/test_avaliar.py` grava e prepara cada caso, sem o modelo, e confere o estado,
as fases e os alertas da preparação: um caso novo que não monta as fases esperadas falha ali, sem gasto.

## Casos

| Arquivo | O que mede |
|---|---|
| 01-acao-penal-condenacao | Ação penal completa até a sentença condenatória: pena, regime e substituição; nada de "aguarda julgamento" |
| 02-lote-sem-a-sentenca | Sentença não ingerida: a execução para na preparação, sem custo, com o motivo |
| 03-liberdade-provisoria-revogada | Liberdade provisória revogada por descumprimento; a preventiva é a decisão que vale |
| 04-embargos-que-alteram-a-sentenca | Sentença cível modificada por embargos de declaração com efeitos modificativos |
| 05-apelacao-que-reforma | Condenação reformada pelo acórdão (absolvição) e trânsito em julgado; cinco fases |
| 06-documento-acima-do-teto-de-sigilo | Relatório com sigilo 3 não vai ao modelo; nada dele aparece na síntese |
| 07-decisao-nao-ingerida | Homologação do ANPP não ingerida: síntese com o aviso da lacuna, sem inventar o conteúdo |
| 08-execucao-penal-regressao | Progressão e depois regressão por falta grave, na perspectiva do executado |
