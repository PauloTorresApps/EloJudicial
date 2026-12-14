"""Síntese cronológica dos processos (planos/sintese.md, seção 5).

Pertence ao usuário (como os lotes, ingestao/docs/0009). Os modelos não vão para o admin e o __str__
não traz dados do processo. Retrato e alertas de uma execução são imutáveis (comum.Imutavel).
"""

from django.conf import settings
from django.db import models

from .comum import Imutavel, numero_exibido


class Sintese(models.Model):
    """A síntese de um processo do usuário; cada geração é uma Execucao."""

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='sinteses',
                                verbose_name='usuário')
    # O processo já é único por (usuário, ambiente, número): judicial_processo_unico.
    processo = models.ForeignKey('judicial.Processo', on_delete=models.CASCADE, related_name='+',
                                 verbose_name='processo')
    criada_em = models.DateTimeField('criada em', auto_now_add=True)

    class Meta:
        verbose_name = 'síntese'
        verbose_name_plural = 'sínteses'
        constraints = [models.UniqueConstraint(fields=['usuario', 'processo'], name='sintese_unica_por_processo')]

    def __str__(self):
        return f'Síntese #{self.pk}'


class Execucao(models.Model):
    """Uma rodada do pipeline. Os estados das etapas seguintes entram com elas (S4 em diante)."""

    class Estado(models.TextChoices):
        PREPARANDO = 'preparando', 'Preparando'
        PREPARADA = 'preparada', 'Retrato e índice prontos'
        ORDENANDO = 'ordenando', 'Ordenando os documentos de cada evento'
        MAPEANDO = 'mapeando', 'Analisando as peças'
        MAPEADA = 'mapeada', 'Peças analisadas'
        VINCULANDO = 'vinculando', 'Ligando as peças'
        VINCULADA = 'vinculada', 'Peças ligadas'
        CONSOLIDANDO = 'consolidando', 'Redigindo as fases'
        CONSOLIDADA = 'consolidada', 'Aguardando a sua revisão'
        CONFIRMADA = 'confirmada', 'Confirmada'
        REJEITADA = 'rejeitada', 'Rejeitada'
        DESCARTADA = 'descartada', 'Descartada'
        FALHOU = 'falhou', 'Falhou'

    sintese = models.ForeignKey(Sintese, on_delete=models.CASCADE, related_name='execucoes', verbose_name='síntese')
    estado = models.CharField('estado', max_length=20, choices=Estado, default=Estado.PREPARANDO)
    teto_sigilo = models.PositiveSmallIntegerField(
        'teto de sigilo', default=0,
        help_text='Maior nível de sigilo que pode ir ao provedor nesta execução (sintese/docs/0007).',
    )
    perfis = models.JSONField(
        'perfis de IA', default=dict, blank=True,
        help_text='Retrato da configuração de cada perfil, por etapa, fixado no início (openrouter/docs/0003).',
    )
    perspectiva = models.JSONField(
        'perspectiva', default=dict, blank=True,
        help_text='O polo sob cuja perspectiva a síntese é redigida (polo, descrição do polo; sintese/docs/0015); vazio: '
                  'visão neutra. As execuções anteriores à 0015 guardam uma parte (nome, polo, descrição do polo).',
    )
    partes = models.JSONField(
        'partes', default=list, blank=True,
        help_text='As partes do processo na preparação, na ordem do processo: [{nome, polo, polo_descricao}] '
                  '(planos/olhadinha.md, E1). As etapas seguintes usam estas, não as do processo atualizado.',
    )
    intimacoes = models.JSONField(
        'intimações pendentes', null=True, blank=True,
        help_text='Cópia, na montagem, das intimações pendentes do dono no processo (planos/olhadinha.md, E4): '
                  '[{tipo, prazo, disponibilizada_em, evento, urgente, prazo_aberto, destinatario, polo, '
                  'polo_descricao, ligacao, documento}]. Vazio (nulo): execução anterior à E4 ou não montada.',
    )
    intimacoes_consultadas_em = models.DateTimeField(
        'intimações consultadas em', null=True, blank=True,
        help_text='A última consulta completa aos avisos do tribunal antes da cópia.',
    )
    eventos_por_ordenar = models.PositiveIntegerField(
        'eventos por ordenar', default=0,
        help_text='Contador do fan-in da ordem dos documentos de cada evento (sintese/docs/0048).',
    )
    unidades_restantes = models.PositiveIntegerField(
        'unidades por analisar', default=0,
        help_text='Contador do fan-in do MAP (sintese/docs/0002): a tarefa que o leva a zero avança a execução.',
    )
    pecas_por_vincular = models.PositiveIntegerField(
        'peças por vincular', default=0,
        help_text='Contador do fan-in do resíduo da vinculação (camada 4, pela LLM; sintese/docs/0002).',
    )
    replay_de = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True, related_name='replays', verbose_name='replay de',
        help_text='A execução refeita por esta com o mesmo retrato dos perfis (replay_sintese, S10.3; sintese/docs/0032).',
    )
    sem_ia_desde_fase = models.PositiveIntegerField(
        'sem IA desde a fase', null=True, blank=True,
        help_text='Modo degradado (S10.4, sintese/docs/0031): desta fase em diante, a síntese traz só a linha do tempo, '
                  'montada sem IA. 1: o dono escolheu só a linha do tempo; maior: a redação daquela fase falhou. '
                  'Vazio: a síntese inteira pela IA.',
    )
    escore = models.PositiveSmallIntegerField('escore de confiança', null=True, blank=True,
                                              help_text='0 a 100, pelos alertas (sintese/dados/verificacao.toml).')
    versao_escore = models.PositiveSmallIntegerField('versão da fórmula do escore', null=True, blank=True)
    indice = models.TextField('índice do processo', blank=True)
    indice_sha256 = models.CharField(
        'SHA-256 do índice', max_length=64, blank=True,
        help_text='O do índice da preparação, antes da ordem dos documentos de cada evento (sintese/docs/0048): é o que '
                  'o replay compara.')
    criada_em = models.DateTimeField('criada em', auto_now_add=True)

    class Meta:
        verbose_name = 'execução'
        verbose_name_plural = 'execuções'
        ordering = ['-criada_em', '-pk']

    def __str__(self):
        return f'Execução #{self.pk}'


