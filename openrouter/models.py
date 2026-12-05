from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Count, Q, Sum


class ModeloQuerySet(models.QuerySet):
    def utilizaveis(self):
        """Liberados pela administração e ainda no catálogo do OpenRouter."""
        return self.filter(habilitado=True, disponivel=True)

    def gratuitos(self):
        return self.filter(Q(identificador__endswith=':free') | Q(preco_entrada=0, preco_saida=0))


class Modelo(models.Model):
    """Modelo do catálogo do OpenRouter, copiado do GET /models (openrouter/catalogo.py).

    Os dados vêm do OpenRouter e não são editados aqui; a administração só decide se o modelo pode
    ser usado pelo EloJudicial (`habilitado`). Preços em USD por token, como a API informa.
    """

    identificador = models.CharField('identificador', max_length=200, unique=True,
                                     help_text='Usado nas requisições (ex.: openai/gpt-4o).')
    slug_canonico = models.CharField('slug canônico', max_length=200, blank=True)
    nome = models.CharField('nome', max_length=200)
    descricao = models.TextField('descrição', blank=True)
    contexto = models.PositiveIntegerField('contexto (tokens)', null=True, blank=True)
    max_tokens_saida = models.PositiveIntegerField('máximo de tokens na saída', null=True, blank=True)
    modalidade = models.CharField('modalidade', max_length=100, blank=True)
    modalidades_entrada = models.JSONField('modalidades de entrada', default=list, blank=True)
    modalidades_saida = models.JSONField('modalidades de saída', default=list, blank=True)
    parametros_suportados = models.JSONField('parâmetros suportados', default=list, blank=True)
    preco_entrada = models.DecimalField('preço da entrada (USD/token)', max_digits=20, decimal_places=12,
                                        null=True, blank=True)
    preco_saida = models.DecimalField('preço da saída (USD/token)', max_digits=20, decimal_places=12,
                                      null=True, blank=True)
    preco_requisicao = models.DecimalField('preço por requisição (USD)', max_digits=20, decimal_places=12,
                                           null=True, blank=True)
    preco_imagem = models.DecimalField('preço por imagem (USD)', max_digits=20, decimal_places=12,
                                       null=True, blank=True)
    moderado = models.BooleanField('moderado pelo provedor', default=False)
    publicado_em = models.DateTimeField('publicado no OpenRouter em', null=True, blank=True)
    expira_em = models.DateField('descontinuado em', null=True, blank=True)
    dados = models.JSONField('dados do OpenRouter', default=dict, blank=True)
    provedores = models.JSONField('provedores', default=list, blank=True)
    provedores_atualizados_em = models.DateTimeField('provedores consultados em', null=True, blank=True)

    habilitado = models.BooleanField('liberado para uso', default=False,
                                     help_text='Só modelos liberados podem ser usados nos perfis.')
    disponivel = models.BooleanField('no catálogo', default=True,
                                     help_text='Desmarcado quando o modelo sai do catálogo do OpenRouter.')
    sincronizado_em = models.DateTimeField('sincronizado em', null=True, blank=True)
    criado_em = models.DateTimeField('criado em', auto_now_add=True)
    atualizado_em = models.DateTimeField('atualizado em', auto_now=True)

    objects = ModeloQuerySet.as_manager()

    class Meta:
        verbose_name = 'modelo'
        verbose_name_plural = 'modelos'
        ordering = ['identificador']

    def __str__(self):
        return self.identificador

    @property
    def utilizavel(self):
        return self.habilitado and self.disponivel


class Perfil(models.Model):
    """Finalidade de uso de IA no EloJudicial (ex.: resumo de peça), com o modelo e a configuração.

    O código pede pelo perfil (openrouter.servico.completar('resumo', ...)), não pelo modelo: trocar
    de modelo, de reservas ou de parâmetros é feito aqui, na administração, sem alterar o código.
    """

    ORDENACAO = [
        ('', 'Padrão do OpenRouter (equilíbrio entre preço e disponibilidade)'),
        ('price', 'Menor preço'),
        ('throughput', 'Maior vazão (tokens/s)'),
        ('latency', 'Menor latência'),
    ]

    chave = models.SlugField('chave', max_length=50, unique=True,
                             help_text='Nome usado no código para pedir este perfil (ex.: resumo).')
    descricao = models.CharField('descrição', max_length=200, blank=True)
    modelo = models.ForeignKey(Modelo, verbose_name='modelo principal', on_delete=models.PROTECT,
                               related_name='perfis', limit_choices_to={'habilitado': True})
    prompt_sistema = models.TextField('prompt de sistema', blank=True,
                                      help_text='Enviado como primeira mensagem (role "system").')
    temperatura = models.DecimalField('temperatura', max_digits=3, decimal_places=2, null=True, blank=True,
                                      help_text='Vazio: padrão do modelo.')
    max_tokens = models.PositiveIntegerField('máximo de tokens na resposta', null=True, blank=True,
                                             help_text='Vazio: padrão do modelo.')
    parametros_extras = models.JSONField(
        'outros parâmetros', default=dict, blank=True,
        help_text='Parâmetros adicionais da requisição, em JSON (ex.: {"top_p": 0.9, "reasoning": {"effort": "low"}}).',
    )
    # Roteamento entre provedores (objeto "provider" da requisição).
    ordenar_provedores = models.CharField('ordenar provedores por', max_length=20, choices=ORDENACAO, blank=True)
    ordem_provedores = models.CharField(
        'provedores preferidos', max_length=500, blank=True,
        help_text='Slugs separados por vírgula, na ordem de preferência (ex.: anthropic, google-vertex).',
    )
    ignorar_provedores = models.CharField('provedores excluídos', max_length=500, blank=True,
                                          help_text='Slugs separados por vírgula.')
    permitir_outros_provedores = models.BooleanField(
        'permitir outros provedores', default=True,
        help_text='Se os preferidos falharem, o OpenRouter tenta os demais provedores do modelo.',
    )
    negar_coleta_dados = models.BooleanField(
        'só provedores que não treinam com os dados', default=True,
        help_text='data_collection = deny. Recomendado: os prompts podem conter dados de processos.',
    )
    somente_zdr = models.BooleanField('só provedores sem retenção de dados (ZDR)', default=False,
                                      help_text='Mais restritivo: se nenhum provedor atender, a requisição falha.')
    ativo = models.BooleanField('ativo', default=True)
    criado_em = models.DateTimeField('criado em', auto_now_add=True)
    atualizado_em = models.DateTimeField('atualizado em', auto_now=True)

    class Meta:
        verbose_name = 'perfil de uso'
        verbose_name_plural = 'perfis de uso'
        ordering = ['chave']

    def __str__(self):
        return self.chave

    def clean(self):
        if not isinstance(self.parametros_extras, dict):
            raise ValidationError({'parametros_extras': 'Informe um objeto JSON ({...}).'})
        if reservados := sorted(PARAMETROS_DO_PERFIL & self.parametros_extras.keys()):
            raise ValidationError({'parametros_extras': 'Definidos pelo próprio perfil, não aqui: '
                                                        + ', '.join(reservados)})

    def preferencias_de_provedor(self):
        """Objeto "provider" da requisição; vazio quando tudo está no padrão."""
        provider = {}
        if self.ordenar_provedores:
            provider['sort'] = self.ordenar_provedores
        if ordem := _lista(self.ordem_provedores):
            provider['order'] = ordem
        if ignorar := _lista(self.ignorar_provedores):
            provider['ignore'] = ignorar
        if not self.permitir_outros_provedores:
            provider['allow_fallbacks'] = False
        if self.negar_coleta_dados:
            provider['data_collection'] = 'deny'
        if self.somente_zdr:
            provider['zdr'] = True
        return provider


