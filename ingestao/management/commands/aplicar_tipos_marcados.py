"""Sincroniza a lista de tipos marcados de cada sistema com ingestao/dados/tipos_marcados.toml (ingestao/docs/0026).

O `migrate` já faz isso; o comando serve para aplicar uma mudança no arquivo sem esperar uma migração.
"""

from django.core.management.base import BaseCommand

from ingestao import tipos_marcados


class Command(BaseCommand):
    help = 'Aplica ingestao/dados/tipos_marcados.toml à lista de tipos marcados de cada sistema judicial.'

    def handle(self, *args, **options):
        resultado = tipos_marcados.aplicar()
        for sistema, codigos in resultado.acrescentados.items():
            self.stdout.write(f'{sistema}: acrescentados {", ".join(codigos)}')
        for sistema, codigos in resultado.retirados.items():
            self.stdout.write(f'{sistema}: retirados {", ".join(codigos)}')
        for nome in resultado.sem_cadastro:
            self.stderr.write(f'{nome}: sistema do arquivo sem cadastro no banco; ignorado.')
        if not resultado.mudou:
            self.stdout.write('Nada a mudar: as listas já seguem o arquivo.')