class DocumentoAnalisado(Imutavel):
    """O retrato de um documento do processo numa execução: os metadados e a situação do texto.

    Inclui os documentos não ingeridos (só metadados), para a síntese saber o que falta. A identidade é o
    id_documento (sintese/docs/0005); evento e sequência são só para exibição.
    """

    class Situacao(models.TextChoices):
        PRONTO = 'pronto', 'Texto pronto'
        PARCIAL = 'parcial', 'Texto parcial'
        SEM_TEXTO = 'sem_texto', 'Sem texto'
        NAO_INGERIDO = 'nao_ingerido', 'Não ingerido'
        BLOQUEADO = 'bloqueado', 'Bloqueado por sigilo'

    COM_TEXTO = (Situacao.PRONTO, Situacao.PARCIAL)

    execucao = models.ForeignKey(Execucao, on_delete=models.CASCADE, related_name='documentos', verbose_name='execução')
    id_documento = models.CharField('identificador do documento', max_length=100)
    id_principal = models.CharField('documento principal', max_length=100, blank=True)
    id_movimento = models.CharField('movimento', max_length=50, blank=True)
    arquivo = models.ForeignKey('ingestao.ArquivoIngerido', on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='+', verbose_name='arquivo ingerido')
    sha256 = models.CharField('SHA-256 do arquivo', max_length=64, blank=True)
    tipo_codigo = models.IntegerField('tipo (código do tribunal)', null=True, blank=True)
    tipo_local = models.CharField('tipo (código local)', max_length=20, blank=True)
    rotulo = models.CharField('rótulo', max_length=50, blank=True)
    descricao = models.CharField('descrição', max_length=500, blank=True)
    natureza = models.CharField('natureza do ato', max_length=20, blank=True,
                                help_text='Pela tabela de tipos decisórios (sintese/dados); vazio se não decisório.')
    data_hora = models.DateTimeField('data e hora', null=True, blank=True)
    mimetype = models.CharField('tipo do conteúdo', max_length=100, blank=True)
    nivel_sigilo = models.PositiveSmallIntegerField('nível de sigilo', null=True, blank=True)
    evento = models.PositiveIntegerField('evento', null=True, blank=True)
    sequencia = models.PositiveIntegerField('sequência no evento', null=True, blank=True)
    chave_ordem = models.PositiveIntegerField('posição no processo', help_text='1 = o primeiro documento do processo.')
    situacao = models.CharField('situação', max_length=20, choices=Situacao)
    paginas = models.PositiveIntegerField('páginas', default=0)
    qualidade_media = models.FloatField('qualidade média do texto', null=True, blank=True)

    class Meta:
        verbose_name = 'documento analisado'
        verbose_name_plural = 'documentos analisados'
        ordering = ['chave_ordem']
        constraints = [
            models.UniqueConstraint(fields=['execucao', 'id_documento'], name='documento_analisado_unico'),
            models.UniqueConstraint(fields=['execucao', 'chave_ordem'], name='documento_analisado_ordem_unica'),
        ]

    def __str__(self):
        return f'Documento analisado #{self.pk}'

    @property
    def numero_exibido(self):
        return numero_exibido(self.evento, self.sequencia)


