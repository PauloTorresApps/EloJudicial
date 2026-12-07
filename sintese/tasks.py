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
from . import llm, mapeamento, residuo
from .models import DocumentoAnalisado, Execucao, MapeamentoUnidade, ResiduoVinculo, UnidadeAnalise

logger = logging.getLogger(__name__)
Situacao = MapeamentoUnidade.Situacao


def iniciar_mapeamento(execucao):
    """Põe a execução preparada em MAPEANDO e enfileira uma tarefa por unidade, depois do commit."""
    ids = fluxo.iniciar_mapeamento(execucao)
    transaction.on_commit(lambda: [mapear_unidade.delay(i) for i in ids])
    _seguir_se_mapeada(execucao.pk)
    return ids


def _seguir_se_mapeada(execucao_id):
    """Encadeia a vinculação quando o MAP terminou (a tarefa é idempotente)."""
    if Execucao.objects.filter(pk=execucao_id, estado=Execucao.Estado.MAPEADA).exists():
        transaction.on_commit(lambda: vincular_execucao.delay(execucao_id))


# Pior caso: OPENROUTER_TIMEOUT (180 s) × 3 tentativas de esquema × 2 perfis (principal e reforço). Bem abaixo
# do visibility_timeout de 2 h do broker.
@shared_task(bind=True, name='sintese.mapear_unidade', soft_time_limit=20 * 60, time_limit=22 * 60,
             max_retries=None)
def mapear_unidade(self, unidade_id):
    unidade = (UnidadeAnalise.objects.select_related('execucao__sintese', 'documento')
               .filter(pk=unidade_id).first())
    if (unidade is None or unidade.execucao.estado != Execucao.Estado.MAPEANDO
            or MapeamentoUnidade.objects.filter(unidade_id=unidade_id).exists()):
        return
    configuracao = settings.SINTESE['MAP']
    try:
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

@shared_task(name='sintese.vincular_execucao', soft_time_limit=5 * 60, time_limit=6 * 60)
def vincular_execucao(execucao_id):
    """Camadas 1–3 e, depois do commit, uma tarefa por peça que vai à camada 4. Só age em execução MAPEADA."""
    execucao = Execucao.objects.filter(pk=execucao_id, estado=Execucao.Estado.MAPEADA).first()
    if execucao is None:
        return
    try:
        with transaction.atomic():
            pendentes = fluxo.iniciar_vinculacao(execucao)
            transaction.on_commit(lambda: [vincular_peca.delay(pk, candidatos) for pk, candidatos in pendentes.items()])
    except fluxo.TransicaoInvalida:  # outra entrega da mesma mensagem chegou antes
        return


# Pior caso como no MAP: OPENROUTER_TIMEOUT (180 s) × 3 tentativas de esquema, uma chamada só.
@shared_task(bind=True, name='sintese.vincular_peca', soft_time_limit=12 * 60, time_limit=14 * 60, max_retries=None)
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
    fluxo.registrar_residuo(documento, desfecho.situacao, candidatos, desfecho.vinculo, desfecho.motivo)
