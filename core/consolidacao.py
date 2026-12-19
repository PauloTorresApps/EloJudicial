"""Recusa o migrate num banco que não passou pela etapa 1 da consolidação das migrações (core/docs/0005).

As migrações antigas de judicial, ingestao, sintese e tpu foram apagadas. Um banco que aplicou parte delas, mas não
a 0001_consolidada do módulo, não tem como chegar à versão atual por este código: o migrate tentaria criar tabelas que
já existem, e um módulo poderia ser migrado antes de outro falhar. A verificação roda no pre_migrate, antes de
qualquer migração, e diz o que fazer.
"""

from django.core.management.base import CommandError
from django.db import connections
from django.db.migrations.recorder import MigrationRecorder

MODULOS = ('judicial', 'ingestao', 'sintese', 'tpu')
CONSOLIDADA = '0001_consolidada'
ULTIMO_COMMIT_COM_AS_ANTIGAS = '0bad045'


def atrasados(using='default'):
    """Módulos com migrações antigas aplicadas e sem a consolidada."""
    recorder = MigrationRecorder(connections[using])
    if not recorder.has_table():
        return []
    aplicadas = {}
    for app, nome in recorder.migration_qs.filter(app__in=MODULOS).values_list('app', 'name'):
        aplicadas.setdefault(app, set()).add(nome)
    return sorted(app for app, nomes in aplicadas.items() if CONSOLIDADA not in nomes)


def ao_pre_migrar(sender, using='default', **kwargs):
    if modulos := atrasados(using):
        raise CommandError(
            f'Este banco não passou pela consolidação das migrações ({", ".join(modulos)} sem a {CONSOLIDADA}), e as '
            f'migrações antigas já foram apagadas (core/docs/0005). Nada foi alterado. Rode antes o migrate no commit '
            f'{ULTIMO_COMMIT_COM_AS_ANTIGAS}, o último com as antigas:\n'
            f'  git checkout {ULTIMO_COMMIT_COM_AS_ANTIGAS}\n'
            f'  docker compose exec -T web python manage.py migrate\n'
            f'  git checkout main\n'
            f'e depois rode o migrate de novo.')
