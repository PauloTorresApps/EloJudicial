from django.conf import settings
from django.db import models
from django.db.models.functions import Lower

from .mni import DescricaoAviso


class SistemaJudicial(models.Model):
    nome = models.CharField('nome', max_length=100)
    descricao = models.CharField('descrição', max_length=255, blank=True)
    url = models.URLField('portal (URL)', blank=True, help_text='Endereço do portal web do sistema, para acesso pelo navegador.')
    ativo = models.BooleanField(
        'ativo', default=True,
        help_text='Somente sistemas ativos aparecem para os usuários cadastrarem credenciais.',
    )
    criado_em = models.DateTimeField('criado em', auto_now_add=True)
    atualizado_em = models.DateTimeField('atualizado em', auto_now=True)

    class Meta:
        verbose_name = 'sistema judicial'
        verbose_name_plural = 'sistemas judiciais'
        ordering = ['nome']
        constraints = [
            models.UniqueConstraint(
                Lower('nome'), name='judicial_sistema_nome_unico',
                violation_error_message='Já existe um sistema judicial com este nome.',
            ),
        ]

    def __str__(self):
        return self.nome

    def codigos_marcados(self) -> set[str]:
        """Códigos locais dos tipos de documento que já vêm selecionados (ver TipoDocumentoMarcado)."""
        return set(self.tipos_documento_marcados.values_list('codigo', flat=True))


def ambiente_disponivel(prefixo=''):
    """Critério de ambiente disponível neste servidor: ativo e, em produção, que não seja de homologação.

    `prefixo` permite usá-lo a partir de outro modelo (ex.: 'ambientes__' num Count de SistemaJudicial).
    """
    criterio = models.Q(**{f'{prefixo}ativo': True})
    if settings.PRODUCAO:
        criterio &= models.Q(**{f'{prefixo}homologacao': False})
    return criterio


class AmbienteQuerySet(models.QuerySet):
    def disponiveis(self):
        """Ambientes que valem para este servidor (ver ambiente_disponivel)."""
        return self.filter(ambiente_disponivel())

    def ativos(self):
        """Ambientes utilizáveis: disponíveis e de sistema ativo, já com o sistema carregado."""
        return self.select_related('sistema').disponiveis().filter(sistema__ativo=True)


class Ambiente(models.Model):
    """Ambiente de trabalho de um sistema judicial (ex.: 1º Grau, 2º Grau).

    Cada ambiente aponta para a URL do serviço de integração (WSDL do MNI) que
    será usada pelo EloJudicial quando o usuário trabalhar nesse ambiente.
    """

    objects = AmbienteQuerySet.as_manager()

    sistema = models.ForeignKey(
        SistemaJudicial, on_delete=models.CASCADE, related_name='ambientes', verbose_name='sistema judicial',
    )
    descricao = models.CharField('descrição', max_length=100, help_text='Ex.: 1º Grau, 2º Grau, Turmas Recursais.')
    url_servico = models.URLField(
        'URL do serviço de integração', max_length=500,
        help_text='Endereço do WSDL do serviço (ex.: MNI 3.0).',
    )
    ordem = models.PositiveSmallIntegerField('ordem', default=0, help_text='Ordem de exibição (menor primeiro).')
    homologacao = models.BooleanField(
        'homologação', default=False,
        help_text='Serviço de testes do tribunal. Fica oculto quando ELOJUDICIAL_PRODUCAO=True.',
    )
    ativo = models.BooleanField('ativo', default=True)
    criado_em = models.DateTimeField('criado em', auto_now_add=True)
    atualizado_em = models.DateTimeField('atualizado em', auto_now=True)

    class Meta:
        verbose_name = 'ambiente'
        verbose_name_plural = 'ambientes'
        ordering = ['sistema__nome', 'ordem', 'descricao']
        constraints = [
            models.UniqueConstraint(
                models.F('sistema'), Lower('descricao'), name='judicial_ambiente_descricao_unica',
                violation_error_message='Este sistema já tem um ambiente com esta descrição.',
            ),
            models.UniqueConstraint(
                fields=['sistema', 'url_servico'], name='judicial_ambiente_url_unica',
                violation_error_message='Este sistema já tem um ambiente com esta URL.',
            ),
        ]

    def __str__(self):
        return f'{self.sistema} — {self.descricao}'


