"""Consulta de avisos pendentes com registro de tudo o que o tribunal devolve.

O consultarAvisosPendentes do MNI (3.0 e 2.2.2) entrega cada aviso uma única vez: depois de
consultado, ele deixa de ser devolvido. Por isso a resposta bruta é gravada assim que
chega (antes de ser interpretada) e cada aviso vira um registro do usuário, marcado
como pendente até ser tratado.
"""
import logging
from dataclasses import dataclass, field

from django.db import transaction
from django.utils import timezone

from . import mni, sincronizacao
from .models import AvisoPendente, ConsultaAvisos, ConsultaTeor

logger = logging.getLogger(__name__)

URGENTE = mni.URGENTE  # tipo de comunicação "Urgente"

# Campos de texto do aviso que o tribunal pode mandar maiores que a coluna: cortados no max_length do modelo.
CAMPOS_TEXTO = ('tipo_codigo', 'numero_processo', 'destinatario', 'orgao_julgador', 'tipo_prazo',
                'movimento', 'situacao_tribunal', 'rito', 'situacao_audiencia', 'destinatario_documento',
                'destinatario_qualificacao', 'orgao_julgador_codigo', 'orgao_julgador_instancia',
                'orgao_julgador_localidade')
CAMPOS = ('data_disponibilizacao', 'prazo', 'evento', 'data_movimento', 'data_audiencia', 'xml',
          'codigo_movimento', 'codigo_movimento_nacional')


def _cortar(campo, valor):
    return valor[:AvisoPendente._meta.get_field(campo).max_length]


def consultar_e_registrar(usuario, ambiente, login, senha_hash, todos_prazos=False):
    """Consulta os avisos pendentes e grava respostas e avisos. Retorna (resultado, pks dos avisos novos).

    Duas requisições em sequência (o limitador espaça as duas): primeiro só os urgentes (tiposAviso=URG,
    MNI 3.0) — a única forma segura de reconhecê-los, pois o tipoComunicacao da resposta vem do evento —
    e depois todos. Os urgentes vêm antes para ficarem gravados mesmo que a consulta geral falhe.
    Se a consulta de urgentes não der certo (ex.: senha recusada), a geral não é feita.
    """
    novos = set()
    consulta_urgentes = _consultar_e_registrar(
        usuario, ambiente, login, URGENTE,
        lambda ao_receber: mni.consultar_avisos_urgentes(ambiente, login, senha_hash, ao_receber=ao_receber,
                                                         todos_prazos=todos_prazos),
    )
    if consulta_urgentes is not None:
        resultado, novos = consulta_urgentes
        if not resultado.sucesso:
            return resultado, novos
    resultado, novos_gerais = _consultar_e_registrar(
        usuario, ambiente, login, '',
        lambda ao_receber: mni.consultar_avisos_pendentes(ambiente, login, senha_hash, ao_receber=ao_receber,
                                                          todos_prazos=todos_prazos),
    )
    return resultado, novos | novos_gerais


