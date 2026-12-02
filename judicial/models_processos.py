"""Processos sincronizados do MNI (judicial/docs/0001-sincronizacao-dos-processos.md).

Cada processo pertence ao usuário que o consultou, num ambiente; tudo pende dele em CASCADE.
Os dados se dividem nos três conjuntos do consultarAlteracao, cada um com o seu hash:
- cabeçalho: as colunas do processo, assuntos, parâmetros, vínculos, deslocamentos, polos, partes,
  pessoas, representantes e endereços;
- movimentos: Movimento;
- documentos: DocumentoProcesso (só os metadados; o arquivo é da ingestão).

Nenhum modelo vai para o admin: os dados vêm com o acesso de cada credencial (ingestao/docs/0009).
"""

from django.conf import settings
from django.db import models


class Processo(models.Model):
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='processos', verbose_name='usuário',
    )
    ambiente = models.ForeignKey('judicial.Ambiente', on_delete=models.PROTECT, related_name='+', verbose_name='ambiente')
    numero = models.CharField('número', max_length=20)
    versao_mni = models.CharField('versão do MNI', max_length=10, blank=True)
    # --- cabeçalho ---
    classe_codigo = models.CharField('classe', max_length=20, blank=True)
    classe_descricao = models.CharField('descrição da classe', max_length=255, blank=True)
    competencia = models.CharField('competência', max_length=20, blank=True)
    competencia_descricao = models.CharField('descrição da competência', max_length=255, blank=True)
    codigo_localidade = models.CharField('localidade', max_length=20, blank=True)
    orgao_julgador = models.ForeignKey(
        'judicial.OrgaoJulgador', on_delete=models.PROTECT, null=True, blank=True, related_name='+',
        verbose_name='órgão julgador',
    )
    orgao_julgador_nome = models.CharField(
        'nome do órgão julgador', max_length=255, blank=True,
        help_text='Também quando o tribunal só informa o nome (outroParametro orgaoJulgador).',
    )
    nivel_sigilo = models.PositiveSmallIntegerField('nível de sigilo', null=True, blank=True)
    data_ajuizamento = models.DateTimeField('ajuizamento', null=True, blank=True)
    data_autuacao = models.DateTimeField('autuação', null=True, blank=True)
    valor_causa = models.DecimalField('valor da causa', max_digits=18, decimal_places=2, null=True, blank=True)
    intervencao_mp = models.BooleanField('intervenção do MP', null=True, blank=True)
    processo_fisico = models.BooleanField('processo físico', null=True, blank=True)
    pedido_liminar_pendente = models.BooleanField('pedido liminar pendente', null=True, blank=True)
    tamanho_bytes = models.BigIntegerField('tamanho (bytes)', null=True, blank=True)
    situacao = models.CharField('situação', max_length=100, blank=True)
    rito = models.CharField('rito', max_length=100, blank=True)
    prioridades = models.JSONField('prioridades (códigos MNI)', default=list, blank=True)
    prioridades_tribunal = models.JSONField('prioridades (descrições do tribunal)', default=list, blank=True)
    outros_numeros = models.JSONField('outros números', default=list, blank=True)
    magistrados_atuantes = models.JSONField('magistrados atuantes', default=list, blank=True)
    xml_cabecalho = models.TextField('XML original do cabeçalho', blank=True)
    # --- hashes do consultarAlteracao: cada um só é gravado junto com o seu conjunto ---
    hash_cabecalho = models.CharField('hash do cabeçalho', max_length=128, blank=True)
    hash_movimentos = models.CharField('hash dos movimentos', max_length=128, blank=True)
    hash_documentos = models.CharField('hash dos documentos', max_length=128, blank=True)
    algoritmo_hash = models.CharField('algoritmo dos hashes', max_length=10, blank=True)
    cabecalho_sincronizado_em = models.DateTimeField('cabeçalho sincronizado em', null=True, blank=True)
    movimentos_sincronizados_em = models.DateTimeField('movimentos sincronizados em', null=True, blank=True)
    documentos_sincronizados_em = models.DateTimeField('documentos sincronizados em', null=True, blank=True)
    verificado_em = models.DateTimeField('última verificação de alterações', null=True, blank=True)
    sincronizado_em = models.DateTimeField(
        'sincronizado em', null=True, blank=True,
        help_text='Última vez que os dados guardados foram confirmados com o tribunal (consulta completa, '
                  'conjuntos atualizados ou consultarAlteracao sem mudanças). Com menos de uma hora, o '
                  'acesso não verifica alterações sozinho (judicial/docs/0004).',
    )
    na_fila_desde = models.DateTimeField(
        'na fila de sincronização desde', null=True, blank=True, db_index=True,
        help_text='Processo de um aviso aguardando a fila de sincronização em segundo plano (judicial/docs/0004).',
    )
    criado_em = models.DateTimeField('criado em', auto_now_add=True)

    class Meta:
        verbose_name = 'processo'
        verbose_name_plural = 'processos'
        constraints = [
            models.UniqueConstraint(fields=['usuario', 'ambiente', 'numero'], name='judicial_processo_unico'),
            models.CheckConstraint(condition=models.Q(nivel_sigilo__lte=5), name='judicial_processo_nivel_sigilo'),
        ]
        indexes = [models.Index(fields=['ambiente', 'numero'], name='judicial_processo_numero_idx')]

    def __str__(self):
        # Sem dados do processo: o texto aparece em telas da administração (ex.: ao excluir um usuário).
        return f'Processo #{self.pk}'

    @property
    def numero_formatado(self):
        from .mni import formatar_numero_processo

        return formatar_numero_processo(self.numero)

    @property
    def hashes(self):
        from .mni import CABECALHO, DOCUMENTOS, MOVIMENTOS

        return {CABECALHO: self.hash_cabecalho, MOVIMENTOS: self.hash_movimentos, DOCUMENTOS: self.hash_documentos}