class TipoDocumentoMarcado(models.Model):
    """Tipo de documento que já vem selecionado na tabela de eventos dos processos do sistema.

    O código é o LOCAL, da tabela própria do tribunal (codigoTipoDocumentoLocal no MNI 3.0,
    tipoDocumentoLocal no 2.2.2): por isso a lista é de cada sistema. Sem lista, nenhum
    documento vem selecionado. A regra vem de ingestao/dados/tipos_marcados.toml, aplicada a cada
    migrate; o admin ajusta a lista localmente (ingestao/docs/0026).
    """

    sistema = models.ForeignKey(
        SistemaJudicial, on_delete=models.CASCADE, related_name='tipos_documento_marcados',
        verbose_name='sistema judicial',
    )
    codigo = models.CharField(
        'código', max_length=20, help_text='Código local do tipo de documento, como o tribunal o informa no MNI.',
    )
    descricao = models.CharField('descrição', max_length=200, blank=True, help_text='Só para referência.')

    class Meta:
        verbose_name = 'tipo de documento marcado'
        verbose_name_plural = 'tipos de documento marcados'
        ordering = ['codigo']  # sempre listados dentro de um sistema (sem JOIN só para ordenar)
        constraints = [
            models.UniqueConstraint(
                fields=['sistema', 'codigo'], name='judicial_tipo_documento_marcado_unico',
                violation_error_message='Este código já está na lista deste sistema.',
            ),
        ]

    def __str__(self):
        return f'{self.codigo} — {self.descricao}' if self.descricao else self.codigo


class CadastroAplicado(models.Model):
    """Sistema ou ambiente que judicial/dados/sistemas.toml já criou ou encontrou (judicial/docs/0026).

    Guarda o que o arquivo ofereceu: o que alguém apagou ou corrigiu no admin não é refeito na próxima aplicação, e
    o que sai do arquivo é desativado só se foi o arquivo que o ofereceu.
    """

    chave = models.CharField('chave', max_length=400, unique=True,
                             help_text='"sistema:<nome>" ou "ambiente:<sistema>:<descrição>", em minúsculas.')
    aplicado_em = models.DateTimeField('aplicado em', auto_now_add=True)

    class Meta:
        verbose_name = 'cadastro aplicado pelo arquivo'
        verbose_name_plural = 'cadastros aplicados pelo arquivo'

    def __str__(self):
        return self.chave


class Credencial(models.Model):
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='credenciais_judiciais', verbose_name='usuário do EloJudicial',
    )
    sistema = models.ForeignKey(
        SistemaJudicial, on_delete=models.PROTECT,
        related_name='credenciais', verbose_name='sistema judicial',
    )
    login = models.CharField(
        'usuário no sistema', max_length=150,
        help_text='Login usado para acessar o sistema judicial (ex.: CPF ou matrícula).',
    )
    criado_em = models.DateTimeField('criado em', auto_now_add=True)
    atualizado_em = models.DateTimeField('atualizado em', auto_now=True)

    class Meta:
        verbose_name = 'credencial'
        verbose_name_plural = 'credenciais'
        ordering = ['sistema__nome']
        constraints = [
            models.UniqueConstraint(
                fields=['usuario', 'sistema'], name='judicial_credencial_usuario_sistema_unico',
                violation_error_message='Você já tem uma credencial cadastrada para este sistema.',
            ),
        ]

    def __str__(self):
        # Sem o login: o texto aparece em telas da administração (ex.: ao excluir um usuário).
        return f'Credencial do {self.sistema}'


class Preferencia(models.Model):
    """Preferências do usuário na área judicial (ex.: ambiente de trabalho padrão)."""

    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='preferencia_judicial', verbose_name='usuário',
    )
    ambiente_padrao = models.ForeignKey(
        Ambiente, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
        verbose_name='ambiente padrão',
        help_text='Ambiente aberto automaticamente quando o usuário entra no EloJudicial.',
    )
    avisos_todos_prazos = models.BooleanField(
        'avisos de todos os prazos', default=True,
        help_text='No Painel, mostra também os avisos com o prazo já em curso (padrão). Desligado, só os que '
                  'aguardam a ciência. A consulta ao tribunal traz sempre todos (judicial/docs/0012).',
    )
    atualizado_em = models.DateTimeField('atualizado em', auto_now=True)

    class Meta:
        verbose_name = 'preferência'
        verbose_name_plural = 'preferências'

    def __str__(self):
        return f'Preferências de {self.usuario}'


