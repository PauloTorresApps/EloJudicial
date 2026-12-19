"""Aplica judicial/dados/sistemas.toml ao cadastro de sistemas judiciais (judicial/docs/0026).

O `migrate` já faz isso; o comando serve para aplicar uma mudança no arquivo sem esperar uma migração.
"""

from django.core.management.base import BaseCommand

from judicial import sistemas_padrao


class Command(BaseCommand):
    help = 'Aplica judicial/dados/sistemas.toml ao cadastro de sistemas judiciais e ambientes.'

    def handle(self, *args, **options):
        resultado = sistemas_padrao.aplicar()
        for rotulo in resultado.criados:
            self.stdout.write(f'criado: {rotulo}')
        for rotulo in resultado.desativados:
            self.stdout.write(f'desativado: {rotulo}')
        if not resultado.mudou:
            self.stdout.write('Nada a mudar: o cadastro já segue o arquivo.')
