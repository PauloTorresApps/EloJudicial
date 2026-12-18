"""Atualiza a TPU a partir do SGT do CNJ, como o botão "Atualizar TPU" do admin (tpu/docs/0001).

    manage.py sincronizar_tpu            # só se o CNJ publicou versão nova
    manage.py sincronizar_tpu --forcar   # baixa as tabelas mesmo com a versão igual
"""

from django.core.management.base import BaseCommand, CommandError

from tpu import sincronizacao
from tpu.models import Sincronizacao


class Command(BaseCommand):
    help = 'Atualiza a TPU (assuntos, classes, movimentos e complementos) a partir do SGT do CNJ.'

    def add_arguments(self, parser):
        parser.add_argument('--forcar', action='store_true', help='Baixa as tabelas mesmo sem versão nova.')

    def handle(self, *args, **opcoes):
        registro = sincronizacao.sincronizar(forcar=opcoes['forcar'])
        if registro.situacao == Sincronizacao.Situacao.FALHA:
            raise CommandError(registro.erro)
        self.stdout.write(self.style.SUCCESS(f'{registro.get_situacao_display()}: versão {registro.versao:%d/%m/%Y}.'))
        for tabela, contagem in registro.contagens.items():
            self.stdout.write(f'  {tabela}: {contagem}')