class OrgaoJulgador(models.Model):
    """Estrutura do tribunal: pública, compartilhada por ambiente (não depende da credencial)."""

    class Instancia(models.TextChoices):
        ORIGINARIA = 'ORIG', 'Originária'
        REVISAO = 'REV', 'Revisão'
        ESPECIAL = 'ESP', 'Especial'
        EXTRAORDINARIA = 'EXT', 'Extraordinária'
        ADMINISTRATIVA = 'ADM', 'Administrativa'

    ambiente = models.ForeignKey('judicial.Ambiente', on_delete=models.CASCADE, related_name='+', verbose_name='ambiente')
    codigo = models.CharField('código', max_length=50)
    nome = models.CharField('nome', max_length=255, blank=True)
    instancia = models.CharField('instância', max_length=4, blank=True)
    codigo_localidade = models.CharField('localidade', max_length=20, blank=True)
    codigo_municipio_ibge = models.CharField('município (IBGE)', max_length=7, blank=True)
    colegiado = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name='órgão colegiado',
    )
    atualizado_em = models.DateTimeField('atualizado em', auto_now=True)

    class Meta:
        verbose_name = 'órgão julgador'
        verbose_name_plural = 'órgãos julgadores'
        constraints = [models.UniqueConstraint(fields=['ambiente', 'codigo'], name='judicial_orgao_julgador_unico')]

    def __str__(self):
        return self.nome or self.codigo


class _DoProcesso(models.Model):
    processo = models.ForeignKey(Processo, on_delete=models.CASCADE, related_name='+', verbose_name='processo')
    ordem = models.PositiveIntegerField('ordem', default=0)

    class Meta:
        abstract = True
        ordering = ['ordem']


class ProcessoAssunto(_DoProcesso):
    processo = models.ForeignKey(Processo, on_delete=models.CASCADE, related_name='assuntos', verbose_name='processo')
    principal = models.BooleanField('principal', default=False)
    codigo_nacional = models.IntegerField('código nacional', null=True, blank=True)
    codigo_local = models.BigIntegerField('código local', null=True, blank=True)
    codigo_pai_nacional = models.IntegerField('código nacional do pai', null=True, blank=True)
    codigo_local_pai = models.BigIntegerField('código local do pai', null=True, blank=True)
    descricao = models.CharField('descrição', max_length=500, blank=True)

    class Meta(_DoProcesso.Meta):
        verbose_name = 'assunto do processo'
        verbose_name_plural = 'assuntos do processo'


class ProcessoParametro(_DoProcesso):
    class Escopo(models.TextChoices):
        CABECALHO = 'cabecalho', 'Cabeçalho'
        SIMPLES = 'simples', 'Cabeçalho simples'

    processo = models.ForeignKey(Processo, on_delete=models.CASCADE, related_name='parametros', verbose_name='processo')
    escopo = models.CharField('escopo', max_length=10, choices=Escopo.choices, default=Escopo.CABECALHO)
    nome = models.CharField('nome', max_length=100)
    valor = models.TextField('valor', blank=True)  # sem limite: o eproc manda aqui informacoesPrecatorio codificado

    class Meta(_DoProcesso.Meta):
        verbose_name = 'parâmetro do processo'
        verbose_name_plural = 'parâmetros do processo'


