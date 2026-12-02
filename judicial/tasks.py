"""Tarefas do módulo judicial (fila "ingestao": o worker que já fala com os tribunais; ver config/settings.py).

A mensagem leva só o id do processo. Login e hash da senha ficam no cache sem persistência
(judicial/sincronizacao.py, agendar_captura), como no acesso da ingestão (ingestao/docs/0005).
"""

import logging

from celery import shared_task

from . import limitador, mni, sincronizacao
from .models import Processo

logger = logging.getLogger('judicial.sincronizacao')



@shared_task(name='judicial.capturar_hashes')
def capturar_hashes(processo_id):
    """consultarAlteracao depois da primeira sincronização, só para gravar os hashes (docs/0001).

    Sem nova tentativa: sem os hashes, o próximo acesso ao processo sincroniza de novo por completo.
    """
    acesso = sincronizacao.acesso_da_captura(processo_id)
    registro = Processo.objects.select_related('ambiente').filter(pk=processo_id).first()
    if acesso is None or registro is None:
        return
    login, senha_hash = acesso
    try:
        with limitador.segundo_plano():  # cede a vez às telas (docs/0004)
            alteracao = mni.consultar_alteracao(registro.ambiente, login, senha_hash, registro.numero)
    except mni.ErroMNI as exc:
        logger.warning('Hashes do processo #%s não capturados: %s', processo_id, exc)
        return
    if not alteracao.sucesso or not alteracao.hashes:
        logger.warning('Hashes do processo #%s não capturados: %s', processo_id, ' '.join(alteracao.mensagens))
        return
    sincronizacao.gravar_hashes(registro, alteracao)


@shared_task(name='judicial.sincronizar_fila')
def sincronizar_fila(tribunal):
    """Fila de sincronização do tribunal (docs/0004): um processo por vez, espaçados, em rodízio entre os usuários."""
    sincronizacao.processar_fila(tribunal)


@shared_task(name='judicial.verificar_processo')
def verificar_processo(processo_id):
    """Verificação do processo aberto na tela, exibido do banco enquanto isso (docs/0005): prioridade de tela."""
    sincronizacao.verificar(processo_id)
