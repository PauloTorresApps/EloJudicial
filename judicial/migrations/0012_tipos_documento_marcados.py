"""Lista, por sistema judicial, dos tipos de documento que já vêm selecionados na tabela de eventos.

O código é o local, da tabela própria de cada tribunal; por isso a lista deixa de ser única.
O conteúdo da lista não fica aqui: vem de ingestao/dados/tipos_marcados.toml, aplicado a cada migrate
(ingestao/docs/0026). Esta migração carregava a lista do EPROC TJTO; a carga saiu daqui quando a regra
passou para o arquivo (nos bancos que já a aplicaram, nada muda).
"""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('judicial', '0011_tjsp'),
    ]

    operations = [
        migrations.CreateModel(
            name='TipoDocumentoMarcado',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('codigo', models.CharField(help_text='Código local do tipo de documento, como o tribunal o informa no MNI.', max_length=20, verbose_name='código')),
                ('descricao', models.CharField(blank=True, help_text='Só para referência.', max_length=200, verbose_name='descrição')),
                ('sistema', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='tipos_documento_marcados', to='judicial.sistemajudicial', verbose_name='sistema judicial')),
            ],
            options={
                'verbose_name': 'tipo de documento marcado',
                'verbose_name_plural': 'tipos de documento marcados',
                'ordering': ['codigo'],
                'constraints': [models.UniqueConstraint(fields=('sistema', 'codigo'), name='judicial_tipo_documento_marcado_unico', violation_error_message='Este código já está na lista deste sistema.')],
            },
        ),
    ]
