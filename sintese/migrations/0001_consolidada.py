"""Estado do módulo da síntese até a 0021, numa migração só (core/docs/0004).

Substitui as migrações antigas (replaces): banco que já as aplicou só registra esta como aplicada; banco
novo roda só esta. Os cadastros que as antigas carregavam vêm de arquivos de dados a cada migrate.
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    replaces = [
        ('sintese', '0001_initial'),
        ('sintese', '0002_unidades'),
        ('sintese', '0003_perfis_da_execucao'),
        ('sintese', '0004_mapeamento'),
        ('sintese', '0005_vinculacao_e_vigencia'),
        ('sintese', '0006_fases'),
        ('sintese', '0007_consolidacao'),
        ('sintese', '0008_escore'),
        ('sintese', '0009_decisao'),
        ('sintese', '0010_perspectiva'),
        ('sintese', '0011_partes_da_execucao'),
        ('sintese', '0012_vigencia_ampliada'),
        ('sintese', '0013_intimacoes_da_execucao'),
        ('sintese', '0014_modo_degradado'),
        ('sintese', '0015_replay_de'),
        ('sintese', '0016_marcado_para'),
        ('sintese', '0017_fase_trecho'),
        ('sintese', '0018_residuo_contexto'),
        ('sintese', '0019_residuo_documento_nao_ingerido'),
        ('sintese', '0020_ordem_dos_documentos_do_evento'),
        ('sintese', '0021_resultado_do_vinculo'),
    ]

    dependencies = [
        ('ingestao', '0001_consolidada'),
        ('judicial', '0001_consolidada'),
        ('openrouter', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='Execucao',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('estado', models.CharField(choices=[('preparando', 'Preparando'), ('preparada', 'Retrato e índice prontos'), ('ordenando', 'Ordenando os documentos de cada evento'), ('mapeando', 'Analisando as peças'), ('mapeada', 'Peças analisadas'), ('vinculando', 'Ligando as peças'), ('vinculada', 'Peças ligadas'), ('consolidando', 'Redigindo as fases'), ('consolidada', 'Aguardando a sua revisão'), ('confirmada', 'Confirmada'), ('rejeitada', 'Rejeitada'), ('descartada', 'Descartada'), ('falhou', 'Falhou')], default='preparando', max_length=20, verbose_name='estado')),
                ('teto_sigilo', models.PositiveSmallIntegerField(default=0, help_text='Maior nível de sigilo que pode ir ao provedor nesta execução (sintese/docs/0007).', verbose_name='teto de sigilo')),
                ('perfis', models.JSONField(blank=True, default=dict, help_text='Retrato da configuração de cada perfil, por etapa, fixado no início (openrouter/docs/0003).', verbose_name='perfis de IA')),
                ('perspectiva', models.JSONField(blank=True, default=dict, help_text='O polo sob cuja perspectiva a síntese é redigida (polo, descrição do polo; sintese/docs/0015); vazio: visão neutra. As execuções anteriores à 0015 guardam uma parte (nome, polo, descrição do polo).', verbose_name='perspectiva')),
                ('partes', models.JSONField(blank=True, default=list, help_text='As partes do processo na preparação, na ordem do processo: [{nome, polo, polo_descricao}] (planos/olhadinha.md, E1). As etapas seguintes usam estas, não as do processo atualizado.', verbose_name='partes')),
                ('intimacoes', models.JSONField(blank=True, help_text='Cópia, na montagem, das intimações pendentes do dono no processo (planos/olhadinha.md, E4): [{tipo, prazo, disponibilizada_em, evento, urgente, prazo_aberto, destinatario, polo, polo_descricao, ligacao, documento}]. Vazio (nulo): execução anterior à E4 ou não montada.', null=True, verbose_name='intimações pendentes')),
                ('intimacoes_consultadas_em', models.DateTimeField(blank=True, help_text='A última consulta completa aos avisos do tribunal antes da cópia.', null=True, verbose_name='intimações consultadas em')),
                ('eventos_por_ordenar', models.PositiveIntegerField(default=0, help_text='Contador do fan-in da ordem dos documentos de cada evento (sintese/docs/0048).', verbose_name='eventos por ordenar')),
                ('unidades_restantes', models.PositiveIntegerField(default=0, help_text='Contador do fan-in do MAP (sintese/docs/0002): a tarefa que o leva a zero avança a execução.', verbose_name='unidades por analisar')),
                ('pecas_por_vincular', models.PositiveIntegerField(default=0, help_text='Contador do fan-in do resíduo da vinculação (camada 4, pela LLM; sintese/docs/0002).', verbose_name='peças por vincular')),
                ('sem_ia_desde_fase', models.PositiveIntegerField(blank=True, help_text='Modo degradado (S10.4, sintese/docs/0031): desta fase em diante, a síntese traz só a linha do tempo, montada sem IA. 1: o dono escolheu só a linha do tempo; maior: a redação daquela fase falhou. Vazio: a síntese inteira pela IA.', null=True, verbose_name='sem IA desde a fase')),
                ('escore', models.PositiveSmallIntegerField(blank=True, help_text='0 a 100, pelos alertas (sintese/dados/verificacao.toml).', null=True, verbose_name='escore de confiança')),
                ('versao_escore', models.PositiveSmallIntegerField(blank=True, null=True, verbose_name='versão da fórmula do escore')),
                ('indice', models.TextField(blank=True, verbose_name='índice do processo')),
                ('indice_sha256', models.CharField(blank=True, help_text='O do índice da preparação, antes da ordem dos documentos de cada evento (sintese/docs/0048): é o que o replay compara.', max_length=64, verbose_name='SHA-256 do índice')),
                ('criada_em', models.DateTimeField(auto_now_add=True, verbose_name='criada em')),
                ('replay_de', models.ForeignKey(blank=True, help_text='A execução refeita por esta com o mesmo retrato dos perfis (replay_sintese, S10.3; sintese/docs/0032).', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='replays', to='sintese.execucao', verbose_name='replay de')),
            ],
            options={
                'verbose_name': 'execução',
                'verbose_name_plural': 'execuções',
                'ordering': ['-criada_em', '-pk'],
            },
        ),
        migrations.CreateModel(
            name='DocumentoAnalisado',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('id_documento', models.CharField(max_length=100, verbose_name='identificador do documento')),
                ('id_principal', models.CharField(blank=True, max_length=100, verbose_name='documento principal')),
                ('id_movimento', models.CharField(blank=True, max_length=50, verbose_name='movimento')),
                ('sha256', models.CharField(blank=True, max_length=64, verbose_name='SHA-256 do arquivo')),
                ('tipo_codigo', models.IntegerField(blank=True, null=True, verbose_name='tipo (código do tribunal)')),
                ('tipo_local', models.CharField(blank=True, max_length=20, verbose_name='tipo (código local)')),
                ('rotulo', models.CharField(blank=True, max_length=50, verbose_name='rótulo')),
                ('descricao', models.CharField(blank=True, max_length=500, verbose_name='descrição')),
                ('natureza', models.CharField(blank=True, help_text='Pela tabela de tipos decisórios (sintese/dados); vazio se não decisório.', max_length=20, verbose_name='natureza do ato')),
                ('data_hora', models.DateTimeField(blank=True, null=True, verbose_name='data e hora')),
                ('mimetype', models.CharField(blank=True, max_length=100, verbose_name='tipo do conteúdo')),
                ('nivel_sigilo', models.PositiveSmallIntegerField(blank=True, null=True, verbose_name='nível de sigilo')),
                ('evento', models.PositiveIntegerField(blank=True, null=True, verbose_name='evento')),
                ('sequencia', models.PositiveIntegerField(blank=True, null=True, verbose_name='sequência no evento')),
                ('chave_ordem', models.PositiveIntegerField(help_text='1 = o primeiro documento do processo.', verbose_name='posição no processo')),
                ('situacao', models.CharField(choices=[('pronto', 'Texto pronto'), ('parcial', 'Texto parcial'), ('sem_texto', 'Sem texto'), ('nao_ingerido', 'Não ingerido'), ('bloqueado', 'Bloqueado por sigilo')], max_length=20, verbose_name='situação')),
                ('paginas', models.PositiveIntegerField(default=0, verbose_name='páginas')),
                ('qualidade_media', models.FloatField(blank=True, null=True, verbose_name='qualidade média do texto')),
                ('arquivo', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='ingestao.arquivoingerido', verbose_name='arquivo ingerido')),
                ('execucao', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='documentos', to='sintese.execucao', verbose_name='execução')),
            ],
            options={
                'verbose_name': 'documento analisado',
                'verbose_name_plural': 'documentos analisados',
                'ordering': ['chave_ordem'],
            },
        ),
        migrations.CreateModel(
            name='Alerta',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('regra', models.CharField(db_index=True, max_length=50, verbose_name='regra')),
                ('nivel', models.CharField(choices=[('info', 'Informação'), ('aviso', 'Aviso'), ('erro', 'Erro')], max_length=10, verbose_name='nível')),
                ('documentos', models.JSONField(blank=True, default=list, verbose_name='documentos (id_documento)')),
                ('mensagem', models.TextField(verbose_name='mensagem')),
                ('execucao', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='alertas', to='sintese.execucao', verbose_name='execução')),
            ],
            options={
                'verbose_name': 'alerta',
                'verbose_name_plural': 'alertas',
                'ordering': ['pk'],
            },
        ),
        migrations.CreateModel(
            name='Extracao',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('unidade_sha256', models.CharField(max_length=64, verbose_name='SHA-256 da unidade')),
                ('retrato_hash', models.CharField(max_length=64, verbose_name='hash do retrato do perfil')),
                ('versao_esquema', models.PositiveSmallIntegerField(verbose_name='versão do esquema')),
                ('resultado', models.JSONField(verbose_name='resultado')),
                ('modelo_usado', models.CharField(blank=True, max_length=200, verbose_name='modelo usado')),
                ('criada_em', models.DateTimeField(auto_now_add=True, verbose_name='criada em')),
                ('geracao', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='openrouter.geracao', verbose_name='geração')),
                ('usuario', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='+', to=settings.AUTH_USER_MODEL, verbose_name='usuário')),
            ],
            options={
                'verbose_name': 'extração',
                'verbose_name_plural': 'extrações',
            },
        ),
        migrations.CreateModel(
            name='Fase',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('ordem', models.PositiveIntegerField(help_text='1 = a primeira fase do processo.', verbose_name='ordem')),
                ('tipo', models.CharField(max_length=20, verbose_name='fase')),
                ('ciclo', models.PositiveIntegerField(default=1, help_text='Quantas vezes o processo entrou nesta fase.', verbose_name='ciclo')),
                ('evento_inicial', models.PositiveIntegerField(blank=True, null=True, verbose_name='primeiro evento')),
                ('evento_final', models.PositiveIntegerField(blank=True, null=True, verbose_name='último evento')),
                ('origem', models.CharField(choices=[('classe', 'Classe do processo'), ('movimento', 'Movimento da TPU'), ('documento', 'Tipo do documento'), ('reabertura', 'Reabertura'), ('trecho', 'Marco de trecho da fase'), ('tamanho', 'Divisão por tamanho')], max_length=20, verbose_name='aberta por')),
                ('codigo_tpu', models.IntegerField(blank=True, null=True, verbose_name='código da TPU que a abriu')),
                ('trecho', models.CharField(blank=True, help_text='Trecho de uma fase longa: "desde a progressão de regime, evento 89" ou "continuação" (sintese/docs/0037).', max_length=120, verbose_name='trecho')),
                ('execucao', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='fases', to='sintese.execucao', verbose_name='execução')),
            ],
            options={
                'verbose_name': 'fase',
                'verbose_name_plural': 'fases',
                'ordering': ['ordem'],
            },
        ),
        migrations.CreateModel(
            name='EstadoFase',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('situacao', models.CharField(choices=[('consolidada', 'Consolidada pelo modelo de IA'), ('sem_pecas', 'Sem peças analisadas (estado repetido)'), ('sem_ia', 'Sem IA: só a vigência pelos movimentos (linha do tempo)')], max_length=20, verbose_name='situação')),
                ('delta', models.JSONField(blank=True, default=dict, verbose_name='delta')),
                ('estado', models.JSONField(default=dict, verbose_name='estado ao fim da fase')),
                ('criado_em', models.DateTimeField(auto_now_add=True, verbose_name='em')),
                ('geracao', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='openrouter.geracao', verbose_name='geração')),
                ('execucao', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='estados', to='sintese.execucao', verbose_name='execução')),
                ('fase', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='estado', to='sintese.fase', verbose_name='fase')),
            ],
            options={
                'verbose_name': 'estado da fase',
                'verbose_name_plural': 'estados das fases',
            },
        ),
        migrations.CreateModel(
            name='MovimentoAnalisado',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('numero', models.PositiveIntegerField(verbose_name='evento')),
                ('id_movimento', models.CharField(blank=True, max_length=50, verbose_name='movimento')),
                ('data_hora', models.DateTimeField(blank=True, null=True, verbose_name='data e hora')),
                ('descricao', models.CharField(blank=True, max_length=500, verbose_name='descrição')),
                ('codigo_nacional', models.IntegerField(blank=True, null=True, verbose_name='código nacional')),
                ('codigo_pai_nacional', models.IntegerField(blank=True, null=True, verbose_name='código nacional do pai')),
                ('codigo_local', models.BigIntegerField(blank=True, null=True, verbose_name='código local')),
                ('nivel_sigilo', models.PositiveSmallIntegerField(blank=True, null=True, verbose_name='nível de sigilo')),
                ('eventos_referidos', models.JSONField(blank=True, default=list, verbose_name='eventos referidos')),
                ('marcado_para', models.DateTimeField(blank=True, help_text='Data e hora marcadas nos complementos (audiência; sintese/docs/0036).', null=True, verbose_name='marcado para')),
                ('local_marcado', models.CharField(blank=True, max_length=255, verbose_name='local marcado')),
                ('execucao', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='movimentos', to='sintese.execucao', verbose_name='execução')),
            ],
            options={
                'verbose_name': 'movimento analisado',
                'verbose_name_plural': 'movimentos analisados',
                'ordering': ['numero'],
            },
        ),
        migrations.CreateModel(
            name='NarrativaFase',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('versao', models.PositiveIntegerField(default=1, verbose_name='versão')),
                ('texto', models.TextField(verbose_name='texto')),
                ('origem', models.CharField(choices=[('llm', 'Modelo de IA'), ('automatica', 'Texto automático (sem peças ou sem resposta do modelo)'), ('linha_do_tempo', 'Linha do tempo dos eventos, sem IA')], max_length=20, verbose_name='origem')),
                ('criada_em', models.DateTimeField(auto_now_add=True, verbose_name='em')),
                ('execucao', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='narrativas', to='sintese.execucao', verbose_name='execução')),
                ('fase', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='narrativas', to='sintese.fase', verbose_name='fase')),
                ('geracao', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='openrouter.geracao', verbose_name='geração')),
            ],
            options={
                'verbose_name': 'narrativa da fase',
                'verbose_name_plural': 'narrativas das fases',
            },
        ),
        migrations.CreateModel(
            name='OrdemDoEvento',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('evento', models.PositiveIntegerField(verbose_name='evento')),
                ('situacao', models.CharField(choices=[('ordenada', 'Ordenada pelo modelo de IA'), ('reaproveitada', 'Ordem reaproveitada'), ('falhou', 'Ficou a ordem do tribunal'), ('bloqueada', 'Bloqueada por sigilo')], max_length=20, verbose_name='situação')),
                ('documentos', models.JSONField(blank=True, default=list, help_text='[{documento, data_do_ato, motivo}] na ordem avaliada (id_documento, sem o prefixo doc:).', verbose_name='documentos na ordem')),
                ('justificativa', models.TextField(blank=True, verbose_name='justificativa')),
                ('chave', models.CharField(max_length=64, verbose_name='SHA-256 do conteúdo enviado')),
                ('retrato_hash', models.CharField(blank=True, max_length=64, verbose_name='hash do retrato do perfil')),
                ('motivo', models.CharField(blank=True, help_text='Por que falhou (sem conteúdo do processo).', max_length=500, verbose_name='motivo')),
                ('criado_em', models.DateTimeField(auto_now_add=True, verbose_name='em')),
                ('execucao', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='ordens', to='sintese.execucao', verbose_name='execução')),
                ('geracao', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='openrouter.geracao', verbose_name='geração')),
            ],
            options={
                'verbose_name': 'ordem do evento',
                'verbose_name_plural': 'ordens dos eventos',
            },
        ),
        migrations.CreateModel(
            name='ResiduoVinculo',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('situacao', models.CharField(choices=[('vinculada', 'Vinculada'), ('sem_vinculo', 'Não se refere a peça anterior'), ('contexto', 'Refere-se ao contexto do processo'), ('nao_ingerida', 'Responde a documento não ingerido'), ('indeterminada', 'Indeterminada'), ('bloqueada', 'Bloqueada por sigilo'), ('falhou', 'Falhou')], max_length=20, verbose_name='situação')),
                ('candidatos', models.JSONField(blank=True, default=list, verbose_name='candidatos (id_documento)')),
                ('motivo', models.CharField(blank=True, help_text='Por que falhou (sem conteúdo do processo).', max_length=500, verbose_name='motivo')),
                ('documento_citado', models.CharField(blank=True, help_text='id_documento do candidato não ingerido a que a peça responde (situação "nao_ingerida"; sintese/docs/0046).', max_length=100, verbose_name='documento não ingerido indicado')),
                ('criado_em', models.DateTimeField(auto_now_add=True, verbose_name='em')),
                ('documento', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='+', to='sintese.documentoanalisado', verbose_name='documento')),
                ('execucao', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='residuos', to='sintese.execucao', verbose_name='execução')),
            ],
            options={
                'verbose_name': 'resíduo da vinculação',
                'verbose_name_plural': 'resíduos da vinculação',
            },
        ),
        migrations.CreateModel(
            name='Sintese',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('criada_em', models.DateTimeField(auto_now_add=True, verbose_name='criada em')),
                ('processo', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='+', to='judicial.processo', verbose_name='processo')),
                ('usuario', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='sinteses', to=settings.AUTH_USER_MODEL, verbose_name='usuário')),
            ],
            options={
                'verbose_name': 'síntese',
                'verbose_name_plural': 'sínteses',
            },
        ),
        migrations.AddField(
            model_name='execucao',
            name='sintese',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='execucoes', to='sintese.sintese', verbose_name='síntese'),
        ),
        migrations.CreateModel(
            name='StatusDecisao',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('situacao', models.CharField(choices=[('vigente', 'Vigente'), ('recurso_pendente', 'Vigente, com recurso pendente'), ('mantida', 'Mantida em recurso'), ('parcialmente_reformada', 'Parcialmente reformada'), ('reformada', 'Reformada'), ('revogada', 'Revogada'), ('reconsiderada', 'Reconsiderada'), ('anulada', 'Anulada'), ('cassada', 'Cassada'), ('suspensa', 'Suspensa'), ('modificada_por_embargos', 'Modificada por embargos de declaração'), ('substituida', 'Substituída por decisão posterior')], max_length=30, verbose_name='situação')),
                ('origem', models.CharField(blank=True, choices=[('movimento', 'Movimento do tribunal'), ('consolidacao', 'Leitura das peças'), ('recurso', 'Julgamento de recurso')], help_text='Vazia: a decisão nunca mudou de situação (ou execução anterior à E3).', max_length=15, verbose_name='origem da situação')),
                ('evento', models.PositiveIntegerField(blank=True, null=True, verbose_name='evento que alterou')),
                ('alterada_por', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='+', to='sintese.documentoanalisado', verbose_name='peça que alterou')),
                ('documento', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='+', to='sintese.documentoanalisado', verbose_name='decisão')),
                ('execucao', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='status_decisoes', to='sintese.execucao', verbose_name='execução')),
                ('recurso', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='+', to='sintese.documentoanalisado', verbose_name='último recurso')),
            ],
            options={
                'verbose_name': 'vigência da decisão',
                'verbose_name_plural': 'vigência das decisões',
            },
        ),
        migrations.CreateModel(
            name='TransicaoExecucao',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('de', models.CharField(choices=[('preparando', 'Preparando'), ('preparada', 'Retrato e índice prontos'), ('ordenando', 'Ordenando os documentos de cada evento'), ('mapeando', 'Analisando as peças'), ('mapeada', 'Peças analisadas'), ('vinculando', 'Ligando as peças'), ('vinculada', 'Peças ligadas'), ('consolidando', 'Redigindo as fases'), ('consolidada', 'Aguardando a sua revisão'), ('confirmada', 'Confirmada'), ('rejeitada', 'Rejeitada'), ('descartada', 'Descartada'), ('falhou', 'Falhou')], max_length=20, verbose_name='de')),
                ('para', models.CharField(choices=[('preparando', 'Preparando'), ('preparada', 'Retrato e índice prontos'), ('ordenando', 'Ordenando os documentos de cada evento'), ('mapeando', 'Analisando as peças'), ('mapeada', 'Peças analisadas'), ('vinculando', 'Ligando as peças'), ('vinculada', 'Peças ligadas'), ('consolidando', 'Redigindo as fases'), ('consolidada', 'Aguardando a sua revisão'), ('confirmada', 'Confirmada'), ('rejeitada', 'Rejeitada'), ('descartada', 'Descartada'), ('falhou', 'Falhou')], max_length=20, verbose_name='para')),
                ('motivo', models.CharField(blank=True, max_length=500, verbose_name='motivo')),
                ('em', models.DateTimeField(auto_now_add=True, verbose_name='em')),
                ('autor', models.ForeignKey(blank=True, help_text='Vazio: o próprio sistema.', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL, verbose_name='autor')),
                ('execucao', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='transicoes', to='sintese.execucao', verbose_name='execução')),
            ],
            options={
                'verbose_name': 'transição da execução',
                'verbose_name_plural': 'transições da execução',
                'ordering': ['em', 'pk'],
            },
        ),
        migrations.CreateModel(
            name='UnidadeAnalise',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('ordem', models.PositiveIntegerField(help_text='1 = a primeira faixa de páginas.', verbose_name='ordem no documento')),
                ('pagina_inicial', models.PositiveIntegerField(verbose_name='página inicial')),
                ('pagina_final', models.PositiveIntegerField(verbose_name='página final')),
                ('formal', models.BooleanField(default=False, help_text='Tipo formal: não vai à LLM (sintese/dados).', verbose_name='formal')),
                ('tokens', models.PositiveIntegerField(verbose_name='tokens (estimados)')),
                ('sha256', models.CharField(max_length=64, verbose_name='SHA-256 do texto')),
                ('paginas_sem_texto', models.PositiveIntegerField(default=0, help_text='Ilegíveis, digitalizadas sem OCR ou com texto ruim.', verbose_name='páginas sem texto aproveitável')),
                ('qualidade_media', models.FloatField(blank=True, null=True, verbose_name='qualidade média do texto')),
                ('documento', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='unidades', to='sintese.documentoanalisado', verbose_name='documento')),
                ('execucao', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='unidades', to='sintese.execucao', verbose_name='execução')),
            ],
            options={
                'verbose_name': 'unidade de análise',
                'verbose_name_plural': 'unidades de análise',
                'ordering': ['documento__chave_ordem', 'ordem'],
            },
        ),
        migrations.CreateModel(
            name='MapeamentoUnidade',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('situacao', models.CharField(choices=[('extraida', 'Analisada'), ('reaproveitada', 'Análise reaproveitada'), ('dispensada', 'Documento formal (só no índice)'), ('bloqueada', 'Bloqueada por sigilo'), ('falhou', 'Falhou')], max_length=20, verbose_name='situação')),
                ('motivo', models.CharField(blank=True, help_text='Por que falhou (sem conteúdo do processo).', max_length=500, verbose_name='motivo')),
                ('criado_em', models.DateTimeField(auto_now_add=True, verbose_name='em')),
                ('execucao', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='mapeamentos', to='sintese.execucao', verbose_name='execução')),
                ('extracao', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='sintese.extracao', verbose_name='extração')),
                ('unidade', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='mapeamento', to='sintese.unidadeanalise', verbose_name='unidade')),
            ],
            options={
                'verbose_name': 'mapeamento da unidade',
                'verbose_name_plural': 'mapeamentos das unidades',
            },
        ),
        migrations.CreateModel(
            name='VersaoSintese',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('numero', models.PositiveIntegerField(verbose_name='número')),
                ('markdown', models.TextField(verbose_name='texto (Markdown)')),
                ('origem', models.CharField(choices=[('gerada', 'Gerada'), ('editada', 'Editada pelo usuário')], max_length=20, verbose_name='origem')),
                ('ultimo_documento', models.CharField(blank=True, max_length=100, verbose_name='último documento considerado')),
                ('sigilo_maximo', models.PositiveSmallIntegerField(blank=True, null=True, verbose_name='sigilo máximo das fontes')),
                ('criada_em', models.DateTimeField(auto_now_add=True, verbose_name='em')),
                ('execucao', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='versoes', to='sintese.execucao', verbose_name='execução')),
                ('versao_base', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='sintese.versaosintese', verbose_name='versão base')),
            ],
            options={
                'verbose_name': 'versão da síntese',
                'verbose_name_plural': 'versões da síntese',
                'ordering': ['numero'],
            },
        ),
        migrations.CreateModel(
            name='DecisaoGate',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('decisao', models.CharField(choices=[('confirmar', 'Confirmou'), ('editar', 'Editou'), ('rejeitar', 'Rejeitou'), ('descartar', 'Descartou')], max_length=20, verbose_name='decisão')),
                ('comentario', models.TextField(blank=True, verbose_name='comentário')),
                ('escore', models.PositiveSmallIntegerField(blank=True, null=True, verbose_name='escore')),
                ('versao_escore', models.PositiveSmallIntegerField(blank=True, null=True, verbose_name='versão do escore')),
                ('alertas', models.JSONField(blank=True, default=dict, help_text='Contagem por nível.', verbose_name='alertas no momento')),
                ('em', models.DateTimeField(auto_now_add=True, verbose_name='em')),
                ('corrige', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='sintese.decisaogate', verbose_name='decisão corrigida')),
                ('usuario', models.ForeignKey(blank=True, help_text='Vazio: o próprio sistema.', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL, verbose_name='usuário')),
                ('execucao', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='decisoes', to='sintese.execucao', verbose_name='execução')),
                ('versao_avaliada', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='+', to='sintese.versaosintese', verbose_name='versão avaliada')),
                ('versao_resultante', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='+', to='sintese.versaosintese', verbose_name='versão resultante')),
            ],
            options={
                'verbose_name': 'decisão sobre a síntese',
                'verbose_name_plural': 'decisões sobre a síntese',
                'ordering': ['em', 'pk'],
            },
        ),
        migrations.CreateModel(
            name='Vinculo',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('relacao', models.CharField(max_length=20, verbose_name='relação')),
                ('resultado', models.CharField(blank=True, help_text='O que a origem decidiu sobre o destino, pela leitura da referência (sintese/docs/0049): homologado, deferido... ou nao_se_aplica. Vazio: sem essa leitura (outras camadas, extrações anteriores à 0049).', max_length=30, verbose_name='resultado')),
                ('camada', models.CharField(choices=[('estrutural', 'Referência do tribunal'), ('extracao', 'Análise da peça'), ('residuo', 'Modelo de IA, entre candidatos')], max_length=20, verbose_name='camada')),
                ('confianca', models.CharField(choices=[('alta', 'Alta'), ('media', 'Média'), ('baixa', 'Baixa'), ('llm', 'Modelo de IA')], max_length=10, verbose_name='confiança')),
                ('evidencia', models.CharField(blank=True, max_length=500, verbose_name='evidência')),
                ('trecho', models.JSONField(blank=True, help_text='{"pagina": N, "texto": "..."}', null=True, verbose_name='trecho da peça')),
                ('destino', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='vinculos_de_entrada', to='sintese.documentoanalisado', verbose_name='destino')),
                ('execucao', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='vinculos', to='sintese.execucao', verbose_name='execução')),
                ('geracao', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='openrouter.geracao', verbose_name='geração')),
                ('origem', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='vinculos_de_saida', to='sintese.documentoanalisado', verbose_name='origem')),
            ],
            options={
                'verbose_name': 'vínculo',
                'verbose_name_plural': 'vínculos',
                'ordering': ['origem__chave_ordem', 'destino__chave_ordem'],
            },
        ),
        migrations.AddConstraint(
            model_name='documentoanalisado',
            constraint=models.UniqueConstraint(fields=('execucao', 'id_documento'), name='documento_analisado_unico'),
        ),
        migrations.AddConstraint(
            model_name='documentoanalisado',
            constraint=models.UniqueConstraint(fields=('execucao', 'chave_ordem'), name='documento_analisado_ordem_unica'),
        ),
        migrations.AddConstraint(
            model_name='extracao',
            constraint=models.UniqueConstraint(fields=('usuario', 'unidade_sha256', 'retrato_hash', 'versao_esquema'), name='extracao_unica_por_cache'),
        ),
        migrations.AddConstraint(
            model_name='fase',
            constraint=models.UniqueConstraint(fields=('execucao', 'ordem'), name='fase_unica_por_ordem'),
        ),
        migrations.AddConstraint(
            model_name='movimentoanalisado',
            constraint=models.UniqueConstraint(fields=('execucao', 'numero'), name='movimento_analisado_unico'),
        ),
        migrations.AddConstraint(
            model_name='narrativafase',
            constraint=models.UniqueConstraint(fields=('fase', 'versao'), name='narrativa_unica_por_versao'),
        ),
        migrations.AddConstraint(
            model_name='ordemdoevento',
            constraint=models.UniqueConstraint(fields=('execucao', 'evento'), name='ordem_do_evento_unica'),
        ),
        migrations.AddConstraint(
            model_name='residuovinculo',
            constraint=models.UniqueConstraint(fields=('execucao', 'documento'), name='residuo_vinculo_unico'),
        ),
        migrations.AddConstraint(
            model_name='sintese',
            constraint=models.UniqueConstraint(fields=('usuario', 'processo'), name='sintese_unica_por_processo'),
        ),
        migrations.AddConstraint(
            model_name='statusdecisao',
            constraint=models.UniqueConstraint(fields=('execucao', 'documento'), name='status_decisao_unico'),
        ),
        migrations.AddConstraint(
            model_name='transicaoexecucao',
            constraint=models.UniqueConstraint(fields=('execucao', 'para'), name='transicao_unica_por_destino'),
        ),
        migrations.AddConstraint(
            model_name='unidadeanalise',
            constraint=models.UniqueConstraint(fields=('documento', 'ordem'), name='unidade_analise_unica'),
        ),
        migrations.AddConstraint(
            model_name='versaosintese',
            constraint=models.UniqueConstraint(fields=('execucao', 'numero'), name='versao_sintese_unica'),
        ),
        migrations.AddConstraint(
            model_name='vinculo',
            constraint=models.UniqueConstraint(fields=('execucao', 'origem', 'destino'), name='vinculo_unico'),
        ),
        migrations.AddConstraint(
            model_name='vinculo',
            constraint=models.CheckConstraint(condition=models.Q(('origem', models.F('destino')), _negated=True), name='vinculo_nao_reflexivo'),
        ),
    ]
