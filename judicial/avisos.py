"""Consulta de avisos pendentes e sincronização local com o que o tribunal devolve.

O consultarAvisosPendentes do MNI devolve a foto do momento: cada aviso volta enquanto estiver pendente no
tribunal, com a situação atual (ex.: "Aguardando Abertura" → "Aberto"). Os processos são movimentados no
próprio sistema do tribunal, e não só pelo EloJudicial, então a cada consulta completa o banco local passa a
espelhar a resposta (judicial/docs/0012): os novos são criados, os já guardados são atualizados e os que
deixaram de vir saem do Painel (pendente=False, sem apagar). A resposta bruta é gravada assim que chega,
antes de ser interpretada.
"""
import logging
from dataclasses import dataclass, field
from datetime import datetime

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from . import mni, sincronizacao
from .models import AvisoPendente, ConsultaAvisos, ConsultaTeor, Processo

logger = logging.getLogger(__name__)

URGENTE = mni.URGENTE  # tipo de comunicação "Urgente"

# O eproc devolve no máximo este número de avisos por resposta: uma resposta desse tamanho pode estar
# incompleta e não serve para retirar do Painel os avisos que não vieram.
LIMITE_RETORNO_AVISOS = 20_000

# Campos de texto do aviso que o tribunal pode mandar maiores que a coluna: cortados no max_length do modelo.
CAMPOS_TEXTO = ('tipo_codigo', 'numero_processo', 'destinatario', 'orgao_julgador', 'tipo_prazo',
                'movimento', 'situacao_tribunal', 'rito', 'situacao_audiencia', 'destinatario_documento',
                'destinatario_qualificacao', 'orgao_julgador_codigo', 'orgao_julgador_instancia',
                'orgao_julgador_localidade')
CAMPOS = ('data_disponibilizacao', 'prazo', 'evento', 'data_movimento', 'data_audiencia', 'xml',
          'codigo_movimento', 'codigo_movimento_nacional')
# Não contam como alteração do aviso: o XML muda junto com os demais (e a resposta inteira fica gravada em
# ConsultaAvisos; ele nem é carregado na comparação); o login só identifica quem consultou.
NAO_CONTAM_COMO_ALTERACAO = ('xml', 'login')
CAMPOS_ATUALIZADOS = ('login', 'urgente', *CAMPOS, *CAMPOS_TEXTO, 'parametros', 'pendente', 'encerrado_em',
                      'atualizado_em')
LOTE = 1000  # linhas por comando nas gravações em lote


def _cortar(campo, valor):
    return valor[:AvisoPendente._meta.get_field(campo).max_length]


@dataclass
class Sincronizacao:
    """O que uma consulta mudou nos avisos guardados (resumo mostrado no Painel)."""
    novos: set = field(default_factory=set)  # pks dos avisos criados agora
    atualizados: set = field(default_factory=set)  # pks dos já guardados que mudaram (ou voltaram a vir)
    encerrados: int = 0  # deixaram de vir e saíram do Painel
    processos_encerrados: set = field(default_factory=set)  # números dos processos desses avisos (vão para a fila)
    completa: bool = False  # a consulta geral veio inteira e foi usada para retirar os que não vieram

    @property
    def resumo(self):
        n, a, e = len(self.novos), len(self.atualizados), self.encerrados
        if not (n or a or e):
            return 'sem alterações'
        return (f'{n} novo{"s" if n != 1 else ""}, {a} atualizado{"s" if a != 1 else ""}, '
                f'{"1 saiu" if e == 1 else f"{e} saíram"}')


@dataclass
class _Consulta:
    tipos_aviso: str  # 'URG' (só os urgentes) ou '' (todos)
    resultado: object  # mni.ResultadoAvisos
    registro: object  # ConsultaAvisos com a resposta bruta; None se nada chegou do tribunal

    @property
    def avisos(self):
        return self.resultado.avisos if self.registro is not None else []


