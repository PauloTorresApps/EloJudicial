from django.db import migrations, models


def ligar_para_todos(apps, schema_editor):
    """O toggle mudou de sentido (judicial/docs/0012): antes filtrava a consulta ao tribunal, agora só a
    exibição. As posições gravadas eram, na maioria, o padrão antigo (desligado): todos recomeçam ligados."""
    apps.get_model('judicial', 'Preferencia').objects.filter(avisos_todos_prazos=False).update(avisos_todos_prazos=True)


class Migration(migrations.Migration):

    dependencies = [
        ('judicial', '0024_sincronizacao_dos_avisos'),
    ]

    operations = [
        migrations.AlterField(
            model_name='preferencia',
            name='avisos_todos_prazos',
            field=models.BooleanField(default=True, help_text='No Painel, mostra também os avisos com o prazo já em curso (padrão). Desligado, só os que aguardam a ciência. A consulta ao tribunal traz sempre todos (judicial/docs/0012).', verbose_name='avisos de todos os prazos'),
        ),
        migrations.RunPython(ligar_para_todos, migrations.RunPython.noop),
    ]
