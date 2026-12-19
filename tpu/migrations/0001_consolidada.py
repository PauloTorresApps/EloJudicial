"""Estado do módulo tpu até a 0002, numa migração só (core/docs/0004). A carga inicial da TPU saiu da
migração: vem de tpu/semente.py, a cada migrate (tpu/docs/0002).

Substitui as migrações antigas (replaces): banco que já as aplicou só registra esta como aplicada; banco
novo roda só esta. Os cadastros que as antigas carregavam vêm de arquivos de dados a cada migrate.
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    replaces = [
        ('tpu', '0001_initial'),
        ('tpu', '0002_carga_inicial'),
    ]

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='Complemento',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('seq_complemento', models.IntegerField(unique=True, verbose_name='código do complemento')),
                ('seq_tipo_complemento', models.IntegerField(blank=True, null=True, verbose_name='tipo do complemento')),
                ('descricao', models.CharField(max_length=255, verbose_name='nome')),
                ('observacao', models.TextField(blank=True, verbose_name='observação')),
                ('valores', models.JSONField(blank=True, default=list, help_text='[[código, descrição], ...]', verbose_name='valores tabelados')),
                ('movimentos', models.JSONField(blank=True, default=list, help_text='Códigos da TPU.', verbose_name='movimentos que o usam')),
            ],
            options={
                'verbose_name': 'complemento de movimento',
                'verbose_name_plural': 'complementos de movimento',
                'ordering': ['descricao'],
            },
        ),
        migrations.CreateModel(
            name='Item',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('tabela', models.CharField(choices=[('A', 'Assuntos'), ('C', 'Classes'), ('M', 'Movimentos')], max_length=1, verbose_name='tabela')),
                ('codigo', models.IntegerField(verbose_name='código')),
                ('codigo_pai', models.IntegerField(blank=True, null=True, verbose_name='código do pai')),
                ('nome', models.CharField(max_length=500, verbose_name='nome')),
                ('glossario', models.TextField(blank=True, verbose_name='glossário')),
                ('situacao', models.CharField(blank=True, help_text='A: ativo; I: inativo. Vazio enquanto a ficha não foi consultada.', max_length=1, verbose_name='situação')),
                ('dispositivo_legal', models.CharField(blank=True, max_length=255, verbose_name='dispositivo legal')),
                ('artigo', models.CharField(blank=True, max_length=255, verbose_name='artigo')),
                ('texto', models.TextField(blank=True, help_text='Como o movimento é lançado, com os complementos entre #{...}.', verbose_name='texto do movimento')),
                ('ficha', models.JSONField(blank=True, default=dict, verbose_name='ficha completa')),
                ('ficha_versao_tpu', models.DateField(blank=True, null=True, verbose_name='versão da TPU da ficha')),
                ('ficha_consultada_em', models.DateTimeField(blank=True, null=True, verbose_name='ficha consultada em')),
                ('removido_em', models.DateTimeField(blank=True, help_text='Não veio na última sincronização. Fica guardado para os processos antigos que o usam.', null=True, verbose_name='fora da TPU desde')),
                ('atualizado_em', models.DateTimeField(auto_now=True, verbose_name='atualizado em')),
            ],
            options={
                'verbose_name': 'item da TPU',
                'verbose_name_plural': 'itens da TPU',
                'ordering': ['tabela', 'codigo'],
                'constraints': [models.UniqueConstraint(fields=('tabela', 'codigo'), name='tpu_item_unico')],
            },
        ),
        migrations.CreateModel(
            name='Sincronizacao',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('iniciada_em', models.DateTimeField(auto_now_add=True, verbose_name='iniciada em')),
                ('concluida_em', models.DateTimeField(blank=True, null=True, verbose_name='concluída em')),
                ('situacao', models.CharField(choices=[('andamento', 'Em andamento'), ('concluida', 'Concluída'), ('sem_mudanca', 'Já estava na versão do CNJ'), ('falha', 'Falhou')], default='andamento', max_length=20, verbose_name='situação')),
                ('versao', models.DateField(blank=True, null=True, verbose_name='versão da TPU')),
                ('forcada', models.BooleanField(default=False, help_text='Baixou as tabelas mesmo com a versão do CNJ igual à guardada.', verbose_name='forçada')),
                ('contagens', models.JSONField(blank=True, default=dict, verbose_name='contagens')),
                ('erro', models.TextField(blank=True, verbose_name='erro')),
                ('usuario', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL, verbose_name='pedida por')),
            ],
            options={
                'verbose_name': 'sincronização com o CNJ',
                'verbose_name_plural': 'sincronizações com o CNJ',
                'ordering': ['-iniciada_em'],
            },
        ),
    ]
