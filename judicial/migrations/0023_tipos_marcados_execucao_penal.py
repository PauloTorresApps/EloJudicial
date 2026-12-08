"""Acrescenta à lista do EPROC TJTO os tipos de que dependem as decisões da execução penal.

Na síntese do processo de execução penal (execução 206), decisões de progressão e de cálculo citavam ou
apreciavam documentos desses tipos que não tinham sido ingeridos: cálculo de pena, certidão carcerária,
frequência do preso, manifestação da parte, guia de recolhimento; e 15 despachos ficaram de fora. A guia de
recolhimento do preso (art. 105 da LEP), que fixa a pena a cumprir, vem no tipo genérico 221, não no 329.
Só acrescenta: o que o usuário já tirou ou pôs na lista do sistema fica como está.
"""

from django.db import migrations

SISTEMA = 'EPROC TJTO'
TIPOS = [
    ('4', 'CÁLCULO'),
    ('15', 'DESPACHO'),
    ('221', 'GUIAS DE RECOLHIMENTO/DEPÓSITOS/CUSTAS'),
    ('309', 'CERTIDÃO CARCERÁRIA'),
    ('310', 'FREQUÊNCIA DO PRESO'),
    ('329', 'GUIA DE EXECUÇÃO PENAL'),
    ('339', 'MANIFESTAÇÃO'),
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
        ('judicial', '0022_sincronizacao_e_fila'),
    ]

    # Desfazer não remove: não dá para saber se o tipo já estava na lista antes.
    operations = [migrations.RunPython(acrescentar, migrations.RunPython.noop)]
