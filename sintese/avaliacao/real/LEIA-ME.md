# Gabarito da Olhadinha com processos reais

Os arquivos desta pasta ficam **fora do git** (`.gitignore`): citam processos reais e o que neles se decidiu, e o
repositório é público. Só este LEIA-ME é versionado.

Um arquivo `.toml` por caso da seção 11 do plano (`planos/olhadinha.md`), no formato de
[`../exemplo.toml`](../exemplo.toml). Conferir, sem chamar o modelo de IA:

    docker compose exec -T web python manage.py conferir_olhadinha            # todos os casos desta pasta
    docker compose exec -T web python manage.py conferir_olhadinha caminho.toml

A síntese de cada processo precisa ter sido gerada antes (isso gasta com o modelo).