class ConsultaAvisos(models.Model):
    """Resposta bruta de cada consulta de avisos pendentes (MNI consultarAvisosPendentes).

    O tribunal entrega cada aviso uma única vez; a resposta é guardada exatamente como
    chegou, antes de ser interpretada, para que nenhuma informação se perca.
    Pertence somente ao usuário que fez a consulta.
    """

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='consultas_avisos', verbose_name='usuário',
    )
    ambiente = models.ForeignKey(Ambiente, on_delete=models.PROTECT, related_name='+', verbose_name='ambiente')
    login = models.CharField('usuário no sistema', max_length=150)
    realizada_em = models.DateTimeField('realizada em', auto_now_add=True)
    resposta = models.BinaryField('resposta do tribunal (XML)')
    tipos_aviso = models.CharField(
        'tipos de aviso pedidos', max_length=50, blank=True,
        help_text='Filtro tiposAviso da consulta (ex.: URG, só os urgentes). Vazio: todos os avisos.',
    )
    sucesso = models.BooleanField('sucesso', null=True, help_text='Vazio: a resposta não pôde ser interpretada.')
    mensagens = models.TextField('mensagens do tribunal', blank=True)
    total_avisos = models.PositiveIntegerField('avisos recebidos', default=0)

    class Meta:
        verbose_name = 'consulta de avisos'
        verbose_name_plural = 'consultas de avisos'
        ordering = ['-realizada_em']

    def __str__(self):
        return f'Consulta de avisos #{self.pk}'


class AvisoPendente(DescricaoAviso, models.Model):
    """Aviso (intimação, citação…) recebido pelo consultarAvisosPendentes. Pertence só ao seu dono.

    Espelha o tribunal (judicial/docs/0012): cada consulta completa atualiza os campos e retira do Painel
    (pendente=False) os que deixaram de vir. O registro não é apagado.
    """

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='avisos_pendentes', verbose_name='usuário',
    )
    ambiente = models.ForeignKey(Ambiente, on_delete=models.PROTECT, related_name='+', verbose_name='ambiente')
    consulta = models.ForeignKey(
        ConsultaAvisos, on_delete=models.CASCADE, related_name='avisos', verbose_name='consulta de origem',
    )
    login = models.CharField('usuário no sistema', max_length=150)
    processo = models.ForeignKey(
        'judicial.Processo', on_delete=models.SET_NULL, null=True, blank=True, related_name='avisos',
        verbose_name='processo', help_text='Processo registrado a partir do aviso (judicial/docs/0001).',
    )
    id_aviso = models.CharField('identificador do aviso', max_length=100, blank=True)
    tipo_codigo = models.CharField('tipo de comunicação', max_length=10, blank=True)
    numero_processo = models.CharField('número do processo', max_length=30, blank=True)
    destinatario = models.CharField('destinatário', max_length=500, blank=True)
    destinatario_documento = models.CharField('documento do destinatário', max_length=20, blank=True)
    destinatario_qualificacao = models.CharField(
        'qualificação do destinatário', max_length=3, blank=True, help_text='FIS, JUR, AUT, ORP ou EDP.',
    )
    orgao_julgador = models.CharField('órgão julgador', max_length=500, blank=True)
    orgao_julgador_codigo = models.CharField('código do órgão julgador', max_length=50, blank=True)
    orgao_julgador_instancia = models.CharField('instância do órgão julgador', max_length=4, blank=True)
    orgao_julgador_localidade = models.CharField('localidade do órgão julgador', max_length=20, blank=True)
    data_disponibilizacao = models.DateTimeField('disponibilizado em', null=True, blank=True)
    tipo_prazo = models.CharField('tipo de prazo', max_length=20, blank=True)
    prazo = models.PositiveIntegerField('prazo', null=True, blank=True)
    # Detalhes do MNI 3.0 (informacoesDetalhadas=true); vazios nos avisos sem eles.
    evento = models.PositiveIntegerField('evento', null=True, blank=True, help_text='Evento do processo que gerou o aviso.')
    movimento = models.CharField('movimento', max_length=500, blank=True)
    codigo_movimento = models.BigIntegerField('código local do movimento', null=True, blank=True)
    codigo_movimento_nacional = models.IntegerField('código nacional do movimento', null=True, blank=True)
    data_movimento = models.DateTimeField('data do movimento', null=True, blank=True)
    situacao_tribunal = models.CharField('situação no tribunal', max_length=100, blank=True)
    rito = models.CharField('rito', max_length=100, blank=True)
    data_audiencia = models.DateTimeField('data da audiência', null=True, blank=True)
    situacao_audiencia = models.CharField('situação da audiência', max_length=50, blank=True)
    xml = models.TextField('XML original do aviso', blank=True)
    parametros = models.JSONField(
        'parâmetros do tribunal', default=list, blank=True,
        help_text='Todos os outroParametro do aviso, como pares [nome, valor] (com os repetidos).',
    )
    pendente = models.BooleanField(
        'pendente', default=True, db_index=True,
        help_text='Veio na última consulta completa ao tribunal. Desligado: deixou de vir (veja encerrado_em).',
    )
    urgente = models.BooleanField(
        'urgente', default=False,
        help_text='Veio na consulta só de urgentes (tiposAviso=URG) ou com o tipo URG. O tipo do aviso '
                  'não basta: no MNI 3.0 ele vem do evento e pode ser outro (ex.: IDC).',
    )
    ciencia_em = models.DateTimeField(
        'ciência dada em', null=True, blank=True,
        help_text='Quando o usuário abriu o prazo pelo EloJudicial (consultarTeorComunicacao). Não pode ser desfeito.',
    )
    visto_em = models.DateTimeField(
        'visto pela última vez em', null=True, blank=True,
        help_text='Última consulta ao tribunal em que o aviso veio.',
    )
    encerrado_em = models.DateTimeField(
        'encerrado em', null=True, blank=True,
        help_text='Quando deixou de vir na consulta ao tribunal e saiu do Painel. Vazio se voltar a vir.',
    )
    recebido_em = models.DateTimeField('recebido em', auto_now_add=True)
    atualizado_em = models.DateTimeField('atualizado em', auto_now=True)

    class Meta:
        verbose_name = 'aviso pendente'
        verbose_name_plural = 'avisos pendentes'
        ordering = [models.F('data_disponibilizacao').desc(nulls_last=True), '-pk']
        constraints = [
            models.UniqueConstraint(
                fields=['usuario', 'ambiente', 'id_aviso'], condition=~models.Q(id_aviso=''),
                name='judicial_aviso_unico_por_usuario_ambiente',
            ),
        ]

    def __str__(self):
        # Sem dados do aviso: o texto aparece em telas da administração (ex.: ao excluir um usuário).
        return f'Aviso pendente #{self.pk}'

    @property
    def aguardando_abertura(self):
        """O eproc informa "Aguardando Abertura" (outroParametro status) antes da ciência."""
        return (self.situacao_tribunal or '').strip().lower() == 'aguardando abertura'

    @property
    def pode_abrir_prazo(self):
        return self.aguardando_abertura and self.ciencia_em is None and bool(self.id_aviso)