class Alerta(Imutavel):
    class Nivel(models.TextChoices):
        INFO = 'info', 'Informação'
        AVISO = 'aviso', 'Aviso'
        ERRO = 'erro', 'Erro'

    execucao = models.ForeignKey(Execucao, on_delete=models.CASCADE, related_name='alertas', verbose_name='execução')
    regra = models.CharField('regra', max_length=50, db_index=True)
    nivel = models.CharField('nível', max_length=10, choices=Nivel)
    documentos = models.JSONField('documentos (id_documento)', default=list, blank=True)
    mensagem = models.TextField('mensagem')

    class Meta:
        verbose_name = 'alerta'
        verbose_name_plural = 'alertas'
        ordering = ['pk']

    def __str__(self):
        return f'Alerta #{self.pk}'

    @property
    def variante(self):
        """Cor da etiqueta do nível (unfold/helpers/label.html)."""
        return {self.Nivel.ERRO: 'danger', self.Nivel.AVISO: 'warning'}.get(self.nivel, 'info')


class UnidadeAnalise(Imutavel):
    """Trecho de um documento analisado de uma vez pela LLM (S2): o documento inteiro ou uma faixa de páginas.

    O texto não é copiado: vem das páginas extraídas (PaginaExtraida) na hora da análise; o sha256 é o do
    texto montado (sintese.unidades.montar_texto) e serve de chave do cache de extrações (sintese/docs/0006).
    """

    execucao = models.ForeignKey(Execucao, on_delete=models.CASCADE, related_name='unidades', verbose_name='execução')
    documento = models.ForeignKey(DocumentoAnalisado, on_delete=models.CASCADE, related_name='unidades',
                                  verbose_name='documento')
    ordem = models.PositiveIntegerField('ordem no documento', help_text='1 = a primeira faixa de páginas.')
    pagina_inicial = models.PositiveIntegerField('página inicial')
    pagina_final = models.PositiveIntegerField('página final')
    formal = models.BooleanField('formal', default=False, help_text='Tipo formal: não vai à LLM (sintese/dados).')
    tokens = models.PositiveIntegerField('tokens (estimados)')
    sha256 = models.CharField('SHA-256 do texto', max_length=64)
    paginas_sem_texto = models.PositiveIntegerField(
        'páginas sem texto aproveitável', default=0, help_text='Ilegíveis, digitalizadas sem OCR ou com texto ruim.')
    qualidade_media = models.FloatField('qualidade média do texto', null=True, blank=True)

    class Meta:
        verbose_name = 'unidade de análise'
        verbose_name_plural = 'unidades de análise'
        ordering = ['documento__chave_ordem', 'ordem']
        constraints = [models.UniqueConstraint(fields=['documento', 'ordem'], name='unidade_analise_unica')]

    def __str__(self):
        return f'Unidade de análise #{self.pk}'


class TransicaoExecucao(Imutavel):
    """Cada mudança de estado da execução. Única por (execução, estado de destino): duas tarefas concorrentes
    não avançam a mesma execução duas vezes (sintese/docs/0002)."""

    execucao = models.ForeignKey(Execucao, on_delete=models.CASCADE, related_name='transicoes', verbose_name='execução')
    de = models.CharField('de', max_length=20, choices=Execucao.Estado)
    para = models.CharField('para', max_length=20, choices=Execucao.Estado)
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                              related_name='+', verbose_name='autor', help_text='Vazio: o próprio sistema.')
    motivo = models.CharField('motivo', max_length=500, blank=True)
    em = models.DateTimeField('em', auto_now_add=True)

    class Meta:
        verbose_name = 'transição da execução'
        verbose_name_plural = 'transições da execução'
        ordering = ['em', 'pk']
        constraints = [models.UniqueConstraint(fields=['execucao', 'para'], name='transicao_unica_por_destino')]

    def __str__(self):
        return f'Execução #{self.execucao_id}: {self.de} → {self.para}'