class ModeloReserva(models.Model):
    """Modelo tentado, na ordem, quando o principal do perfil falha (parâmetro "models" do OpenRouter)."""

    perfil = models.ForeignKey(Perfil, on_delete=models.CASCADE, related_name='reservas')
    modelo = models.ForeignKey(Modelo, on_delete=models.PROTECT, related_name='+',
                               limit_choices_to={'habilitado': True})
    ordem = models.PositiveSmallIntegerField('ordem', default=0)

    class Meta:
        verbose_name = 'modelo reserva'
        verbose_name_plural = 'modelos reserva (tentados se o principal falhar)'
        ordering = ['ordem', 'pk']
        constraints = [models.UniqueConstraint(fields=['perfil', 'modelo'], name='modelo_reserva_unico')]

    def __str__(self):
        return f'{self.perfil} → {self.modelo}'

    def clean(self):
        if self.perfil_id and self.modelo_id and self.modelo_id == self.perfil.modelo_id:
            raise ValidationError({'modelo': 'Já é o modelo principal do perfil.'})


class GeracaoQuerySet(models.QuerySet):
    def resumo(self):
        """Totais: n, falhas, custo (USD), entrada e saída (tokens); zeros quando não há gerações."""
        uso = self.aggregate(n=Count('id'), falhas=Count('id', filter=Q(sucesso=False)), custo=Sum('custo'),
                             entrada=Sum('tokens_entrada'), saida=Sum('tokens_saida'))
        return {chave: valor or 0 for chave, valor in uso.items()}


class Geracao(models.Model):
    """Uma chamada ao OpenRouter: modelo, provedor, tokens, custo e tempo.

    Não guarda o prompt nem a resposta (podem conter dados de processos): só os metadados de uso.
    """

    perfil = models.ForeignKey(Perfil, on_delete=models.SET_NULL, null=True, blank=True, related_name='geracoes')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='+')
    origem = models.CharField('origem', max_length=100, blank=True, help_text='Quem pediu (ex.: admin:teste).')
    id_geracao = models.CharField('id da geração', max_length=100, blank=True, db_index=True)
    modelo_solicitado = models.CharField('modelo solicitado', max_length=200)
    modelo_usado = models.CharField('modelo usado', max_length=200, blank=True)
    provedor = models.CharField('provedor', max_length=100, blank=True)
    tokens_entrada = models.PositiveIntegerField('tokens de entrada', null=True, blank=True)
    tokens_saida = models.PositiveIntegerField('tokens de saída', null=True, blank=True)
    tokens_raciocinio = models.PositiveIntegerField('tokens de raciocínio', null=True, blank=True)
    custo = models.DecimalField('custo (USD)', max_digits=14, decimal_places=8, null=True, blank=True)
    duracao_ms = models.PositiveIntegerField('duração (ms)', null=True, blank=True)
    motivo_fim = models.CharField('motivo do fim', max_length=50, blank=True)
    sucesso = models.BooleanField('sucesso', default=True)
    erro = models.TextField('erro', blank=True)
    criado_em = models.DateTimeField('em', auto_now_add=True, db_index=True)

    objects = GeracaoQuerySet.as_manager()

    class Meta:
        verbose_name = 'geração'
        verbose_name_plural = 'gerações'
        ordering = ['-criado_em']

    def __str__(self):
        return self.id_geracao or f'{self.modelo_solicitado} em {self.criado_em:%d/%m/%Y %H:%M}'


# Chaves que o perfil (ou o código) já define: em parametros_extras elas sobreporiam a configuração.
PARAMETROS_DO_PERFIL = {'model', 'models', 'messages', 'provider', 'temperature', 'max_tokens'}


def _lista(texto):
    return [item.strip() for item in texto.split(',') if item.strip()]
