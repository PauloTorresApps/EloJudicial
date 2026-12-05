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
from . import llm, mapeamento
from .models import Execucao, MapeamentoUnidade, UnidadeAnalise

logger = logging.getLogger(__name__)
Situacao = MapeamentoUnidade.Situacao


def iniciar_mapeamento(execucao):
    """Põe a execução preparada em MAPEANDO e enfileira uma tarefa por unidade, depois do commit."""
    ids = fluxo.iniciar_mapeamento(execucao)
    transaction.on_commit(lambda: [mapear_unidade.delay(i) for i in ids])
    return ids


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
    fluxo.registrar_mapeamento(unidade, desfecho.situacao, desfecho.extracao, desfecho.motivo)