class Extracao(Imutavel):
    """Saída validada do MAP para uma unidade: o cache das análises (sintese/docs/0006).

    Reaproveitada só pelo mesmo dono, com o mesmo texto (SHA-256 da unidade), o mesmo retrato do perfil e a
    mesma versão do esquema. Só as extrações válidas ficam aqui; as falhas ficam em MapeamentoUnidade.
    """

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+',
                                verbose_name='usuário')
    unidade_sha256 = models.CharField('SHA-256 da unidade', max_length=64)
    retrato_hash = models.CharField('hash do retrato do perfil', max_length=64)
    versao_esquema = models.PositiveSmallIntegerField('versão do esquema')
    resultado = models.JSONField('resultado')
    geracao = models.ForeignKey('openrouter.Geracao', on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='+', verbose_name='geração')
    modelo_usado = models.CharField('modelo usado', max_length=200, blank=True)
    criada_em = models.DateTimeField('criada em', auto_now_add=True)

    class Meta:
        verbose_name = 'extração'
        verbose_name_plural = 'extrações'
        constraints = [models.UniqueConstraint(fields=['usuario', 'unidade_sha256', 'retrato_hash', 'versao_esquema'],
                                               name='extracao_unica_por_cache')]

    def __str__(self):
        return f'Extração #{self.pk}'


class OrdemDoEvento(Imutavel):
    """A ordem dos documentos de um evento, avaliada pelo modelo de IA antes da indexação (sintese/docs/0048).

    Uma por (execução, evento) com dois ou mais documentos com texto; criada uma vez, ao fim (o que move o contador
    eventos_por_ordenar). Também é o cache: a ordem já avaliada para o mesmo dono, o mesmo conteúdo enviado (chave) e o
    mesmo retrato do perfil é reaproveitada, sem nova chamada.
    """

    class Situacao(models.TextChoices):
        ORDENADA = 'ordenada', 'Ordenada pelo modelo de IA'
        REAPROVEITADA = 'reaproveitada', 'Ordem reaproveitada'
        FALHOU = 'falhou', 'Ficou a ordem do tribunal'
        BLOQUEADA = 'bloqueada', 'Bloqueada por sigilo'

    COM_ORDEM = (Situacao.ORDENADA, Situacao.REAPROVEITADA)

    execucao = models.ForeignKey(Execucao, on_delete=models.CASCADE, related_name='ordens', verbose_name='execução')
    evento = models.PositiveIntegerField('evento')
    situacao = models.CharField('situação', max_length=20, choices=Situacao)
    documentos = models.JSONField(
        'documentos na ordem', default=list, blank=True,
        help_text='[{documento, data_do_ato, motivo}] na ordem avaliada (id_documento, sem o prefixo doc:).')
    justificativa = models.TextField('justificativa', blank=True)
    chave = models.CharField('SHA-256 do conteúdo enviado', max_length=64)
    retrato_hash = models.CharField('hash do retrato do perfil', max_length=64, blank=True)
    geracao = models.ForeignKey('openrouter.Geracao', on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='+', verbose_name='geração')
    motivo = models.CharField('motivo', max_length=500, blank=True, help_text='Por que falhou (sem conteúdo do processo).')
    criado_em = models.DateTimeField('em', auto_now_add=True)

    class Meta:
        verbose_name = 'ordem do evento'
        verbose_name_plural = 'ordens dos eventos'
        constraints = [models.UniqueConstraint(fields=['execucao', 'evento'], name='ordem_do_evento_unica')]

    def __str__(self):
        return f'Ordem do evento #{self.pk}'

    @property
    def ids(self):
        return [d['documento'] for d in self.documentos]


class MapeamentoUnidade(Imutavel):
    """O resultado do MAP de uma unidade nesta execução; criado uma vez, ao fim (o que move o contador)."""

    class Situacao(models.TextChoices):
        EXTRAIDA = 'extraida', 'Analisada'
        REAPROVEITADA = 'reaproveitada', 'Análise reaproveitada'
        DISPENSADA = 'dispensada', 'Documento formal (só no índice)'
        BLOQUEADA = 'bloqueada', 'Bloqueada por sigilo'
        FALHOU = 'falhou', 'Falhou'

    COM_EXTRACAO = (Situacao.EXTRAIDA, Situacao.REAPROVEITADA)

    execucao = models.ForeignKey(Execucao, on_delete=models.CASCADE, related_name='mapeamentos', verbose_name='execução')
    unidade = models.OneToOneField(UnidadeAnalise, on_delete=models.CASCADE, related_name='mapeamento',
                                   verbose_name='unidade')
    situacao = models.CharField('situação', max_length=20, choices=Situacao)
    extracao = models.ForeignKey(Extracao, on_delete=models.PROTECT, null=True, blank=True, related_name='+',
                                 verbose_name='extração')
    motivo = models.CharField('motivo', max_length=500, blank=True, help_text='Por que falhou (sem conteúdo do processo).')
    criado_em = models.DateTimeField('em', auto_now_add=True)

    class Meta:
        verbose_name = 'mapeamento da unidade'
        verbose_name_plural = 'mapeamentos das unidades'

    def __str__(self):
        return f'Mapeamento da unidade #{self.unidade_id}'


