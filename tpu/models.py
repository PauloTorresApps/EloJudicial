"""TPU do CNJ guardada no banco (tpu/docs/0001): o SGT é o repositório, e o admin a atualiza quando preciso.

- Item: um assunto, classe ou movimento, com o pai na árvore, o nome e o glossário (vêm na sincronização). A ficha
  completa (situação, base legal, texto do movimento, competências) é consultada no CNJ sob demanda.
- Complemento: os complementos tabelados dos movimentos (ex.: o tipo do ato publicado), com os movimentos que os usam.
- Sincronizacao: cada atualização pedida, com a versão da TPU e o que mudou.
"""

from django.conf import settings
from django.db import models


class Tabela(models.TextChoices):
    ASSUNTOS = 'A', 'Assuntos'
    CLASSES = 'C', 'Classes'
    MOVIMENTOS = 'M', 'Movimentos'


class Item(models.Model):
    tabela = models.CharField('tabela', max_length=1, choices=Tabela.choices)
    codigo = models.IntegerField('código')
    codigo_pai = models.IntegerField('código do pai', null=True, blank=True)
    nome = models.CharField('nome', max_length=500)
    glossario = models.TextField('glossário', blank=True)

    # Ficha (getArrayDetalhesItemPublicoWS), consultada sob demanda.
    situacao = models.CharField('situação', max_length=1, blank=True,
                                help_text='A: ativo; I: inativo. Vazio enquanto a ficha não foi consultada.')
    dispositivo_legal = models.CharField('dispositivo legal', max_length=255, blank=True)
    artigo = models.CharField('artigo', max_length=255, blank=True)
    texto = models.TextField('texto do movimento', blank=True,
                             help_text='Como o movimento é lançado, com os complementos entre #{...}.')
    ficha = models.JSONField('ficha completa', default=dict, blank=True)
    ficha_versao_tpu = models.DateField('versão da TPU da ficha', null=True, blank=True)
    ficha_consultada_em = models.DateTimeField('ficha consultada em', null=True, blank=True)

    removido_em = models.DateTimeField('fora da TPU desde', null=True, blank=True,
                                       help_text='Não veio na última sincronização. Fica guardado para os processos '
                                                 'antigos que o usam.')
    atualizado_em = models.DateTimeField('atualizado em', auto_now=True)

    class Meta:
        verbose_name = 'item da TPU'
        verbose_name_plural = 'itens da TPU'
        ordering = ['tabela', 'codigo']
        constraints = [models.UniqueConstraint(fields=['tabela', 'codigo'], name='tpu_item_unico')]

    def __str__(self):
        return f'{self.codigo} - {self.nome}'


class Complemento(models.Model):
    """Complemento tabelado de movimento (getComplementoMovimentoWS)."""

    seq_complemento = models.IntegerField('código do complemento', unique=True)
    seq_tipo_complemento = models.IntegerField('tipo do complemento', null=True, blank=True)
    descricao = models.CharField('nome', max_length=255)
    observacao = models.TextField('observação', blank=True)
    valores = models.JSONField('valores tabelados', default=list, blank=True,
                               help_text='[[código, descrição], ...]')
    movimentos = models.JSONField('movimentos que o usam', default=list, blank=True, help_text='Códigos da TPU.')

    class Meta:
        verbose_name = 'complemento de movimento'
        verbose_name_plural = 'complementos de movimento'
        ordering = ['descricao']

    def __str__(self):
        return self.descricao


class Sincronizacao(models.Model):
    class Situacao(models.TextChoices):
        ANDAMENTO = 'andamento', 'Em andamento'
        CONCLUIDA = 'concluida', 'Concluída'
        SEM_MUDANCA = 'sem_mudanca', 'Já estava na versão do CNJ'
        FALHA = 'falha', 'Falhou'

    iniciada_em = models.DateTimeField('iniciada em', auto_now_add=True)
    concluida_em = models.DateTimeField('concluída em', null=True, blank=True)
    situacao = models.CharField('situação', max_length=20, choices=Situacao.choices, default=Situacao.ANDAMENTO)
    versao = models.DateField('versão da TPU', null=True, blank=True)
    forcada = models.BooleanField('forçada', default=False,
                                  help_text='Baixou as tabelas mesmo com a versão do CNJ igual à guardada.')
    contagens = models.JSONField('contagens', default=dict, blank=True)
    erro = models.TextField('erro', blank=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='+', verbose_name='pedida por')

    class Meta:
        verbose_name = 'sincronização com o CNJ'
        verbose_name_plural = 'sincronizações com o CNJ'
        ordering = ['-iniciada_em']

    def __str__(self):
        return f'{self.iniciada_em:%d/%m/%Y %H:%M} ({self.get_situacao_display()})'
