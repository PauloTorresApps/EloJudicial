"""Tarefas do Celery da síntese, na fila `ia` (planos/sintese.md; sintese/docs/0001 e 0002).

Mensagens só com ids (regra R5). Cada tarefa relê o estado no banco e é idempotente: a mesma mensagem pode
ser entregue mais de uma vez (acks tardios). Toda unidade termina com um desfecho gravado, mesmo em erro,
para o contador do fan-in chegar a zero.
"""

import logging

from celery import shared_task
from celery.exceptions import SoftTimeLimitExceeded
from django.conf import settings
from django.db import transaction

from . import execucao as fluxo
from . import consolidacao, llm, mapeamento, ordenacao, progresso, residuo
from .models import (DocumentoAnalisado, EstadoFase, Execucao, Fase, MapeamentoUnidade, OrdemDoEvento, ResiduoVinculo,
                     UnidadeAnalise)

logger = logging.getLogger(__name__)
Situacao = MapeamentoUnidade.Situacao


def limites(tarefa):
    """soft_time_limit e time_limit da tarefa, de SINTESE['LIMITES'] (S10.5)."""
    configuracao = settings.SINTESE['LIMITES']
    return {'soft_time_limit': configuracao[tarefa], 'time_limit': configuracao[tarefa] + configuracao['MARGEM_S']}


def gerar(usuario, processo_id, perspectiva=None):
    """(execução, criada). Nova execução: fixa os perfis (llm.ConfiguracaoInvalida se faltar algum) e enfileira
    a preparação; a geração só segue depois que o dono aprovar a estimativa de custo (aprovar)."""
    with transaction.atomic():
        execucao, criada = fluxo.nova_execucao(usuario, processo_id, perspectiva)
        if criada:
            llm.fixar_perfis(execucao)
            transaction.on_commit(lambda: preparar_execucao.delay(execucao.pk))
    return execucao, criada


@shared_task(name='sintese.preparar_execucao', **limites('preparar_execucao'))
def preparar_execucao(execucao_id):
    """Retrato, fases, índice e unidades (sem LLM); a execução fica PREPARADA, esperando a aprovação do custo."""
    execucao = Execucao.objects.select_related('sintese').filter(pk=execucao_id, estado=Execucao.Estado.PREPARANDO).first()
    if execucao is None:
        return
    try:
        fluxo.preparar(execucao)
    except Exception:
        logger.exception('execucao=%s: erro na preparação', execucao_id)
        with transaction.atomic():
            e = fluxo._travar(execucao_id)
            if e.estado == Execucao.Estado.PREPARANDO:
                fluxo._transicionar(e, e.estado, Execucao.Estado.FALHOU, motivo='Erro interno na preparação.')


def aprovar(execucao, usuario):
    """O dono aprovou a estimativa: a ordem dos documentos de cada evento e, depois, o MAP."""
    with transaction.atomic():
        iniciar_analise(execucao, autor=usuario)


def aprovar_replay(execucao):
    """O replay (replay_sintese) teve a estimativa aprovada no terminal: como aprovar, sem autor."""
    with transaction.atomic():
        iniciar_analise(execucao, motivo=f'replay da execução #{execucao.replay_de_id}: estimativa aprovada no terminal')


def iniciar_analise(execucao, autor=None, **opcoes):
    """Depois da aprovação: PREPARADA → ORDENANDO, com uma tarefa por evento com vários documentos com texto
    (sintese/docs/0048); sem nenhum, direto para o MAP. Chame dentro de uma transação."""
    eventos = fluxo.iniciar_ordenacao(execucao, autor=autor, **opcoes)
    if eventos is None:
        iniciar_mapeamento(execucao, autor=autor, **opcoes)
        return
    transaction.on_commit(lambda: [ordenar_evento.delay(execucao.pk, n) for n in eventos])