def _consultar_e_registrar(usuario, ambiente, login, tipos_aviso, consultar):
    """Faz uma consulta (consultar(ao_receber)) e grava a resposta e os avisos. None se a consulta não se aplica.

    tipos_aviso: o filtro pedido ('URG': todos os avisos que chegarem são urgentes; vazio: todos os avisos).
    """
    consulta = None

    def guardar_resposta(conteudo):
        nonlocal consulta
        consulta = ConsultaAvisos.objects.create(
            usuario=usuario, ambiente=ambiente, login=login, resposta=bytes(conteudo), tipos_aviso=tipos_aviso,
        )

    try:
        resultado = consultar(guardar_resposta)
    except mni.RespostaGrandeDemais:
        if consulta is not None:  # a parte que chegou ficou gravada: não se perde tudo
            consulta.mensagens = ('Resposta acima do tamanho máximo: gravada só até o limite, '
                                  'sem os avisos interpretados.')
            consulta.save(update_fields=['mensagens'])
            logger.error('Avisos pendentes: resposta acima do limite gravada cortada (consulta #%s).', consulta.pk)
        raise
    if resultado is None:  # a versão do MNI não tem o filtro pedido
        return None
    novos = set()
    if consulta is None:  # nada chegou do tribunal
        return resultado, novos

    registros = []  # (aviso interpretado, registro do aviso)
    with transaction.atomic():
        consulta.sucesso = resultado.sucesso
        consulta.mensagens = '\n'.join(resultado.mensagens)
        consulta.total_avisos = len(resultado.avisos)
        consulta.save(update_fields=['sucesso', 'mensagens', 'total_avisos'])
        for aviso in resultado.avisos:
            urgente = tipos_aviso == URGENTE or aviso.tipo_codigo == URGENTE
            dados = {
                'consulta': consulta, 'login': login, 'urgente': urgente,
                **{campo: getattr(aviso, campo) for campo in CAMPOS},
                **{campo: _cortar(campo, getattr(aviso, campo)) for campo in CAMPOS_TEXTO},
                'parametros': [list(par) for par in aviso.parametros],
            }
            if not aviso.id:
                obj, criado = AvisoPendente.objects.create(usuario=usuario, ambiente=ambiente, **dados), True
            else:
                # Se o tribunal devolver de novo um aviso já guardado, mantém o registro original.
                obj, criado = AvisoPendente.objects.get_or_create(
                    usuario=usuario, ambiente=ambiente, id_aviso=_cortar('id_aviso', aviso.id), defaults=dados,
                )
            if urgente and not obj.urgente:  # já guardado, mas só agora reconhecido como urgente
                obj.urgente = True
                obj.save(update_fields=['urgente'])
            if criado:
                novos.add(obj.pk)
            registros.append((aviso, obj))
    _registrar_processos(usuario, ambiente, registros)
    if novos:
        logger.info('%s aviso(s) pendente(s) registrado(s) (consulta #%s).', len(novos), consulta.pk)
    return resultado, novos


def _registrar_processos(usuario, ambiente, registros):
    """Registro leve dos processos dos avisos, sem consultar o tribunal (judicial/docs/0001).

    Fora da transação dos avisos: uma falha aqui não pode custar avisos, que o tribunal não entrega de novo.
    """
    processos = {}  # número -> registro do processo (vários avisos do mesmo processo: um registro)
    for aviso, obj in registros:
        if aviso.processo is None or obj.processo_id:
            continue
        numero = aviso.processo.numero
        try:
            if numero not in processos:
                processos[numero] = sincronizacao.registrar_do_aviso(usuario, ambiente, aviso.processo)
        except Exception:
            logger.exception('Falha ao registrar o processo do aviso #%s', obj.pk)
            processos[numero] = None
        if processos[numero] is not None:
            AvisoPendente.objects.filter(pk=obj.pk).update(processo=processos[numero])