class MovimentoAnalisado(Imutavel):
    """O retrato de um evento do processo numa execução, para a vinculação (S5) e as fases (S6).

    Os complementos não são copiados (trazem nomes de servidores e magistrados): só os números dos eventos
    que eles citam ("Refer. ao Evento 12"; sintese/dados/regras_vinculo.toml).
    """

    execucao = models.ForeignKey(Execucao, on_delete=models.CASCADE, related_name='movimentos', verbose_name='execução')
    numero = models.PositiveIntegerField('evento')
    id_movimento = models.CharField('movimento', max_length=50, blank=True)
    data_hora = models.DateTimeField('data e hora', null=True, blank=True)
    descricao = models.CharField('descrição', max_length=500, blank=True)
    codigo_nacional = models.IntegerField('código nacional', null=True, blank=True)
    codigo_pai_nacional = models.IntegerField('código nacional do pai', null=True, blank=True)
    codigo_local = models.BigIntegerField('código local', null=True, blank=True)
    nivel_sigilo = models.PositiveSmallIntegerField('nível de sigilo', null=True, blank=True)
    eventos_referidos = models.JSONField('eventos referidos', default=list, blank=True)
    marcado_para = models.DateTimeField('marcado para', null=True, blank=True,
                                        help_text='Data e hora marcadas nos complementos (audiência; sintese/docs/0036).')
    local_marcado = models.CharField('local marcado', max_length=255, blank=True)

    class Meta:
        verbose_name = 'movimento analisado'
        verbose_name_plural = 'movimentos analisados'
        ordering = ['numero']
        constraints = [models.UniqueConstraint(fields=['execucao', 'numero'], name='movimento_analisado_unico')]

    def __str__(self):
        return f'Movimento analisado #{self.pk}'

    @property
    def codigo_tpu(self):
        """O código da TPU: o nacional ou, no eproc (que o manda vazio), o nacional do pai."""
        return self.codigo_nacional or self.codigo_pai_nacional


class Vinculo(Imutavel):
    """Uma peça (origem) ligada a uma peça anterior (destino), com a camada que achou a ligação (S5).

    Um por (execução, origem, destino): quando duas camadas acham o mesmo par, fica a mais confiável, com
    o tipo da relação vindo da extração (sintese/dados/regras_vinculo.toml).
    """

    class Camada(models.TextChoices):
        ESTRUTURAL = 'estrutural', 'Referência do tribunal'
        EXTRACAO = 'extracao', 'Análise da peça'
        RESIDUO = 'residuo', 'Modelo de IA, entre candidatos'

    class Confianca(models.TextChoices):
        ALTA = 'alta', 'Alta'
        MEDIA = 'media', 'Média'
        BAIXA = 'baixa', 'Baixa'
        LLM = 'llm', 'Modelo de IA'

    execucao = models.ForeignKey(Execucao, on_delete=models.CASCADE, related_name='vinculos', verbose_name='execução')
    origem = models.ForeignKey(DocumentoAnalisado, on_delete=models.CASCADE, related_name='vinculos_de_saida',
                               verbose_name='origem')
    destino = models.ForeignKey(DocumentoAnalisado, on_delete=models.CASCADE, related_name='vinculos_de_entrada',
                                verbose_name='destino')
    relacao = models.CharField('relação', max_length=20)
    resultado = models.CharField(
        'resultado', max_length=30, blank=True,
        help_text='O que a origem decidiu sobre o destino, pela leitura da referência (sintese/docs/0049): homologado, '
                  'deferido... ou nao_se_aplica. Vazio: sem essa leitura (outras camadas, extrações anteriores à 0049).')
    camada = models.CharField('camada', max_length=20, choices=Camada)
    confianca = models.CharField('confiança', max_length=10, choices=Confianca)
    evidencia = models.CharField('evidência', max_length=500, blank=True)
    trecho = models.JSONField('trecho da peça', null=True, blank=True, help_text='{"pagina": N, "texto": "..."}')
    geracao = models.ForeignKey('openrouter.Geracao', on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='+', verbose_name='geração')

    class Meta:
        verbose_name = 'vínculo'
        verbose_name_plural = 'vínculos'
        ordering = ['origem__chave_ordem', 'destino__chave_ordem']
        constraints = [
            models.UniqueConstraint(fields=['execucao', 'origem', 'destino'], name='vinculo_unico'),
            models.CheckConstraint(condition=~models.Q(origem=models.F('destino')), name='vinculo_nao_reflexivo'),
        ]

    def __str__(self):
        return f'Vínculo #{self.pk}'