@shared_task(bind=True, name='sintese.ordenar_evento', max_retries=None, **limites('ordenar_evento'))
def ordenar_evento(self, execucao_id, evento):
    """A ordem dos documentos de um evento (sintese/docs/0048); o último evento reindexa e enfileira o MAP."""
    execucao = Execucao.objects.select_related('sintese').filter(pk=execucao_id).first()
    if (execucao is None or execucao.estado != Execucao.Estado.ORDENANDO
            or OrdemDoEvento.objects.filter(execucao=execucao, evento=evento).exists()):
        return
    configuracao = settings.SINTESE['MAP']
    falhou = OrdemDoEvento.Situacao.FALHOU
    try:
        desfecho = ordenacao.ordenar(execucao, evento)
    except llm.ErroTransitorio as exc:
        if self.request.retries < configuracao['NOVAS_TENTATIVAS_TRANSITORIAS']:
            raise self.retry(countdown=configuracao['ESPERA_TRANSITORIA_S'] * 2 ** self.request.retries) from None
        desfecho = ordenacao.Desfecho(falhou, '', motivo=f'Serviço de IA indisponível ({exc}).')
    except SoftTimeLimitExceeded:
        desfecho = ordenacao.Desfecho(falhou, '', motivo='A avaliação da ordem passou do tempo limite.')
    except Exception:
        logger.exception('execucao=%s evento=%s: erro na ordem dos documentos', execucao_id, evento)
        desfecho = ordenacao.Desfecho(falhou, '', motivo='Erro interno na avaliação da ordem.')
    logger.info('execucao=%s evento=%s: ordem %s', execucao_id, evento, desfecho.situacao)
    try:
        _registrar_ordem(execucao_id, evento, desfecho)
    except Exception:
        # A gravação desfez tudo: o evento fica na ordem do tribunal, para o contador chegar a zero (0048).
        logger.exception('execucao=%s evento=%s: erro ao gravar a ordem dos documentos', execucao_id, evento)
        _registrar_ordem(execucao_id, evento, ordenacao.Desfecho(falhou, desfecho.chave,
                                                                motivo='Erro interno ao gravar a ordem avaliada.'))


def _registrar_ordem(execucao_id, evento, desfecho):
    with transaction.atomic():
        ids = fluxo.registrar_ordem(execucao_id, evento, desfecho)
        if ids is not None:
            transaction.on_commit(lambda: [mapear_unidade.delay(i) for i in ids])
            _seguir_se_mapeada(execucao_id)


def iniciar_mapeamento(execucao, autor=None, **opcoes):
    """Põe a execução preparada em MAPEANDO e enfileira uma tarefa por unidade, depois do commit."""
    ids = fluxo.iniciar_mapeamento(execucao, autor=autor, **opcoes)
    transaction.on_commit(lambda: [mapear_unidade.delay(i) for i in ids])
    _seguir_se_mapeada(execucao.pk)
    return ids


def _seguir_se_mapeada(execucao_id):
    """Encadeia a vinculação quando o MAP terminou (a tarefa é idempotente)."""
    if Execucao.objects.filter(pk=execucao_id, estado=Execucao.Estado.MAPEADA).exists():
        transaction.on_commit(lambda: vincular_execucao.delay(execucao_id))


@shared_task(bind=True, name='sintese.mapear_unidade', max_retries=None, **limites('mapear_unidade'))
def mapear_unidade(self, unidade_id):
    unidade = (UnidadeAnalise.objects.select_related('execucao__sintese', 'documento')
               .filter(pk=unidade_id).first())
    if (unidade is None or unidade.execucao.estado != Execucao.Estado.MAPEANDO
            or MapeamentoUnidade.objects.filter(unidade_id=unidade_id).exists()):
        return
    configuracao = settings.SINTESE['MAP']
    try:
        with progresso.processando('unidade', unidade_id, prazo=self.time_limit):  # a tela mostra o spinner na peça
            desfecho = mapeamento.mapear(unidade)
    except llm.ErroTransitorio as exc:
        if self.request.retries < configuracao['NOVAS_TENTATIVAS_TRANSITORIAS']:
            raise self.retry(countdown=configuracao['ESPERA_TRANSITORIA_S'] * 2 ** self.request.retries) from None
        desfecho = mapeamento.Desfecho(Situacao.FALHOU, motivo=f'Serviço de IA indisponível ({exc}).')
    except SoftTimeLimitExceeded:
        desfecho = mapeamento.Desfecho(Situacao.FALHOU, motivo='A análise passou do tempo limite.')
    except Exception:
        logger.exception('unidade=%s: erro no MAP', unidade_id)
        desfecho = mapeamento.Desfecho(Situacao.FALHOU, motivo='Erro interno na análise.')
    logger.info('execucao=%s unidade=%s: %s', unidade.execucao_id, unidade_id, desfecho.situacao)
    if fluxo.registrar_mapeamento(unidade, desfecho.situacao, desfecho.extracao, desfecho.motivo):
        _seguir_se_mapeada(unidade.execucao_id)


