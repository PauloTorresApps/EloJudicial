"""Registro de logins recusados e alerta de pico (core/docs/0002).

Cada recusa vai para o log com o identificador digitado e o IP; a senha nunca (o Django já a tira de
`credentials`). Um contador no cache (Redis, compartilhado entre os processos do gunicorn) soma as recusas
de todo o sistema numa janela; ao chegar ao limite, um ERROR no logger `core.seguranca` vai por e-mail
aos ADMINS.
"""

import logging

from django.contrib.auth.signals import user_login_failed
from django.core.cache import cache
from django.dispatch import receiver

logger = logging.getLogger('core.seguranca')
JANELA = 10 * 60  # segundos
LIMITE = 30  # recusas na janela, em todo o sistema, que viram alerta
CHAVE = 'seguranca:logins-recusados'


def ip_de(request):
    # O nginx sempre define X-Real-IP com o IP real (PROXY protocol); o web não é acessível sem ele.
    if request is None:
        return '?'
    return request.META.get('HTTP_X_REAL_IP') or request.META.get('REMOTE_ADDR') or '?'


@receiver(user_login_failed)
def login_recusado(sender, credentials, request=None, **kwargs):
    ip = ip_de(request)
    logger.warning('login recusado: usuario=%r ip=%s', str(credentials.get('username', ''))[:150], ip)
    cache.add(CHAVE, 0, JANELA)
    try:
        recusas = cache.incr(CHAVE)
    except ValueError:  # a janela expirou entre o add e o incr
        cache.set(CHAVE, 1, JANELA)
        recusas = 1
    if recusas == LIMITE:  # uma vez por janela
        logger.error('ALERTA: %d logins recusados em até %d minutos (último IP %s).', LIMITE, JANELA // 60, ip)