class ProcessoVinculado(_DoProcesso):
    processo = models.ForeignKey(Processo, on_delete=models.CASCADE, related_name='vinculados', verbose_name='processo')
    numero = models.CharField('número', max_length=20)
    vinculo = models.CharField('vínculo', max_length=2, blank=True)  # AP, AR, CD, CT, CX, DP, OG, OR, PU, RG, RR

    class Meta(_DoProcesso.Meta):
        verbose_name = 'processo vinculado'
        verbose_name_plural = 'processos vinculados'


class ProcessoDeslocamento(_DoProcesso):
    """historicoDeslocamento (só MNI 3.0). O eproc repete entradas: sem unicidade."""

    processo = models.ForeignKey(Processo, on_delete=models.CASCADE, related_name='deslocamentos', verbose_name='processo')
    justica = models.PositiveSmallIntegerField('justiça', null=True, blank=True)
    tribunal = models.CharField('tribunal', max_length=2, blank=True)
    unidade = models.CharField('unidade', max_length=4, blank=True)
    recebido_em = models.DateTimeField('recebido em', null=True, blank=True)
    numero = models.CharField('número', max_length=20, blank=True)
    numero_interno = models.CharField('número interno', max_length=100, blank=True)
    classe_codigo = models.IntegerField('classe', null=True, blank=True)

    class Meta(_DoProcesso.Meta):
        verbose_name = 'deslocamento do processo'
        verbose_name_plural = 'deslocamentos do processo'


class Polo(_DoProcesso):
    processo = models.ForeignKey(Processo, on_delete=models.CASCADE, related_name='polos', verbose_name='processo')
    codigo = models.CharField('código', max_length=2, blank=True)  # AT, PA, TC, FL, TJ, AD, VI (opcional no 2.2.2)
    descricao = models.CharField('descrição', max_length=100, blank=True, help_text='Nome dado pelo tribunal (ex.: AUTOR).')

    class Meta(_DoProcesso.Meta):
        verbose_name = 'polo'
        verbose_name_plural = 'polos'
        constraints = [models.UniqueConstraint(fields=['processo', 'codigo'], name='judicial_polo_unico')]


class Pessoa(models.Model):
    """Pertence ao processo: os dados pessoais vistos num processo não aparecem em outro."""

    processo = models.ForeignKey(Processo, on_delete=models.CASCADE, related_name='pessoas', verbose_name='processo')
    nome = models.CharField('nome', max_length=500, blank=True)
    qualificacao = models.CharField('qualificação', max_length=3, blank=True)  # FIS, JUR, AUT, ORP, EDP
    documento_principal = models.CharField('documento principal', max_length=20, blank=True, db_index=True)
    justificativa_sem_documento = models.CharField('justificativa sem documento', max_length=500, blank=True)
    sexo = models.CharField('sexo', max_length=1, blank=True)
    data_nascimento = models.DateField('nascimento', null=True, blank=True)
    data_obito = models.DateField('óbito', null=True, blank=True)
    nome_genitor = models.CharField('nome do pai', max_length=500, blank=True)
    nome_genitora = models.CharField('nome da mãe', max_length=500, blank=True)
    nacionalidade = models.CharField('nacionalidade', max_length=2, blank=True)
    cidade_natural = models.CharField('cidade natal', max_length=255, blank=True)
    uf_natural = models.CharField('UF natal', max_length=2, blank=True)
    ibge_natural = models.CharField('cidade natal (IBGE)', max_length=7, blank=True)
    escolaridade = models.PositiveSmallIntegerField('escolaridade', null=True, blank=True)
    outros_nomes = models.JSONField('outros nomes', default=list, blank=True)
    pessoa_vinculada = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name='pessoa vinculada',
    )

    class Meta:
        verbose_name = 'pessoa'
        verbose_name_plural = 'pessoas'

    def __str__(self):
        return f'Pessoa #{self.pk}'


class PessoaDocumento(models.Model):
    pessoa = models.ForeignKey(Pessoa, on_delete=models.CASCADE, related_name='documentos', verbose_name='pessoa')
    tipo = models.CharField('tipo', max_length=10)  # CI, CNH, TE, CN, CC, PAS, CT, RIC, CMF, PIS_PASEP, OAB...
    codigo = models.CharField('código', max_length=50)
    emissor = models.CharField('emissor', max_length=100, blank=True)
    nome = models.CharField('nome no documento', max_length=500, blank=True)

    class Meta:
        verbose_name = 'documento de identificação'
        verbose_name_plural = 'documentos de identificação'
        constraints = [models.UniqueConstraint(fields=['pessoa', 'tipo', 'codigo'], name='judicial_pessoa_documento_unico')]