# --- vinculação (S5) ------------------------------------------------------------------------------

@shared_task(name='sintese.vincular_execucao', **limites('vincular_execucao'))
def vincular_execucao(execucao_id):
    """Camadas 1–3 e, depois do commit, uma tarefa por peça que vai à camada 4. Só age em execução MAPEADA."""
    execucao = Execucao.objects.filter(pk=execucao_id, estado=Execucao.Estado.MAPEADA).first()
    if execucao is None:
        return
    try:
        with transaction.atomic():
            pendentes = fluxo.iniciar_vinculacao(execucao)
            transaction.on_commit(lambda: [vincular_peca.delay(pk, candidatos) for pk, candidatos in pendentes.items()])
            _seguir_se_vinculada(execucao_id)
    except fluxo.TransicaoInvalida:  # outra entrega da mesma mensagem chegou antes
        return


@shared_task(bind=True, name='sintese.vincular_peca', max_retries=None, **limites('vincular_peca'))
def vincular_peca(self, documento_id, candidatos):
    """Camada 4 para uma peça; `candidatos`: os id_documento escolhidos pelas camadas 1–3."""
    documento = DocumentoAnalisado.objects.select_related('execucao__sintese').filter(pk=documento_id).first()
    if (documento is None or documento.execucao.estado != Execucao.Estado.VINCULANDO
            or ResiduoVinculo.objects.filter(execucao=documento.execucao, documento=documento).exists()):
        return
    lista = documento.execucao.documentos.filter(id_documento__in=candidatos)
    lista = sorted(lista, key=lambda d: candidatos.index(d.id_documento))
    configuracao = settings.SINTESE['MAP']
    try:
        with progresso.processando('documento', documento_id, prazo=self.time_limit):
            desfecho = residuo.resolver(documento.execucao, documento, lista)
    except llm.ErroTransitorio as exc:
        if self.request.retries < configuracao['NOVAS_TENTATIVAS_TRANSITORIAS']:
            raise self.retry(countdown=configuracao['ESPERA_TRANSITORIA_S'] * 2 ** self.request.retries) from None
        desfecho = residuo.Desfecho(ResiduoVinculo.Situacao.FALHOU, motivo=f'Serviço de IA indisponível ({exc}).')
    except SoftTimeLimitExceeded:
        desfecho = residuo.Desfecho(ResiduoVinculo.Situacao.FALHOU, motivo='A análise passou do tempo limite.')
    except Exception:
        logger.exception('documento=%s: erro na vinculação', documento_id)
        desfecho = residuo.Desfecho(ResiduoVinculo.Situacao.FALHOU, motivo='Erro interno na vinculação.')
    logger.info('execucao=%s documento=%s: vínculo %s', documento.execucao_id, documento_id, desfecho.situacao)
    if fluxo.registrar_residuo(documento, desfecho.situacao, candidatos, desfecho.vinculo, desfecho.motivo,
                               desfecho.citado):
        _seguir_se_vinculada(documento.execucao_id)


# --- consolidação (S7) ----------------------------------------------------------------------------

def _seguir_se_vinculada(execucao_id):
    """Encadeia a consolidação quando a vinculação terminou (a tarefa é idempotente)."""
    if Execucao.objects.filter(pk=execucao_id, estado=Execucao.Estado.VINCULADA).exists():
        transaction.on_commit(lambda: consolidar_execucao.delay(execucao_id))