def abrir_prazo(usuario, aviso, login, senha_hash, todos_do_processo=False):
    """Dá ciência no tribunal (consultarTeorComunicacao), o que abre o prazo. IRREVERSÍVEL.

    todos_do_processo=False: só este aviso (identificadorAviso). True: todos os avisos pendentes do usuário
    no processo do aviso (numeroProcesso); o tribunal consome todos eles.

    A resposta bruta fica gravada (ConsultaTeor) antes de ser interpretada: ela traz o teor das comunicações
    e o tribunal não a entrega de novo. Com sucesso, cada aviso atingido recebe ciencia_em e, se o tribunal
    informar o fim do prazo (dataPrazoCalculado), passa a "Aberto" com o início e o fim do prazo, como viriam
    no consultarAvisosPendentes (inicioPrazo/finalPrazo).
    Retorna (ResultadoTeor, avisos com a ciência registrada).
    """
    if todos_do_processo and not aviso.numero_processo:
        raise ValueError('Aviso sem número de processo.')
    consulta = None

    def guardar_resposta(conteudo):
        nonlocal consulta
        consulta = ConsultaTeor.objects.create(
            usuario=usuario, ambiente=aviso.ambiente, aviso=aviso, login=login, resposta=bytes(conteudo),
        )

    pedido = {'numero_processo': aviso.numero_processo} if todos_do_processo else {'id_aviso': aviso.id_aviso}
    try:
        resultado = mni.consultar_teor_comunicacao(aviso.ambiente, login, senha_hash, ao_receber=guardar_resposta,
                                                   **pedido)
    except mni.RespostaGrandeDemais:
        if consulta is not None:
            consulta.mensagens = 'Resposta acima do tamanho máximo: gravada só até o limite, sem interpretação.'
            consulta.save(update_fields=['mensagens'])
        raise
    atingidos = []
    with transaction.atomic():
        if consulta is not None:
            consulta.sucesso = resultado.sucesso
            consulta.mensagens = '\n'.join(resultado.mensagens)
            consulta.save(update_fields=['sucesso', 'mensagens'])
        if resultado.sucesso:
            if todos_do_processo:
                # O tribunal desativa todos os avisos pendentes do processo: todos os que aguardavam abertura
                # aqui ficam com a ciência, com as datas da comunicação correspondente quando ela vier.
                por_id = {c.id: c for c in resultado.comunicacoes if c.id}
                atingidos = [a for a in AvisoPendente.objects.filter(
                    usuario=usuario, ambiente=aviso.ambiente, numero_processo=aviso.numero_processo, pendente=True,
                    ciencia_em__isnull=True) if a.pode_abrir_prazo]
                for a in atingidos:
                    _registrar_ciencia(a, por_id.get(a.id_aviso))
                sem_registro = set(por_id) - {a.id_aviso for a in atingidos}
                if sem_registro:
                    logger.info('Abertura de prazo por processo: %s comunicação(ões) sem aviso aguardando abertura '
                                'guardado (consulta de teor #%s).', len(sem_registro), consulta.pk if consulta else '-')
            else:
                _registrar_ciencia(aviso, resultado.comunicacao(aviso.id_aviso))
                atingidos = [aviso]
    logger.info('Abertura de prazo (%s) do aviso #%s: %s, %s aviso(s) com ciência (consulta de teor #%s).',
                'processo' if todos_do_processo else 'aviso', aviso.pk,
                'sucesso' if resultado.sucesso else 'recusada', len(atingidos), consulta.pk if consulta else '-')
    return resultado, atingidos


def _registrar_ciencia(aviso, comunicacao):
    aviso.ciencia_em = timezone.now()
    campos = ['ciencia_em', 'atualizado_em']
    if comunicacao is not None and comunicacao.data_prazo_calculado:
        # Mesmo formato do consultarAvisosPendentes do eproc: horário de Brasília, AAAAMMDDHHMMSS.
        novos = [('finalPrazo', _data_eproc(comunicacao.data_prazo_calculado))]
        if comunicacao.inicio_prazo:
            novos.append(('inicioPrazo', _data_eproc(comunicacao.inicio_prazo)))
        substituidos = {nome for nome, _ in novos}
        aviso.parametros = [par for par in aviso.parametros if par[0] not in substituidos] + [list(p) for p in novos]
        aviso.situacao_tribunal = 'Aberto'
        campos += ['parametros', 'situacao_tribunal']
    aviso.save(update_fields=campos)


def _data_eproc(valor):
    return timezone.localtime(valor).strftime('%Y%m%d%H%M%S')


def ultima_consulta(usuario, ambiente):
    """Data da última consulta ao tribunal que trouxe resposta (do próprio usuário)."""
    return (
        ConsultaAvisos.objects.filter(usuario=usuario, ambiente=ambiente)
        .order_by('-realizada_em').values_list('realizada_em', flat=True).first()
    )


def avisos_guardados(usuario, ambiente):
    """Avisos ainda pendentes do usuário neste ambiente — somente os dele."""
    # O XML original não é exibido na lista: evita trazer essa coluna (grande) do banco.
    return AvisoPendente.objects.filter(usuario=usuario, ambiente=ambiente, pendente=True).defer('xml')


# --- avisos agrupados por tipo de comunicação (tela inicial: processos com avisos pendentes) --------

# Na ordem de exibição. Os urgentes também aparecem juntos, num bloco no topo do Painel (agrupar_urgentes).
GRUPOS = (
    ('CIT', 'Citações'), ('INT', 'Intimações'), ('IDP', 'Intimações de despacho'), ('IDC', 'Intimações de decisão'),
    ('IAD', 'Intimações de audiência'), ('IST', 'Intimações de sentença'), ('IAC', 'Intimações de acórdão'),
    ('NOT', 'Notificações'), ('VIS', 'Vistas para manifestação'), ('URG', 'Urgentes'),
    ('PTA', 'Pautas de julgamento/audiência'),
)