class PessoaRelacionamento(models.Model):
    pessoa = models.ForeignKey(Pessoa, on_delete=models.CASCADE, related_name='relacionamentos', verbose_name='pessoa')
    relacionada = models.ForeignKey(Pessoa, on_delete=models.CASCADE, related_name='+', verbose_name='pessoa relacionada')
    modalidade = models.CharField('modalidade', max_length=2, blank=True)  # P, AP, SP, T, C

    class Meta:
        verbose_name = 'relacionamento pessoal'
        verbose_name_plural = 'relacionamentos pessoais'


class Parte(models.Model):
    polo = models.ForeignKey(Polo, on_delete=models.CASCADE, related_name='partes', verbose_name='polo')
    ordem = models.PositiveIntegerField('ordem', default=0)
    pessoa = models.ForeignKey(Pessoa, on_delete=models.CASCADE, null=True, blank=True, related_name='+', verbose_name='pessoa')
    interesse_publico = models.CharField('interesse público', max_length=500, blank=True)
    parte_principal = models.ForeignKey(
        'self', on_delete=models.CASCADE, null=True, blank=True, related_name='relacionadas', verbose_name='parte principal',
        help_text='Preenchido na parte que veio de pessoaProcessualRelacionada.',
    )
    relacionamento_processual = models.CharField('relacionamento processual', max_length=2, blank=True)
    situacao = models.CharField('situação', max_length=20, blank=True)  # A, I, B, S
    assistencia_judiciaria = models.BooleanField('assistência judiciária', null=True, blank=True)
    intimacao_pendente = models.IntegerField('intimações pendentes', null=True, blank=True)
    complementos = models.JSONField('complementos', default=list, blank=True)

    class Meta:
        verbose_name = 'parte'
        verbose_name_plural = 'partes'
        ordering = ['ordem']
        constraints = [
            models.CheckConstraint(  # a <choice> do XSD: pessoa ou interesse público
                condition=models.Q(pessoa__isnull=False) | ~models.Q(interesse_publico=''),
                name='judicial_parte_pessoa_ou_interesse',
            ),
        ]


class Representante(models.Model):
    """Advogado, escritório, MP, Defensoria ou advocacia pública: um por processo, ligado às partes que representa."""

    class Tipo(models.TextChoices):
        ADVOGADO = 'A', 'Advogado(a)'
        ESCRITORIO = 'E', 'Escritório de advocacia'
        MINISTERIO_PUBLICO = 'M', 'Ministério Público'
        DEFENSORIA = 'D', 'Defensoria Pública'
        ADVOCACIA_PUBLICA = 'P', 'Advocacia pública'

    processo = models.ForeignKey(Processo, on_delete=models.CASCADE, related_name='representantes', verbose_name='processo')
    tipo = models.CharField('tipo', max_length=1, blank=True, choices=Tipo.choices)
    nome = models.CharField('nome', max_length=500)
    inscricao_oab = models.CharField('inscrição na OAB', max_length=20, blank=True, db_index=True)
    documento_principal = models.CharField('documento principal', max_length=20, blank=True)
    chave = models.CharField('identidade no processo', max_length=100)

    class Meta:
        verbose_name = 'representante'
        verbose_name_plural = 'representantes'
        constraints = [models.UniqueConstraint(fields=['processo', 'chave'], name='judicial_representante_unico')]


class Representacao(models.Model):
    parte = models.ForeignKey(Parte, on_delete=models.CASCADE, related_name='representacoes', verbose_name='parte')
    representante = models.ForeignKey(
        Representante, on_delete=models.CASCADE, related_name='representacoes', verbose_name='representante',
    )
    intimacao = models.BooleanField('preferencial para intimações', null=True, blank=True)
    ordem = models.PositiveIntegerField('ordem', default=0)

    class Meta:
        verbose_name = 'representação'
        verbose_name_plural = 'representações'
        ordering = ['ordem']
        constraints = [models.UniqueConstraint(fields=['parte', 'representante'], name='judicial_representacao_unica')]