def consultar_e_registrar(usuario, ambiente, login, senha_hash):
    """Consulta os avisos pendentes e sincroniza os guardados com a resposta. Retorna (resultado, Sincronizacao).

    Duas requisições em sequência (o limitador espaça as duas): primeiro só os urgentes (tiposAviso=URG,
    MNI 3.0) — a única forma segura de reconhecê-los, pois o tipoComunicacao da resposta vem do evento —
    e depois todos. Se a consulta de urgentes não der certo (ex.: senha recusada), a geral não é feita.
    A sincronização é feita uma vez, sobre as duas respostas; se a geral falhar, só com os urgentes (eles
    ficam gravados), sem retirar nada do Painel.
    """
    urgentes = _consultar(usuario, ambiente, login, URGENTE, lambda ao_receber: mni.consultar_avisos_urgentes(
        ambiente, login, senha_hash, ao_receber=ao_receber))
    if urgentes is not None and not urgentes.resultado.sucesso:
        return urgentes.resultado, Sincronizacao()
    try:
        geral = _consultar(usuario, ambiente, login, '', lambda ao_receber: mni.consultar_avisos_pendentes(
            ambiente, login, senha_hash, ao_receber=ao_receber))
    except Exception:
        try:  # os urgentes ficam gravados; uma falha aqui não pode esconder o erro da consulta geral
            _sincronizar(usuario, ambiente, login, urgentes, None)
        except Exception:
            logger.exception('Avisos pendentes: falha ao gravar os urgentes depois do erro na consulta geral.')
        raise
    return geral.resultado, _sincronizar(usuario, ambiente, login, urgentes, geral)


def _consultar(usuario, ambiente, login, tipos_aviso, consultar):
    """Faz uma consulta (consultar(ao_receber)) e grava a resposta bruta antes de interpretá-la. None se a
    versão do MNI não tem o filtro pedido."""
    registro = None

    def guardar_resposta(conteudo):
        nonlocal registro
        registro = ConsultaAvisos.objects.create(
            usuario=usuario, ambiente=ambiente, login=login, resposta=bytes(conteudo), tipos_aviso=tipos_aviso,
        )

    try:
        resultado = consultar(guardar_resposta)
    except mni.RespostaGrandeDemais:
        if registro is not None:  # a parte que chegou ficou gravada: não se perde tudo
            registro.mensagens = ('Resposta acima do tamanho máximo: gravada só até o limite, '
                                  'sem os avisos interpretados.')
            registro.save(update_fields=['mensagens'])
            logger.error('Avisos pendentes: resposta acima do limite gravada cortada (consulta #%s).', registro.pk)
        raise
    if resultado is None:
        return None
    if registro is not None:
        registro.sucesso = resultado.sucesso
        registro.mensagens = '\n'.join(resultado.mensagens)
        registro.total_avisos = len(resultado.avisos)
        registro.save(update_fields=['sucesso', 'mensagens', 'total_avisos'])
    return _Consulta(tipos_aviso, resultado, registro)


