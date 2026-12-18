"""Acrescenta o Ofício (tipo local 43) à lista de tipos marcados do EPROC TJTO (judicial/docs/0025).

O ofício é por onde o juízo requisita informações, cumpre ordens e se comunica com outros órgãos, e as peças
seguintes costumam citá-lo; fora da lista, ficava de fora da ingestão sempre que o usuário não o marcasse à mão.
Só acrescenta: o que o usuário já tirou ou pôs na lista do sistema fica como está.
"""

from django.db import migrations

SISTEMA = 'EPROC TJTO'
TIPOS = [
    ('43', 'OFÍCIO'),
]


def acrescentar(apps, schema_editor):
    SistemaJudicial = apps.get_model('judicial', 'SistemaJudicial')
    TipoDocumentoMarcado = apps.get_model('judicial', 'TipoDocumentoMarcado')
    sistema = SistemaJudicial.objects.filter(nome__iexact=SISTEMA).first()
    if sistema is None:
        return
    for codigo, descricao in TIPOS:
        TipoDocumentoMarcado.objects.get_or_create(sistema=sistema, codigo=codigo, defaults={'descricao': descricao})


class Migration(migrations.Migration):

    dependencies = [
        ('judicial', '0025_toggle_todos_prazos_ligado'),
    ]

    # Desfazer não remove: não dá para saber se o tipo já estava na lista antes.
    operations = [migrations.RunPython(acrescentar, migrations.RunPython.noop)]
