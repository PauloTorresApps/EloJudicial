"""Confere o quadro da Olhadinha contra o gabarito anotado, sem chamar o modelo (planos/olhadinha.md, E9).

    manage.py conferir_olhadinha                 # os casos de sintese/avaliacao/real/ (fora do git)
    manage.py conferir_olhadinha caso.toml ...

Sai com código 1 se algum caso falhar.
"""

import sys

from django.core.management.base import BaseCommand

from sintese import gabarito


class Command(BaseCommand):
    help = 'Confere o quadro da Olhadinha contra o gabarito anotado.'

    def add_arguments(self, parser):
        parser.add_argument('arquivos', nargs='*', help='Casos em TOML; sem eles, os de sintese/avaliacao/real/.')

    def handle(self, *args, arquivos, **opcoes):
        caminhos = arquivos or gabarito.casos()
        if not caminhos:
            self.stdout.write(f'Nenhum caso em {gabarito.PASTA_REAL}.')
            return
        falhou = 0
        for caminho in caminhos:
            r = gabarito.conferir(caminho)
            cabecalho = f'Caso {r.caso} ({r.arquivo}) {r.descricao}: '
            if r.ok:
                self.stdout.write(self.style.SUCCESS(cabecalho + f'ok, {r.conferidos} conferência(s).'))
            else:
                falhou += 1
                self.stdout.write(self.style.ERROR(cabecalho + f'{len(r.falhas)} falha(s) em {r.conferidos}.'))
                for f in r.falhas:
                    self.stdout.write(f'  - {f}')
        self.stdout.write(f'{len(caminhos) - falhou} de {len(caminhos)} caso(s) conferem.')
        if falhou:
            sys.exit(1)
