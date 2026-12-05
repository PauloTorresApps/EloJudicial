"""Execução do pipeline da síntese (planos/sintese.md).

Por enquanto, só a porta de entrada: toda execução passa por `verificar_execucao_permitida` antes
de enfileirar qualquer tarefa.
"""

from django.conf import settings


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