@dataclass
class ProcessoComAvisos:
    numero: str
    registro: object = None  # judicial.Processo, quando o processo já está gravado
    avisos: list = field(default_factory=list)

    @property
    def numero_formatado(self):
        return mni.formatar_numero_processo(self.numero)


@dataclass
class GrupoDeAvisos:
    codigo: str
    titulo: str
    processos: list[ProcessoComAvisos] = field(default_factory=list)
    por_peticao: bool = False  # grupo de um tipo de petição (agrupar_por_peticao_e_tipo), e não de comunicação

    @property
    def total_avisos(self):
        return sum(len(p.avisos) for p in self.processos)

    @property
    def tem_prazo_a_abrir(self):
        """Algum aviso aguarda abertura: o prazo começa quando o usuário confirma a ciência (Abrir prazo)."""
        return any(a.pode_abrir_prazo for p in self.processos for a in p.avisos)


def _por_data(avisos):
    """Do aviso disponibilizado mais recentemente ao mais antigo."""
    return sorted(avisos, key=lambda a: mni.comum.ordem_data(a.data_disponibilizacao), reverse=True)


def _adicionar(grupo, aviso):
    """Põe o aviso no item do seu processo dentro do grupo (cria o item se for o primeiro aviso do processo)."""
    chave = aviso.numero_processo or f'aviso-{aviso.pk}'
    item = next((p for p in grupo.processos if p.numero == chave), None)
    if item is None:
        item = ProcessoComAvisos(numero=aviso.numero_processo, registro=aviso.processo)
        grupo.processos.append(item)
    item.avisos.append(aviso)


def agrupar_por_tipo(avisos):
    """Grupos por tipo de comunicação, na ordem de GRUPOS, só os que têm avisos.

    Dentro de cada grupo, um item por processo, com os avisos daquele tipo; o processo com o aviso
    mais recente vem primeiro. Um processo com avisos de tipos diferentes aparece em cada grupo.
    Tipos fora da lista vão para grupos próprios, no fim.
    """
    titulos = dict(GRUPOS)
    por_tipo = {}
    for aviso in _por_data(avisos):
        codigo = aviso.tipo_codigo or ''
        grupo = por_tipo.setdefault(codigo, GrupoDeAvisos(codigo, titulos.get(codigo) or f'Outras comunicações ({codigo or "sem tipo"})'))
        _adicionar(grupo, aviso)
    ordem = [codigo for codigo, _ in GRUPOS]
    return sorted(por_tipo.values(), key=lambda g: (ordem.index(g.codigo) if g.codigo in ordem else len(ordem), g.codigo))


def agrupar_por_peticao_e_tipo(avisos):
    """Grupos de uma seção do Painel: um para cada tipo de petição e, depois, os grupos por tipo de comunicação.

    Os avisos com o tipo de petição (outroParametro tipoPeticao do eproc, nas comunicações externas e nos pedidos
    de dilação) formam um grupo por tipo de petição, do que tem mais avisos ao que tem menos (empate: pelo nome).
    Os demais seguem agrupar_por_tipo. Cada aviso fica num grupo só.
    """
    por_peticao, demais = {}, []
    for aviso in _por_data(avisos):
        if not (tipo := aviso.tipo_peticao):
            demais.append(aviso)
            continue
        if tipo not in por_peticao:
            por_peticao[tipo] = GrupoDeAvisos(f'peticao:{tipo}', tipo, por_peticao=True)
        _adicionar(por_peticao[tipo], aviso)
    peticoes = sorted(por_peticao.values(), key=lambda g: (-g.total_avisos, g.titulo))
    return peticoes + agrupar_por_tipo(demais)


def agrupar_urgentes(avisos):
    """Grupo único com os avisos urgentes (de qualquer tipo e situação), por processo; None se não houver."""
    urgentes = [a for a in avisos if a.urgente]
    if not urgentes:
        return None
    grupo = GrupoDeAvisos(URGENTE, 'Urgentes')
    for aviso in _por_data(urgentes):
        _adicionar(grupo, aviso)
    return grupo


# --- seções do Painel pela situação do aviso no tribunal ---------------------------------------------