def _sincronizar(usuario, ambiente, login, urgentes, geral):
    """Grava no banco o que as consultas trouxeram (judicial/docs/0012). Retorna a Sincronizacao.

    Novos: criados. Já guardados: recebem os campos da resposta (e voltam a ficar pendentes, se tinham saído).
    Urgente: veio na consulta de urgentes ou tem o tipo URG. Com a consulta geral completa, os guardados que
    não vieram saem do Painel. Os avisos são reconhecidos de uma consulta para outra pela _chave.
    """
    sinc = Sincronizacao()
    recebidos = {}  # chave -> (id_aviso, aviso, consulta, dados); a geral, mais recente, prevalece
    chaves_urgentes = set()
    for consulta in (urgentes, geral):
        for aviso in consulta.avisos if consulta is not None else ():
            id_aviso, dados = _cortar('id_aviso', aviso.id or ''), _dados(aviso, login)
            chave = _chave(id_aviso, dados)
            recebidos[chave] = (id_aviso, aviso, consulta, dados)
            if consulta.tipos_aviso == URGENTE:
                chaves_urgentes.add(chave)
    geral_respondeu = geral is not None and geral.registro is not None and geral.resultado.sucesso
    if not recebidos and not geral_respondeu:
        return sinc

    agora = timezone.now()
    criar, alterados, vistos, registros = [], [], [], []  # registros: (aviso interpretado, registro do aviso)
    with transaction.atomic():
        # Uma sincronização por vez para o usuário: duas consultas simultâneas (duas abas, ou a consulta
        # automática e o botão) criariam o mesmo aviso duas vezes. A segunda espera e já vê o que a primeira gravou.
        get_user_model().objects.select_for_update().only('pk').get(pk=usuario.pk)
        ids = [chave for chave in recebidos if isinstance(chave, str)]
        existentes = {}  # chave -> registro (com chaves repetidas, fica o mais recente; os outros saem)
        for obj in (AvisoPendente.objects.filter(usuario=usuario, ambiente=ambiente)
                    .filter(Q(id_aviso__in=ids) | Q(id_aviso='')).defer('xml').order_by('pk')):
            existentes[_chave(obj.id_aviso, vars(obj))] = obj
        for chave, (id_aviso, aviso, consulta, dados) in recebidos.items():
            dados['urgente'] = chave in chaves_urgentes or dados['tipo_codigo'] == URGENTE
            obj = existentes.get(chave)
            if obj is None:
                obj = AvisoPendente(usuario=usuario, ambiente=ambiente, consulta=consulta.registro, id_aviso=id_aviso,
                                    visto_em=agora, **dados)
                criar.append(obj)
            else:
                vistos.append(obj.pk)
                if _atualizar(obj, dados, agora):
                    alterados.append(obj)
            registros.append((aviso, obj))
        AvisoPendente.objects.bulk_create(criar, batch_size=LOTE)
        AvisoPendente.objects.bulk_update(alterados, CAMPOS_ATUALIZADOS, batch_size=LOTE)
        AvisoPendente.objects.filter(pk__in=vistos).update(visto_em=agora)
        sinc.novos = {o.pk for o in criar}
        sinc.atualizados = {o.pk for o in alterados}
        if geral_respondeu:
            _encerrar_os_que_nao_vieram(usuario, ambiente, geral, agora, sinc)
    _registrar_processos(usuario, ambiente, registros)
    if sinc.novos or sinc.atualizados or sinc.encerrados:
        logger.info('Avisos pendentes (usuário #%s, ambiente #%s): %s.', usuario.pk, ambiente.pk, sinc.resumo)
    return sinc


def _dados(aviso, login):
    """Campos do registro do aviso, como ficam gravados (para comparar com o que já está guardado)."""
    dados = {
        'login': login,
        **{campo: getattr(aviso, campo) for campo in CAMPOS},
        **{campo: _cortar(campo, getattr(aviso, campo)) for campo in CAMPOS_TEXTO},
        'parametros': [list(par) for par in aviso.parametros],
    }
    for campo, valor in dados.items():
        if isinstance(valor, datetime) and timezone.is_naive(valor):
            # Data sem fuso: o Django a gravaria no fuso padrão. Já assim, ela é igual à que volta do banco.
            dados[campo] = timezone.make_aware(valor, timezone.get_default_timezone())
    return dados


def _chave(id_aviso, campos):
    """Reconhece o aviso de uma consulta para outra: o identificador do tribunal; sem ele (raro), o processo,
    o tipo, a disponibilização e o evento. campos: os do aviso recebido (_dados) ou os do registro."""
    if id_aviso:
        return id_aviso
    return (campos['numero_processo'], campos['tipo_codigo'], campos['data_disponibilizacao'], campos['evento'])


def _atualizar(obj, dados, agora):
    """Põe no aviso guardado (carregado sem o XML) o que veio agora. True se algo mudou ou se ele voltou a vir."""
    mudou = any(getattr(obj, campo) != valor for campo, valor in dados.items()
                if campo not in NAO_CONTAM_COMO_ALTERACAO)
    if not mudou and obj.pendente:
        return False
    for campo, valor in dados.items():
        setattr(obj, campo, valor)
    obj.pendente, obj.encerrado_em, obj.atualizado_em = True, None, agora
    return True