@shared_task(name='sintese.consolidar_execucao', **limites('consolidar_execucao'))
def consolidar_execucao(execucao_id):
    """VINCULADA → CONSOLIDANDO e, depois do commit, a primeira fase. As fases vão uma de cada vez: o estado
    de cada uma é a base da seguinte."""
    execucao = Execucao.objects.filter(pk=execucao_id, estado=Execucao.Estado.VINCULADA).first()
    if execucao is None:
        return
    try:
        with transaction.atomic():
            ordem = fluxo.iniciar_consolidacao(execucao)
            if ordem is not None:
                transaction.on_commit(lambda: consolidar_fase.delay(execucao_id, ordem))
    except fluxo.TransicaoInvalida:
        return


@shared_task(bind=True, name='sintese.consolidar_fase', max_retries=None, **limites('consolidar_fase'))
def consolidar_fase(self, execucao_id, ordem):
    fase = Fase.objects.select_related('execucao__sintese').filter(execucao_id=execucao_id, ordem=ordem).first()
    if (fase is None or fase.execucao.estado != Execucao.Estado.CONSOLIDANDO
            or EstadoFase.objects.filter(fase=fase).exists()):
        return
    configuracao = settings.SINTESE['MAP']
    try:
        resultado = consolidacao.consolidar_fase(fase.execucao, fase, fluxo.estado_anterior(fase))
    except llm.ErroTransitorio as exc:
        if self.request.retries < configuracao['NOVAS_TENTATIVAS_TRANSITORIAS']:
            raise self.retry(countdown=configuracao['ESPERA_TRANSITORIA_S'] * 2 ** self.request.retries) from None
        _degradar(execucao_id, ordem, f'Fase {ordem}: serviço de IA indisponível ({exc}).')
        return
    except consolidacao.ConsolidacaoFalhou as exc:
        _degradar(execucao_id, ordem, str(exc))
        return
    except SoftTimeLimitExceeded:
        _degradar(execucao_id, ordem, f'Fase {ordem}: passou do tempo limite.')
        return
    except Exception:
        logger.exception('execucao=%s fase=%s: erro na consolidação', execucao_id, ordem)
        _degradar(execucao_id, ordem, f'Fase {ordem}: erro interno na consolidação.')
        return
    logger.info('execucao=%s fase=%s: %s, narrativa %s', execucao_id, ordem, resultado.situacao,
                resultado.origem_narrativa)
    with transaction.atomic():
        seguinte = fluxo.registrar_fase(fase, resultado)
        if seguinte is not None:
            transaction.on_commit(lambda: consolidar_fase.delay(execucao_id, seguinte))


# --- modo degradado: linha do tempo sem IA (S10.4, sintese/docs/0031) ------------------------------

def _degradar(execucao_id, ordem, motivo):
    """A redação da fase falhou: em vez de FALHOU, a linha do tempo dali em diante."""
    with transaction.atomic():
        if fluxo.degradar(execucao_id, ordem, motivo):
            transaction.on_commit(lambda: montar_linha_do_tempo.delay(execucao_id))


def so_linha_do_tempo(execucao, usuario):
    """O dono escolheu, na execução PREPARADA, só a linha do tempo: nada vai ao modelo de IA, sem custo."""
    with transaction.atomic():
        fluxo.iniciar_linha_do_tempo(execucao, autor=usuario)
        transaction.on_commit(lambda: montar_linha_do_tempo.delay(execucao.pk))


@shared_task(name='sintese.montar_linha_do_tempo', **limites('montar_linha_do_tempo'))
def montar_linha_do_tempo(execucao_id):
    """As fases que faltam como linha do tempo, a verificação e a montagem (sem LLM)."""
    try:
        fluxo.concluir_sem_ia(execucao_id)
    except Exception:
        logger.exception('execucao=%s: erro na linha do tempo', execucao_id)
        fluxo.falhar_consolidacao(execucao_id, 'Erro interno ao montar a linha do tempo.')