# O eproc informa a situação do prazo de cada aviso (outroParametro "status", MNI 3.0 com
# informacoesDetalhadas): "Aberto" quando o prazo já começou; "Aguardando Abertura" antes da ciência.
# Os avisos de audiência designada não têm prazo nem essa situação: só aguardam a audiência.
ABERTAS, AGUARDANDO_ABERTURA, AGUARDANDO_AUDIENCIA, OUTROS = 'abertas', 'aguardando', 'audiencia', 'outros'
SECOES = (  # (código, título, descrição, aparece mesmo vazia, rótulo e ícone do indicador no resumo do Painel)
    (ABERTAS, 'Intimações com prazo aberto', 'Prazo já em curso.', True, 'Prazo aberto', 'hourglass_top'),
    (AGUARDANDO_ABERTURA, 'Aguardando abertura', 'Ainda sem ciência: o prazo não começou.', True,
     'Aguardando abertura', 'mark_email_unread'),
    (AGUARDANDO_AUDIENCIA, 'Aguardando audiência', '', False, 'Aguardando audiência', 'event'),
    (OUTROS, 'Outros avisos', '', False, 'Outros avisos', 'inbox'),  # sem situação nem audiência (ex.: MNI 2.2.2)
)


def situacao_de_abertura(aviso):
    situacao = (aviso.situacao_tribunal or '').strip().lower()
    if situacao == 'aberto':
        return ABERTAS
    if situacao == 'aguardando abertura':
        return AGUARDANDO_ABERTURA
    if aviso.data_audiencia:
        return AGUARDANDO_AUDIENCIA
    return OUTROS


@dataclass
class SecaoDeAvisos:
    codigo: str
    titulo: str
    descricao: str
    grupos: list[GrupoDeAvisos]
    total_avisos: int
    total_processos: int
    rotulo: str = ''  # do indicador no resumo do Painel
    icone: str = ''


PRAZO_PROXIMO_DIAS = 5  # o Painel destaca os prazos finais de hoje até estes dias à frente


@dataclass
class ResumoDePrazos:
    """Para o Painel: o prazo final mais próximo (de hoje em diante) e quantos avisos vencem logo."""
    proximo: object = None  # date
    dias: int | None = None  # dias até o próximo (0 = hoje)
    em_breve: int = 0  # avisos com o prazo final de hoje até PRAZO_PROXIMO_DIAS dias
    janela: int = PRAZO_PROXIMO_DIAS

    @property
    def nivel(self):
        """Destaque do próximo prazo no Painel: critico (hoje ou amanhã), atencao (na janela) ou tranquilo."""
        if self.dias is None:
            return ''
        return 'critico' if self.dias <= 1 else 'atencao' if self.dias <= self.janela else 'tranquilo'


def resumir_prazos(avisos, hoje) -> ResumoDePrazos:
    """O prazo final vem do tribunal (finalPrazo), só nos avisos com o prazo aberto."""
    finais = [d for a in avisos if (final := a.data_final_prazo) and (d := timezone.localtime(final).date()) >= hoje]
    if not finais:
        return ResumoDePrazos()
    proximo = min(finais)
    return ResumoDePrazos(proximo=proximo, dias=(proximo - hoje).days,
                          em_breve=sum(1 for d in finais if (d - hoje).days <= PRAZO_PROXIMO_DIAS))


def separar_por_situacao(avisos):
    """Seções do Painel, cada uma agrupada por tipo de petição e por tipo de comunicação (agrupar_por_peticao_e_tipo):
    abertas, aguardando abertura e, se houver,
    aguardando audiência e outros avisos. As duas primeiras aparecem sempre; as demais, só quando há aviso.
    """
    por_situacao = {}
    for aviso in avisos:
        por_situacao.setdefault(situacao_de_abertura(aviso), []).append(aviso)
    secoes = []
    for codigo, titulo, descricao, sempre, rotulo, icone in SECOES:
        lista = por_situacao.get(codigo, [])
        if not lista and not sempre:
            continue
        secoes.append(SecaoDeAvisos(
            codigo, titulo, descricao, agrupar_por_peticao_e_tipo(lista),
            total_avisos=len(lista), total_processos=len({a.numero_processo or a.pk for a in lista}),
            rotulo=rotulo, icone=icone,
        ))
    return secoes