class ConsultaTeor(models.Model):
    """Resposta bruta de cada consultarTeorComunicacao (abertura de prazo pelo EloJudicial).

    A consulta do teor dá ciência ao usuário e o tribunal não a entrega de novo: a resposta, com o teor
    da comunicação, é guardada exatamente como chegou, antes de ser interpretada.
    """

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='consultas_teor', verbose_name='usuário',
    )
    ambiente = models.ForeignKey(Ambiente, on_delete=models.PROTECT, related_name='+', verbose_name='ambiente')
    aviso = models.ForeignKey(AvisoPendente, on_delete=models.CASCADE, related_name='consultas_teor', verbose_name='aviso')
    login = models.CharField('usuário no sistema', max_length=150)
    realizada_em = models.DateTimeField('realizada em', auto_now_add=True)
    resposta = models.BinaryField('resposta do tribunal (XML)')
    sucesso = models.BooleanField('sucesso', null=True, help_text='Vazio: a resposta não pôde ser interpretada.')
    mensagens = models.TextField('mensagens do tribunal', blank=True)

    class Meta:
        verbose_name = 'consulta de teor'
        verbose_name_plural = 'consultas de teor'
        ordering = ['-realizada_em']

    def __str__(self):
        return f'Consulta de teor #{self.pk}'


# Processos sincronizados do MNI (judicial/docs/0001). Num módulo à parte, importado aqui para o Django registrá-los.
from .models_processos import (  # noqa: E402,F401
    DocumentoProcesso, Endereco, Movimento, OrgaoJulgador, Parte, Pessoa, PessoaDocumento, PessoaRelacionamento,
    Polo, Processo, ProcessoAssunto, ProcessoDeslocamento, ProcessoParametro, ProcessoVinculado, Representacao,
    Representante,
)
