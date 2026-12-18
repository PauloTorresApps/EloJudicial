"""Registro do que ingestao/dados/tipos_marcados.toml já pôs na lista de cada sistema (ingestao/docs/0026)."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('ingestao', '0009_desenho_da_pagina'),
        ('judicial', '0025_toggle_todos_prazos_ligado'),
    ]

    operations = [
        migrations.CreateModel(
            name='TipoMarcadoAplicado',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('codigo', models.CharField(max_length=20, verbose_name='código')),
                ('aplicado_em', models.DateTimeField(auto_now_add=True, verbose_name='aplicado em')),
                ('sistema', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='+', to='judicial.sistemajudicial', verbose_name='sistema judicial')),
            ],
            options={
                'verbose_name': 'tipo marcado aplicado pelo arquivo',
                'verbose_name_plural': 'tipos marcados aplicados pelo arquivo',
                'constraints': [models.UniqueConstraint(fields=('sistema', 'codigo'), name='ingestao_tipo_marcado_aplicado_unico')],
            },
        ),
    ]