class Endereco(models.Model):
    """Endereço de uma pessoa ou de um representante (exatamente um dos dois). O tribunal repete endereços."""

    pessoa = models.ForeignKey(Pessoa, on_delete=models.CASCADE, null=True, blank=True, related_name='enderecos')
    representante = models.ForeignKey(
        Representante, on_delete=models.CASCADE, null=True, blank=True, related_name='enderecos',
    )
    ordem = models.PositiveIntegerField('ordem', default=0)
    cep = models.CharField('CEP', max_length=8, blank=True)
    logradouro = models.CharField('logradouro', max_length=500, blank=True)
    numero = models.CharField('número', max_length=50, blank=True)
    complemento = models.CharField('complemento', max_length=500, blank=True)
    bairro = models.CharField('bairro', max_length=255, blank=True)
    cidade = models.CharField('cidade', max_length=255, blank=True)
    uf = models.CharField('UF', max_length=2, blank=True)
    codigo_ibge = models.CharField('cidade (IBGE)', max_length=7, blank=True)
    pais = models.CharField('país', max_length=2, blank=True)

    class Meta:
        verbose_name = 'endereço'
        verbose_name_plural = 'endereços'
        ordering = ['ordem']
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(pessoa__isnull=False, representante__isnull=True)
                           | models.Q(pessoa__isnull=True, representante__isnull=False)),
                name='judicial_endereco_um_dono',
            ),
        ]


class Movimento(_DoProcesso):
    processo = models.ForeignKey(Processo, on_delete=models.CASCADE, related_name='movimentos', verbose_name='processo')
    id_movimento = models.CharField('identificador', max_length=50, blank=True)
    data_hora = models.DateTimeField('data e hora', null=True, blank=True)
    nivel_sigilo = models.PositiveSmallIntegerField('nível de sigilo', null=True, blank=True)
    codigo_nacional = models.IntegerField('código nacional', null=True, blank=True)
    codigo_local = models.BigIntegerField('código local', null=True, blank=True)  # o eproc chega a 2147483647
    codigo_pai_nacional = models.IntegerField('código nacional do pai', null=True, blank=True)
    descricao = models.CharField('descrição', max_length=500, blank=True)
    complementos = models.JSONField('complementos', default=list, blank=True)
    # Associação com os documentos pelos ids do tribunal, sem FK: os conjuntos são atualizados separadamente.
    ids_documentos = models.JSONField('documentos vinculados (ids)', default=list, blank=True)

    class Meta(_DoProcesso.Meta):
        verbose_name = 'movimento'
        verbose_name_plural = 'movimentos'
        constraints = [
            models.UniqueConstraint(
                fields=['processo', 'id_movimento'], condition=~models.Q(id_movimento=''),
                name='judicial_movimento_unico',
            ),
        ]


class DocumentoProcesso(_DoProcesso):
    """Metadados de um documento do processo. O conteúdo nunca fica aqui (é da ingestão, por usuário)."""

    processo = models.ForeignKey(Processo, on_delete=models.CASCADE, related_name='documentos', verbose_name='processo')
    id_documento = models.CharField('identificador', max_length=100)
    principal = models.ForeignKey(
        'self', on_delete=models.CASCADE, null=True, blank=True, related_name='vinculados',
        verbose_name='documento principal',
    )
    id_movimento = models.CharField('movimento (id)', max_length=50, blank=True)
    tipo_codigo = models.IntegerField('tipo (nacional)', null=True, blank=True)
    tipo_local = models.CharField('tipo (local)', max_length=20, blank=True)
    descricao = models.CharField('descrição', max_length=500, blank=True)
    rotulo = models.CharField('rótulo', max_length=50, blank=True)
    data_hora = models.DateTimeField('data e hora', null=True, blank=True)
    nivel_sigilo = models.PositiveSmallIntegerField('nível de sigilo', null=True, blank=True)
    mimetype = models.CharField('tipo do conteúdo', max_length=100, blank=True)
    encoding = models.CharField('codificação', max_length=30, blank=True)
    tamanho = models.BigIntegerField('tamanho (bytes)', null=True, blank=True)
    hash = models.CharField('hash do conteúdo', max_length=128, blank=True)
    algoritmo_hash = models.CharField('algoritmo do hash', max_length=10, blank=True)
    parametros = models.JSONField('outros parâmetros', default=list, blank=True)

    class Meta(_DoProcesso.Meta):
        verbose_name = 'documento do processo'
        verbose_name_plural = 'documentos do processo'
        constraints = [
            models.UniqueConstraint(fields=['processo', 'id_documento'], name='judicial_documento_processo_unico'),
        ]
