"""Execução do pipeline da síntese (planos/sintese.md).

Por enquanto, só a porta de entrada: toda execução passa por `verificar_execucao_permitida` antes
de enfileirar qualquer tarefa.
"""

from django.conf import settings

from . import fonte, indice, ordem, unidades
from .models import Execucao


class ExecucaoRecusada(Exception):
    """A síntese não pode ser iniciada agora; a mensagem explica o motivo ao usuário."""


def habilitado():
    return settings.SINTESE['HABILITADO']


def verificar_execucao_permitida():
    """Recusa a execução com o módulo desligado ou sem a fila de verdade (regra R15 do plano).

    Sem REDIS_FILA_URL (fora do Docker), o Celery roda as tarefas na própria requisição
    (CELERY_TASK_ALWAYS_EAGER): a tela ficaria minutos presa esperando a LLM.
    """
    if not habilitado():
        raise ExecucaoRecusada('A síntese de processos está desligada (SINTESE_HABILITADO).')
    if getattr(settings, 'CELERY_TASK_ALWAYS_EAGER', False) and not settings.SINTESE['PERMITIR_EAGER']:
        raise ExecucaoRecusada('A síntese precisa da fila de tarefas (REDIS_FILA_URL), que não está configurada: '
                               'sem ela, a tela ficaria presa esperando o modelo de IA.')


def preparar(execucao):
    """Retrato, alertas, índice e unidades da execução (S1.3–S2): só metadados e banco, sem LLM.

    O teto de sigilo da execução (execucao.teto_sigilo) é definido por quem a cria, a partir do perfil
    (sintese/docs/0007); sem perfil com ZDR + deny, é 0.
    """
    dados = fonte.ler(execucao.sintese.usuario, execucao.sintese.processo_id)
    ordem.montar_retrato(execucao, dados)
    unidades.montar_unidades(execucao)
    texto = indice.montar_indice(dados, list(execucao.documentos.all()), execucao.teto_sigilo)
    Execucao.objects.filter(pk=execucao.pk).update(
        indice=texto, indice_sha256=indice.hash_do_indice(texto), estado=Execucao.Estado.PREPARADA)
    execucao.refresh_from_db()
    return execucao