def _encerrar_os_que_nao_vieram(usuario, ambiente, geral, agora, sinc):
    """Retira do Painel os avisos guardados que não vieram na consulta geral: deixaram de estar pendentes no
    tribunal. Não apaga (o registro da ciência e o teor recebido dependem do aviso).

    Os processos deles perdem a validade da sincronização (sincronizado_em vazio): o aviso saiu porque algo
    mudou no tribunal, e a fila (consultar_avisos) os sincroniza mesmo que tenham sido sincronizados há pouco.
    Só com a resposta completa: no limite de retorno do tribunal, a falta de um aviso não prova nada.
    """
    if len(geral.avisos) >= LIMITE_RETORNO_AVISOS:
        logger.warning('Avisos pendentes: %s avisos na consulta #%s, no limite de retorno do tribunal; '
                       'nenhum aviso guardado foi retirado do Painel.', len(geral.avisos), geral.registro.pk)
        return
    nao_vieram = AvisoPendente.objects.filter(usuario=usuario, ambiente=ambiente, pendente=True).filter(
        Q(visto_em__isnull=True) | Q(visto_em__lt=agora),
    )
    processos = dict(nao_vieram.exclude(processo=None).values_list('processo_id', 'processo__numero'))
    sinc.encerrados = nao_vieram.update(pendente=False, encerrado_em=agora, atualizado_em=agora)
    Processo.objects.filter(pk__in=processos).update(sincronizado_em=None)
    sinc.processos_encerrados = set(processos.values())
    sinc.completa = True


