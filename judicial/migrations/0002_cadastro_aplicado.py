"""Registro do que judicial/dados/sistemas.toml já cadastrou (judicial/docs/0026)."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('judicial', '0001_consolidada'),
    ]

    operations = [
        migrations.CreateModel(
            name='CadastroAplicado',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('chave', models.CharField(help_text='"sistema:<nome>" ou "ambiente:<sistema>:<descrição>", em minúsculas.', max_length=400, unique=True, verbose_name='chave')),
                ('aplicado_em', models.DateTimeField(auto_now_add=True, verbose_name='aplicado em')),
            ],
            options={
                'verbose_name': 'cadastro aplicado pelo arquivo',
                'verbose_name_plural': 'cadastros aplicados pelo arquivo',
            },
        ),
    ]