class ResiduoVinculo(Imutavel):
    """O desfecho da camada 4 (LLM entre candidatos) para uma peça sem vínculo das camadas 1–3.

    Criado uma vez, ao fim (o que move o contador pecas_por_vincular); o vínculo achado fica em Vinculo.
    """

    class Situacao(models.TextChoices):
        VINCULADA = 'vinculada', 'Vinculada'
        SEM_VINCULO = 'sem_vinculo', 'Não se refere a peça anterior'
        CONTEXTO = 'contexto', 'Refere-se ao contexto do processo'
        NAO_INGERIDA = 'nao_ingerida', 'Responde a documento não ingerido'
        INDETERMINADA = 'indeterminada', 'Indeterminada'
        BLOQUEADA = 'bloqueada', 'Bloqueada por sigilo'
        FALHOU = 'falhou', 'Falhou'

    execucao = models.ForeignKey(Execucao, on_delete=models.CASCADE, related_name='residuos', verbose_name='execução')
    documento = models.ForeignKey(DocumentoAnalisado, on_delete=models.CASCADE, related_name='+',
                                  verbose_name='documento')
    situacao = models.CharField('situação', max_length=20, choices=Situacao)
    candidatos = models.JSONField('candidatos (id_documento)', default=list, blank=True)
    motivo = models.CharField('motivo', max_length=500, blank=True, help_text='Por que falhou (sem conteúdo do processo).')
    documento_citado = models.CharField('documento não ingerido indicado', max_length=100, blank=True,
                                        help_text='id_documento do candidato não ingerido a que a peça responde '
                                                  '(situação "nao_ingerida"; sintese/docs/0046).')
    criado_em = models.DateTimeField('em', auto_now_add=True)

    class Meta:
        verbose_name = 'resíduo da vinculação'
        verbose_name_plural = 'resíduos da vinculação'
        constraints = [models.UniqueConstraint(fields=['execucao', 'documento'], name='residuo_vinculo_unico')]

    def __str__(self):
        return f'Resíduo da vinculação #{self.pk}'


class StatusDecisao(Imutavel):
    """A vigência de cada ato decisório ao fim do processo (sintese.vigencia): pelos movimentos do tribunal,
    pelos efeitos lidos na consolidação e pelos recursos (planos/olhadinha.md, E3)."""

    class Situacao(models.TextChoices):
        VIGENTE = 'vigente', 'Vigente'
        RECURSO_PENDENTE = 'recurso_pendente', 'Vigente, com recurso pendente'
        MANTIDA = 'mantida', 'Mantida em recurso'
        PARCIALMENTE_REFORMADA = 'parcialmente_reformada', 'Parcialmente reformada'
        REFORMADA = 'reformada', 'Reformada'
        REVOGADA = 'revogada', 'Revogada'
        RECONSIDERADA = 'reconsiderada', 'Reconsiderada'
        ANULADA = 'anulada', 'Anulada'
        CASSADA = 'cassada', 'Cassada'
        SUSPENSA = 'suspensa', 'Suspensa'
        MODIFICADA_POR_EMBARGOS = 'modificada_por_embargos', 'Modificada por embargos de declaração'
        SUBSTITUIDA = 'substituida', 'Substituída por decisão posterior'

    class Origem(models.TextChoices):
        MOVIMENTO = 'movimento', 'Movimento do tribunal'
        CONSOLIDACAO = 'consolidacao', 'Leitura das peças'
        RECURSO = 'recurso', 'Julgamento de recurso'

    execucao = models.ForeignKey(Execucao, on_delete=models.CASCADE, related_name='status_decisoes',
                                 verbose_name='execução')
    documento = models.ForeignKey(DocumentoAnalisado, on_delete=models.CASCADE, related_name='+',
                                  verbose_name='decisão')
    situacao = models.CharField('situação', max_length=30, choices=Situacao)
    recurso = models.ForeignKey(DocumentoAnalisado, on_delete=models.CASCADE, null=True, blank=True,
                                related_name='+', verbose_name='último recurso')
    alterada_por = models.ForeignKey(DocumentoAnalisado, on_delete=models.CASCADE, null=True, blank=True,
                                     related_name='+', verbose_name='peça que alterou')
    origem = models.CharField('origem da situação', max_length=15, choices=Origem, blank=True,
                              help_text='Vazia: a decisão nunca mudou de situação (ou execução anterior à E3).')
    evento = models.PositiveIntegerField('evento que alterou', null=True, blank=True)

    class Meta:
        verbose_name = 'vigência da decisão'
        verbose_name_plural = 'vigência das decisões'
        constraints = [models.UniqueConstraint(fields=['execucao', 'documento'], name='status_decisao_unico')]

    def __str__(self):
        return f'Vigência da decisão #{self.pk}'