def _registrar_processos(usuario, ambiente, registros):
    """Registro leve dos processos dos avisos, sem consultar o tribunal (judicial/docs/0001).

    Fora da transação dos avisos: uma falha aqui não pode desfazer a sincronização dos avisos.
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
    """Data da última consulta geral bem-sucedida do próprio usuário: o momento da situação mostrada no Painel."""
    return (
        ConsultaAvisos.objects.filter(usuario=usuario, ambiente=ambiente, sucesso=True, tipos_aviso='')
        .order_by('-realizada_em').values_list('realizada_em', flat=True).first()
    )


def avisos_guardados(usuario, ambiente):
    """Avisos pendentes no tribunal na última consulta (judicial/docs/0012) — somente os do usuário."""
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
    por_peticao: bool = False  # grupo de petições (agrupar_peticoes), e não de um tipo de comunicação
    _por_chave: dict = field(default_factory=dict, repr=False, compare=False)  # chave_do_processo → item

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


def chave_do_processo(aviso):
    """Identifica o processo do aviso no Painel; o aviso sem número de processo conta como um processo próprio."""
    return aviso.numero_processo or f'aviso-{aviso.pk}'


def _adicionar(grupo, aviso):
    """Põe o aviso no item do seu processo dentro do grupo (cria o item se for o primeiro aviso do processo)."""
    item = grupo._por_chave.get(chave := chave_do_processo(aviso))
    if item is None:
        item = grupo._por_chave[chave] = ProcessoComAvisos(numero=aviso.numero_processo, registro=aviso.processo)
        grupo.processos.append(item)
    item.avisos.append(aviso)


def _por_vencimento(avisos):
    """Do prazo final (finalPrazo do tribunal) mais próximo ao mais distante; sem a data, no fim, do mais recente
    ao mais antigo."""
    return sorted(_por_data(avisos), key=lambda a: (a.data_final_prazo is None, a.data_final_prazo or 0))


def agrupar_por_tipo(avisos, ordenar=_por_data):
    """Grupos por tipo de comunicação, na ordem de GRUPOS, só os que têm avisos.

    Dentro de cada grupo, um item por processo, com os avisos daquele tipo, na ordem de `ordenar` (por padrão, o
    processo com o aviso mais recente primeiro). Um processo com avisos de tipos diferentes aparece em cada grupo.
    Tipos fora da lista vão para grupos próprios, no fim.
    """
    titulos = dict(GRUPOS)
    por_tipo = {}
    for aviso in ordenar(avisos):
        codigo = aviso.tipo_codigo or ''
        grupo = por_tipo.setdefault(codigo, GrupoDeAvisos(codigo, titulos.get(codigo) or f'Outras comunicações ({codigo or "sem tipo"})'))
        _adicionar(grupo, aviso)
    ordem = [codigo for codigo, _ in GRUPOS]
    return sorted(por_tipo.values(), key=lambda g: (ordem.index(g.codigo) if g.codigo in ordem else len(ordem), g.codigo))


def agrupar_por_vencimento(avisos):
    """Prazo aberto: os grupos por tipo, com o processo que vence primeiro no topo (docs/0015)."""
    return agrupar_por_tipo(avisos, ordenar=_por_vencimento)


# Cartões da seção de petições, como as caixinhas do painel do eproc (comparação feita em 2026-12-09 na
# homologação do TJTO): (código, título, tipos de petição em maiúsculas). Tipo fora desta lista: cartão próprio.
CAIXAS_DE_PETICAO = (
    ('relatorio-final', 'Relatório Final - Polícia', ('RELATÓRIO FINAL IPL', 'DILIGÊNCIA CUMPRIDA COTA/MP')),
    ('dilacao', 'Pedidos de Dilação de Prazo', ('PEDIDO DE DILAÇÃO DE PRAZO',)),
    ('apreciacao', 'Pedidos de Apreciação do MP', ('APRECIAÇÃO MP',)),
)


def agrupar_peticoes(avisos):
    """Grupos da seção de petições: um por caixinha do eproc (CAIXAS_DE_PETICAO), na ordem dela, e depois um por
    tipo de petição que não está em nenhuma caixinha. Cada aviso fica num grupo só; só os grupos com avisos."""
    caixa_do_tipo = {tipo: codigo for codigo, _, tipos in CAIXAS_DE_PETICAO for tipo in tipos}
    grupos = {codigo: GrupoDeAvisos(f'peticao:{codigo}', titulo, por_peticao=True)
              for codigo, titulo, _ in CAIXAS_DE_PETICAO}
    outros = {}
    for aviso in _por_data(avisos):
        tipo = aviso.tipo_peticao
        chave = tipo.upper()
        if chave in caixa_do_tipo:
            grupo = grupos[caixa_do_tipo[chave]]
        elif (grupo := outros.get(chave)) is None:
            grupo = outros[chave] = GrupoDeAvisos(f'peticao:{chave}', tipo, por_peticao=True)
        _adicionar(grupo, aviso)
    return ([g for g in grupos.values() if g.processos]
            + sorted(outros.values(), key=lambda g: g.titulo))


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
ABERTAS, AGUARDANDO_ABERTURA, PETICOES, AGUARDANDO_AUDIENCIA, OUTROS = (
    'abertas', 'aguardando', 'peticoes', 'audiencia', 'outros')
@dataclass(frozen=True)
class DefinicaoDeSecao:
    codigo: str
    titulo: str
    descricao: str = ''
    sempre: bool = False  # aparece no Painel mesmo sem avisos
    etapa: str = ''  # rótulo curto, na aba da Fila de trabalho do Painel
    agrupar: object = agrupar_por_tipo  # avisos da seção → grupos (cartões)


# Na ordem do trabalho (Fila de trabalho do Painel, docs/0014): ciência → prazo → petição → audiência.
SECOES = (
    DefinicaoDeSecao(AGUARDANDO_ABERTURA, 'Aguardando abertura',
                     'Ainda sem ciência: o prazo só começa quando você confirmar.', sempre=True,
                     etapa='Aguardando abertura'),
    DefinicaoDeSecao(ABERTAS, 'Intimações com prazo aberto', 'Prazo já em curso — priorize pela data de vencimento.',
                     sempre=True, etapa='Prazo aberto', agrupar=agrupar_por_vencimento),
    # Comunicações com tipo de petição (outroParametro tipoPeticao): relatório final da polícia, pedidos de dilação
    # etc. No eproc ficam em caixinhas próprias, separadas das citações/intimações.
    DefinicaoDeSecao(PETICOES, 'Petições pendentes',
                     'Relatórios finais, pedidos de dilação e de apreciação, como no eproc.',
                     etapa='Petições pendentes', agrupar=agrupar_peticoes),
    DefinicaoDeSecao(AGUARDANDO_AUDIENCIA, 'Aguardando audiência', 'Intimações vinculadas a audiências já designadas.',
                     etapa='Aguardando audiência'),
    # Sem situação nem audiência (ex.: MNI 2.2.2).
    DefinicaoDeSecao(OUTROS, 'Outros avisos', 'Sem situação informada pelo tribunal.', etapa='Outros avisos'),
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
    etapa: str = ''  # rótulo da aba na Fila de trabalho (DefinicaoDeSecao.etapa)

    @property
    def processos_nos_grupos(self):
        """Escala da barra de participação de cada tipo: a soma das linhas da tabela da etapa (um processo com
        avisos de tipos diferentes conta em cada linha)."""
        return sum(len(g.processos) for g in self.grupos)


PRAZO_PROXIMO_DIAS = 5  # o Painel destaca os prazos finais de hoje até estes dias à frente


@dataclass
class ResumoDePrazos:
    """Para o Painel: o prazo final mais próximo (de hoje em diante) e quantos avisos vencem logo."""
    proximo: object = None  # date
    dias: int | None = None  # dias até o próximo (0 = hoje)
    em_breve: int = 0  # avisos com o prazo final de hoje até PRAZO_PROXIMO_DIAS dias
    janela: int = PRAZO_PROXIMO_DIAS


def resumir_prazos(avisos, hoje) -> ResumoDePrazos:
    """O prazo final vem do tribunal (finalPrazo), só nos avisos com o prazo aberto."""
    finais = [d for a in avisos if (final := a.data_final_prazo) and (d := timezone.localtime(final).date()) >= hoje]
    if not finais:
        return ResumoDePrazos()
    proximo = min(finais)
    return ResumoDePrazos(proximo=proximo, dias=(proximo - hoje).days,
                          em_breve=sum(1 for d in finais if (d - hoje).days <= PRAZO_PROXIMO_DIAS))


def filtrar_por_prazo(avisos, todos_prazos):
    """Toggle "Todos os prazos" do Painel, só de exibição: desligado, esconde os avisos com o prazo já em curso.

    A consulta ao tribunal pede sempre todos os prazos (judicial/docs/0012); o filtro reproduz na tela o que
    o tribunal devolveria com todosPrazos=false.
    """
    return list(avisos) if todos_prazos else [a for a in avisos if situacao_de_abertura(a) != ABERTAS]


def secao_do_aviso(aviso):
    """Seção do Painel: as petições na sua; os demais avisos pela situação no tribunal (situacao_de_abertura)."""
    return PETICOES if aviso.tipo_peticao else situacao_de_abertura(aviso)


AUDIENCIAS_VISIVEIS = 4  # audiências de hoje listadas no Painel antes do "Ver todas"


@dataclass
class Audiencia:
    horario: object  # datetime local
    aviso: object  # um dos avisos da audiência (número do processo, descrição e situação)


@dataclass
class ResumoDeAudiencias:
    """Para o Painel: as audiências de hoje, por horário, e o horário da próxima depois de hoje."""
    hoje: list[Audiencia] = field(default_factory=list)
    proxima: object = None

    @property
    def visiveis(self):
        return self.hoje[:AUDIENCIAS_VISIVEIS]

    @property
    def demais(self):
        return self.hoje[AUDIENCIAS_VISIVEIS:]


def resumir_audiencias(avisos, hoje) -> ResumoDeAudiencias:
    """Audiências dos avisos (dataAudiencia do tribunal), de hoje em diante. Vários avisos da mesma audiência
    (mesmo processo e horário) contam uma vez."""
    audiencias = {}
    for aviso in avisos:
        if aviso.data_audiencia and (horario := timezone.localtime(aviso.data_audiencia)).date() >= hoje:
            audiencias.setdefault((chave_do_processo(aviso), horario), Audiencia(horario, aviso))
    em_ordem = sorted(audiencias.values(), key=lambda a: a.horario)
    return ResumoDeAudiencias(
        hoje=[a for a in em_ordem if a.horario.date() == hoje],
        proxima=next((a.horario for a in em_ordem if a.horario.date() > hoje), None),
    )


def separar_por_situacao(avisos, com_abertas=True):
    """Seções do Painel (etapas da Fila de trabalho): aguardando abertura, abertas e, se houver, petições,
    aguardando audiência e outros avisos. As duas primeiras aparecem sempre; as demais, só quando há aviso. As petições são agrupadas como as caixinhas
    do eproc (agrupar_peticoes); as outras seções, por tipo de comunicação (agrupar_por_tipo).
    Cada aviso fica em uma seção e um grupo só. com_abertas=False (toggle "Todos os prazos" desligado): sem a
    seção das abertas.
    """
    por_situacao = {}
    for aviso in avisos:
        por_situacao.setdefault(secao_do_aviso(aviso), []).append(aviso)
    secoes = []
    for d in SECOES:
        lista = por_situacao.get(d.codigo, [])
        if (not lista and not d.sempre) or (d.codigo == ABERTAS and not com_abertas):
            continue
        secoes.append(SecaoDeAvisos(
            d.codigo, d.titulo, d.descricao, d.agrupar(lista),
            total_avisos=len(lista), total_processos=len({chave_do_processo(a) for a in lista}),
            etapa=d.etapa,
        ))
    return secoes
