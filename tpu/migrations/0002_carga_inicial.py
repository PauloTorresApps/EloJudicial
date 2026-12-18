"""Carga inicial da TPU (tpu/docs/0001): movimentos e classes dos arquivos que a síntese usava até 2026-12-18.

Assim o sistema funciona logo depois do migrate, sem acesso ao CNJ (inclusive nos testes). Os arquivos em
tpu/dados/semente/ são da versão de 2026-11-05 da TPU e não mudam mais: as atualizações vêm do SGT pelo admin.
A carga só preenche uma tabela vazia; o que já veio do SGT não é tocado.
"""

from pathlib import Path

from django.db import migrations

SEMENTE = Path(__file__).resolve().parent.parent / 'dados' / 'semente'
ARQUIVOS = {'M': 'movimentos.tsv', 'C': 'classes.tsv'}


def carregar(apps, schema_editor):
    Item = apps.get_model('tpu', 'Item')
    for tabela, arquivo in ARQUIVOS.items():
        if Item.objects.filter(tabela=tabela).exists():
            continue
        itens = []
        with open(SEMENTE / arquivo, encoding='utf-8') as f:
            for linha in f:
                if linha.startswith('#') or not linha.strip():
                    continue
                codigo, pai, situacao, nome = (linha.rstrip('\n').split('\t') + [''] * 4)[:4]
                itens.append(Item(tabela=tabela, codigo=int(codigo), codigo_pai=int(pai) if pai else None,
                                  situacao=situacao[:1], nome=nome[:500]))
        Item.objects.bulk_create(itens, batch_size=1000)


def descarregar(apps, schema_editor):
    apps.get_model('tpu', 'Item').objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [('tpu', '0001_initial')]
    operations = [migrations.RunPython(carregar, descarregar)]