class Fase(Imutavel):
    """Um trecho do processo numa fase (S6): de um evento até o anterior ao início da fase seguinte.

    Pela TPU (sintese/dados/tpu_fases.toml), determinística. Fase repetida (nova instrução depois de
    sentença anulada, cumprimento depois do trânsito) é outro registro, com o ciclo seguinte.
    """

    class Origem(models.TextChoices):
        CLASSE = 'classe', 'Classe do processo'
        MOVIMENTO = 'movimento', 'Movimento da TPU'
        DOCUMENTO = 'documento', 'Tipo do documento'
        REABERTURA = 'reabertura', 'Reabertura'
        TRECHO = 'trecho', 'Marco de trecho da fase'
        TAMANHO = 'tamanho', 'Divisão por tamanho'

    execucao = models.ForeignKey(Execucao, on_delete=models.CASCADE, related_name='fases', verbose_name='execução')
    ordem = models.PositiveIntegerField('ordem', help_text='1 = a primeira fase do processo.')
    tipo = models.CharField('fase', max_length=20)
    ciclo = models.PositiveIntegerField('ciclo', default=1, help_text='Quantas vezes o processo entrou nesta fase.')
    evento_inicial = models.PositiveIntegerField('primeiro evento', null=True, blank=True)
    evento_final = models.PositiveIntegerField('último evento', null=True, blank=True)
    origem = models.CharField('aberta por', max_length=20, choices=Origem)
    codigo_tpu = models.IntegerField('código da TPU que a abriu', null=True, blank=True)
    trecho = models.CharField('trecho', max_length=120, blank=True,
                              help_text='Trecho de uma fase longa: "desde a progressão de regime, evento 89" ou '
                                        '"continuação" (sintese/docs/0037).')

    class Meta:
        verbose_name = 'fase'
        verbose_name_plural = 'fases'
        ordering = ['ordem']
        constraints = [models.UniqueConstraint(fields=['execucao', 'ordem'], name='fase_unica_por_ordem')]

    def __str__(self):
        return f'Fase #{self.pk}'

    def contem(self, evento):
        """O evento cai nesta fase (evento sem número cai na última)."""
        if evento is None or self.evento_inicial is None:
            return self.evento_final is None
        return self.evento_inicial <= evento and (self.evento_final is None or evento <= self.evento_final)


class EstadoFase(Imutavel):
    """O estado do processo ao fim de uma fase (S7): o anterior com o delta da fase aplicado pelo código.

    Base da recomposição (S10). `estado`: {"itens": {chave: item}, "decisoes": {id_documento: vigência}}.
    """

    class Situacao(models.TextChoices):
        CONSOLIDADA = 'consolidada', 'Consolidada pelo modelo de IA'
        SEM_PECAS = 'sem_pecas', 'Sem peças analisadas (estado repetido)'
        SEM_IA = 'sem_ia', 'Sem IA: só a vigência pelos movimentos (linha do tempo)'

    execucao = models.ForeignKey(Execucao, on_delete=models.CASCADE, related_name='estados', verbose_name='execução')
    fase = models.OneToOneField('Fase', on_delete=models.CASCADE, related_name='estado', verbose_name='fase')
    situacao = models.CharField('situação', max_length=20, choices=Situacao)
    delta = models.JSONField('delta', default=dict, blank=True)
    estado = models.JSONField('estado ao fim da fase', default=dict)
    geracao = models.ForeignKey('openrouter.Geracao', on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='+', verbose_name='geração')
    criado_em = models.DateTimeField('em', auto_now_add=True)

    class Meta:
        verbose_name = 'estado da fase'
        verbose_name_plural = 'estados das fases'

    def __str__(self):
        return f'Estado da fase #{self.fase_id}'


