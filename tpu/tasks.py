"""Tarefas do módulo tpu (fila "ingestao": o worker que fala com os serviços do Judiciário; ver config/settings.py)."""

from celery import shared_task

from . import sincronizacao
from .models import Sincronizacao


@shared_task(name='tpu.sincronizar')
def sincronizar(registro_id):
    """Atualiza a TPU a partir do SGT do CNJ (tpu/docs/0001)."""
    registro = Sincronizacao.objects.filter(pk=registro_id).first()
    if registro is not None and registro.situacao == Sincronizacao.Situacao.ANDAMENTO:
        sincronizacao.sincronizar(registro)
