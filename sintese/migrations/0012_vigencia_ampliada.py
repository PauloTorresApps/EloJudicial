# Vigência ampliada (planos/olhadinha.md, E3; sintese/docs/0021).

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('sintese', '0011_partes_da_execucao'),
    ]

    operations = [
        migrations.AddField(
            model_name='statusdecisao',
            name='evento',
            field=models.PositiveIntegerField(blank=True, null=True, verbose_name='evento que alterou'),
        ),
        migrations.AddField(
            model_name='statusdecisao',
            name='origem',
            field=models.CharField(blank=True, choices=[('movimento', 'Movimento do tribunal'), ('consolidacao', 'Leitura das peças'), ('recurso', 'Julgamento de recurso')], help_text='Vazia: a decisão nunca mudou de situação (ou execução anterior à E3).', max_length=15, verbose_name='origem da situação'),
        ),
        migrations.AlterField(
            model_name='statusdecisao',
            name='alterada_por',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='+', to='sintese.documentoanalisado', verbose_name='peça que alterou'),
        ),
        migrations.AlterField(
            model_name='statusdecisao',
            name='situacao',
            field=models.CharField(choices=[('vigente', 'Vigente'), ('recurso_pendente', 'Vigente, com recurso pendente'), ('mantida', 'Mantida em recurso'), ('parcialmente_reformada', 'Parcialmente reformada'), ('reformada', 'Reformada'), ('revogada', 'Revogada'), ('reconsiderada', 'Reconsiderada'), ('anulada', 'Anulada'), ('cassada', 'Cassada'), ('suspensa', 'Suspensa'), ('modificada_por_embargos', 'Modificada por embargos de declaração'), ('substituida', 'Substituída por decisão posterior')], max_length=30, verbose_name='situação'),
        ),
    ]