class NarrativaFase(Imutavel):
    """A narrativa de uma fase, com as citações [doc:<id_documento>]. Versionada: correção é nova versão."""

    class Origem(models.TextChoices):
        LLM = 'llm', 'Modelo de IA'
        AUTOMATICA = 'automatica', 'Texto automático (sem peças ou sem resposta do modelo)'
        LINHA_DO_TEMPO = 'linha_do_tempo', 'Linha do tempo dos eventos, sem IA'

    execucao = models.ForeignKey(Execucao, on_delete=models.CASCADE, related_name='narrativas', verbose_name='execução')
    fase = models.ForeignKey('Fase', on_delete=models.CASCADE, related_name='narrativas', verbose_name='fase')
    versao = models.PositiveIntegerField('versão', default=1)
    texto = models.TextField('texto')
    origem = models.CharField('origem', max_length=20, choices=Origem)
    geracao = models.ForeignKey('openrouter.Geracao', on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='+', verbose_name='geração')
    criada_em = models.DateTimeField('em', auto_now_add=True)

    class Meta:
        verbose_name = 'narrativa da fase'
        verbose_name_plural = 'narrativas das fases'
        constraints = [models.UniqueConstraint(fields=['fase', 'versao'], name='narrativa_unica_por_versao')]

    def __str__(self):
        return f'Narrativa da fase #{self.fase_id} v{self.versao}'


class VersaoSintese(Imutavel):
    """A síntese montada (Markdown, com as citações [doc:<id_documento>]). Imutável: edição é nova versão."""

    class Origem(models.TextChoices):
        GERADA = 'gerada', 'Gerada'
        EDITADA = 'editada', 'Editada pelo usuário'

    execucao = models.ForeignKey(Execucao, on_delete=models.CASCADE, related_name='versoes', verbose_name='execução')
    numero = models.PositiveIntegerField('número')
    markdown = models.TextField('texto (Markdown)')
    origem = models.CharField('origem', max_length=20, choices=Origem)
    versao_base = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
                                    verbose_name='versão base')
    ultimo_documento = models.CharField('último documento considerado', max_length=100, blank=True)
    sigilo_maximo = models.PositiveSmallIntegerField('sigilo máximo das fontes', null=True, blank=True)
    criada_em = models.DateTimeField('em', auto_now_add=True)

    class Meta:
        verbose_name = 'versão da síntese'
        verbose_name_plural = 'versões da síntese'
        ordering = ['numero']
        constraints = [models.UniqueConstraint(fields=['execucao', 'numero'], name='versao_sintese_unica')]

    def __str__(self):
        return f'Versão {self.numero} da execução #{self.execucao_id}'


class DecisaoGate(Imutavel):
    """A decisão do dono sobre a síntese (sintese/docs/0003): confirmar, editar, rejeitar ou descartar.

    Controle otimista: a decisão vale para a versão que o usuário viu (`versao_avaliada`); se outra versão
    entrou no meio, ela é recusada. Política "sempre confirmação do dono": nada é confirmado sozinho (R10).
    """

    class Decisao(models.TextChoices):
        CONFIRMAR = 'confirmar', 'Confirmou'
        EDITAR = 'editar', 'Editou'
        REJEITAR = 'rejeitar', 'Rejeitou'
        DESCARTAR = 'descartar', 'Descartou'

    execucao = models.ForeignKey(Execucao, on_delete=models.CASCADE, related_name='decisoes', verbose_name='execução')
    decisao = models.CharField('decisão', max_length=20, choices=Decisao)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='+', verbose_name='usuário', help_text='Vazio: o próprio sistema.')
    versao_avaliada = models.ForeignKey(VersaoSintese, on_delete=models.CASCADE, null=True, blank=True,
                                        related_name='+', verbose_name='versão avaliada')
    versao_resultante = models.ForeignKey(VersaoSintese, on_delete=models.CASCADE, null=True, blank=True,
                                          related_name='+', verbose_name='versão resultante')
    comentario = models.TextField('comentário', blank=True)
    escore = models.PositiveSmallIntegerField('escore', null=True, blank=True)
    versao_escore = models.PositiveSmallIntegerField('versão do escore', null=True, blank=True)
    alertas = models.JSONField('alertas no momento', default=dict, blank=True, help_text='Contagem por nível.')
    corrige = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
                                verbose_name='decisão corrigida')
    em = models.DateTimeField('em', auto_now_add=True)

    class Meta:
        verbose_name = 'decisão sobre a síntese'
        verbose_name_plural = 'decisões sobre a síntese'
        ordering = ['em', 'pk']

    def __str__(self):
        return f'Decisão #{self.pk}'
