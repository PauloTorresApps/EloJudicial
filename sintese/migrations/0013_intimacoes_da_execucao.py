# Intimações pendentes copiadas para a execução (planos/olhadinha.md, E4; sintese/docs/0022).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('sintese', '0012_vigencia_ampliada'),
    ]

    operations = [
        migrations.AddField(
            model_name='execucao',
            name='intimacoes',
            field=models.JSONField(blank=True, help_text='Cópia, na montagem, das intimações pendentes do dono no processo (planos/olhadinha.md, E4): [{tipo, prazo, disponibilizada_em, evento, urgente, prazo_aberto, destinatario, polo, polo_descricao, ligacao, documento}]. Vazio (nulo): execução anterior à E4 ou não montada.', null=True, verbose_name='intimações pendentes'),
        ),
        migrations.AddField(
            model_name='execucao',
            name='intimacoes_consultadas_em',
            field=models.DateTimeField(blank=True, help_text='A última consulta completa aos avisos do tribunal antes da cópia.', null=True, verbose_name='intimações consultadas em'),
        ),
    ]
