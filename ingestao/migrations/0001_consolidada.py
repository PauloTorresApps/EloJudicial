"""Estado do módulo de ingestão até a 0010, numa migração só (core/docs/0004).

Substitui as migrações antigas (replaces): banco que já as aplicou só registra esta como aplicada; banco
novo roda só esta. Os cadastros que as antigas carregavam vêm de arquivos de dados a cada migrate.
"""

import django.db.models.deletion
import ingestao.models
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    replaces = [
        ('ingestao', '0001_initial'),
        ('ingestao', '0002_arquivoingerido_evento'),
        ('ingestao', '0003_ocr_das_paginas'),
        ('ingestao', '0004_pagina_ilegivel'),
        ('ingestao', '0005_arquivo_reconhecendo'),
        ('ingestao', '0006_leituras_do_ocr'),
        ('ingestao', '0007_sequencia_no_evento'),
        ('ingestao', '0008_textos_da_numeracao'),
        ('ingestao', '0009_desenho_da_pagina'),
        ('ingestao', '0010_tipos_marcados_aplicados'),
    ]

    dependencies = [
        ('judicial', '0001_consolidada'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='LoteIngestao',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('numero_processo', models.CharField(max_length=20, verbose_name='número do processo')),
                ('login', models.CharField(max_length=150, verbose_name='usuário no sistema')),
                ('criado_em', models.DateTimeField(auto_now_add=True, verbose_name='criado em')),
                ('ambiente', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='judicial.ambiente', verbose_name='ambiente')),
                ('usuario', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='lotes_ingestao', to=settings.AUTH_USER_MODEL, verbose_name='usuário')),
            ],
            options={
                'verbose_name': 'lote de ingestão',
                'verbose_name_plural': 'lotes de ingestão',
                'ordering': ['-criado_em'],
            },
        ),
        migrations.CreateModel(
            name='ArquivoIngerido',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('id_documento', models.CharField(max_length=100, verbose_name='identificador do documento')),
                ('nome', models.CharField(blank=True, max_length=255, verbose_name='nome')),
                ('descricao', models.CharField(blank=True, max_length=255, verbose_name='descrição')),
                ('tipo_local', models.CharField(blank=True, max_length=20, verbose_name='tipo de documento (código local)')),
                ('evento', models.PositiveIntegerField(blank=True, help_text='Número do evento no processo: o oficial do tribunal, quando houver (judicial/docs/0007).', null=True, verbose_name='evento')),
                ('sequencia', models.PositiveIntegerField(blank=True, help_text='Ordem do documento no evento: a do tribunal (ordinal do rótulo no eproc), senão a data e hora em que foi anexado (judicial/docs/0007).', null=True, verbose_name='sequência no evento')),
                ('situacao', models.CharField(choices=[('pendente', 'Na fila'), ('baixando', 'Baixando'), ('reconhecendo', 'Reconhecendo texto'), ('pronto', 'Pronto'), ('parcial', 'Texto parcial'), ('sem_texto', 'Sem texto'), ('aguardando_senha', 'Aguardando senha'), ('erro', 'Erro')], db_index=True, default='pendente', max_length=20, verbose_name='situação')),
                ('mensagem', models.TextField(blank=True, verbose_name='mensagem')),
                ('arquivo', models.FileField(blank=True, max_length=255, storage=ingestao.models._armazenamento, upload_to=ingestao.models._caminho, verbose_name='arquivo original')),
                ('mimetype', models.CharField(blank=True, max_length=100, verbose_name='tipo do arquivo')),
                ('tamanho', models.PositiveBigIntegerField(blank=True, null=True, verbose_name='tamanho (bytes)')),
                ('sha256', models.CharField(blank=True, db_index=True, max_length=64, verbose_name='SHA-256')),
                ('codificacao', models.CharField(blank=True, max_length=50, verbose_name='codificação informada pelo tribunal')),
                ('atualizado_em', models.DateTimeField(auto_now=True, verbose_name='atualizado em')),
                ('lote', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='arquivos', to='ingestao.loteingestao', verbose_name='lote')),
            ],
            options={
                'verbose_name': 'arquivo ingerido',
                'verbose_name_plural': 'arquivos ingeridos',
                'ordering': ['pk'],
            },
        ),
        migrations.CreateModel(
            name='PaginaExtraida',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('numero', models.PositiveIntegerField(verbose_name='página')),
                ('situacao', models.CharField(choices=[('com_texto', 'Com texto'), ('em_branco', 'Em branco'), ('sem_texto', 'Digitalizada (sem texto)'), ('texto_ruim', 'Texto de baixa qualidade'), ('ilegivel', 'Ilegível mesmo com OCR')], db_index=True, max_length=20, verbose_name='situação')),
                ('metodo', models.CharField(choices=[('nativo', 'Texto do próprio arquivo'), ('ocr_tesseract', 'OCR (Tesseract)'), ('ocr_rapid', 'OCR (RapidOCR)')], default='nativo', max_length=20, verbose_name='método de extração')),
                ('texto', models.TextField(blank=True, verbose_name='texto')),
                ('caracteres', models.PositiveIntegerField(default=0, verbose_name='caracteres (sem espaços)')),
                ('qualidade', models.FloatField(blank=True, null=True, verbose_name='qualidade do texto (0 a 1)')),
                ('confianca', models.FloatField(blank=True, null=True, verbose_name='confiança do OCR (0 a 1)')),
                ('leituras', models.JSONField(blank=True, default=list, verbose_name='leituras do OCR')),
                ('maior_imagem', models.PositiveBigIntegerField(default=0, verbose_name='maior imagem (pixels)')),
                ('desenho', models.PositiveBigIntegerField(default=0, verbose_name='fluxo de desenho (bytes)')),
                ('arquivo', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='paginas', to='ingestao.arquivoingerido', verbose_name='arquivo')),
            ],
            options={
                'verbose_name': 'página extraída',
                'verbose_name_plural': 'páginas extraídas',
                'ordering': ['arquivo', 'numero'],
            },
        ),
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
            },
        ),
        migrations.AddConstraint(
            model_name='arquivoingerido',
            constraint=models.UniqueConstraint(fields=('lote', 'id_documento'), name='ingestao_arquivo_unico_por_lote'),
        ),
        migrations.AddConstraint(
            model_name='paginaextraida',
            constraint=models.UniqueConstraint(fields=('arquivo', 'numero'), name='ingestao_pagina_unica_por_arquivo'),
        ),
        migrations.AddConstraint(
            model_name='tipomarcadoaplicado',
            constraint=models.UniqueConstraint(fields=('sistema', 'codigo'), name='ingestao_tipo_marcado_aplicado_unico'),
        ),
    ]
