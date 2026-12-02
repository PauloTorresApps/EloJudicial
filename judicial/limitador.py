"""Limitador das requisições aos tribunais: uma por vez por tribunal, com intervalo mínimo entre elas.

REGRA DO PROJETO: nunca disparar várias requisições ao MNI num intervalo curto (em paralelo ou
em sequência rápida) — o tribunal pode bloquear o IP do EloJudicial. Todo acesso HTTP a um
tribunal passa por vez_do_tribunal(url), dentro de judicial.http.requisitar.

A coordenação usa o cache compartilhado (Redis), então vale entre todos os processos: os do
servidor web e os do worker. O intervalo (MNI_INTERVALO, em segundos) conta do fim de uma
requisição ao início da próxima ao mesmo tribunal.

Não aninhe vez_do_tribunal para o mesmo tribunal: a trava não é reentrante.

PRIORIDADE DA TELA (judicial/docs/0004): o que roda em segundo plano (bloco segundo_plano(), ex.: a fila
de sincronização) não pega a vez enquanto houver uma tela esperando pelo mesmo tribunal. A tela que
espera deixa uma marca no cache, renovada a cada tentativa; o segundo plano só disputa a trava sem ela.
Uma requisição de segundo plano já em andamento não é interrompida: a tela espera, no máximo, por ela.
"""

import contextvars
import logging
import secrets
from contextlib import contextmanager
from time import monotonic, sleep, time as agora
from urllib.parse import urlsplit

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger('judicial.mni')

TRAVA_TTL = 5 * 60  # segundos: se o processo morrer no meio da requisição, a trava expira sozinha
PASSO = 0.2  # segundos entre as tentativas de pegar a trava
ESPERA_TELA = 20  # telas: o gunicorn encerra a requisição em 30 s
ESPERA_SEGUNDO_PLANO = 30 * 60  # segundo plano: cede a vez às telas pelo tempo que for preciso, até este limite
MARCA_TELA_TTL = 2  # segundos: a marca some logo depois que a última tela deixa de esperar

_espera_maxima = contextvars.ContextVar('espera_maxima', default=ESPERA_TELA)
_em_segundo_plano = contextvars.ContextVar('em_segundo_plano', default=False)


class TribunalOcupado(Exception):
    """A vez de falar com o tribunal não chegou dentro da espera máxima."""


def chave_tribunal(url):
    """Os hosts de um mesmo tribunal contam juntos (eproc1g-ws.tjto.jus.br e eproc2g.hmlg.tjto.jus.br → tjto.jus.br)."""
    host = (urlsplit(url).hostname or '').lower()
    return '.'.join(host.split('.')[-3:])


@contextmanager
def paciencia(segundos):
    """Espera máxima pela vez do tribunal dentro do bloco (ex.: tarefas em segundo plano podem esperar mais)."""
    marca = _espera_maxima.set(segundos)
    try:
        yield
    finally:
        _espera_maxima.reset(marca)


@contextmanager
def segundo_plano(segundos=ESPERA_SEGUNDO_PLANO):
    """Requisições de segundo plano dentro do bloco: cedem a vez às telas e podem esperar mais."""
    marca_plano = _em_segundo_plano.set(True)
    marca_espera = _espera_maxima.set(segundos)
    try:
        yield
    finally:
        _espera_maxima.reset(marca_espera)
        _em_segundo_plano.reset(marca_plano)


@contextmanager
def vez_do_tribunal(url):
    """Executa o bloco com exclusividade sobre o tribunal da URL, respeitando o intervalo mínimo."""
    tribunal = chave_tribunal(url)
    trava, ultima = f'mni:trava:{tribunal}', f'mni:ultima:{tribunal}'
    tela_esperando = f'mni:tela_esperando:{tribunal}'
    token = secrets.token_hex(8)
    espera_maxima = _espera_maxima.get()
    em_segundo_plano = _em_segundo_plano.get()
    limite = monotonic() + espera_maxima
    while True:
        if em_segundo_plano:
            if cache.get(tela_esperando) is None and cache.add(trava, token, TRAVA_TTL):
                break  # sem tela esperando: o segundo plano disputa a vez normalmente
        elif cache.add(trava, token, TRAVA_TTL):
            break
        else:
            cache.set(tela_esperando, True, MARCA_TELA_TTL)  # tela na espera: o segundo plano cede
        if monotonic() >= limite:
            logger.warning('Tribunal %s ocupado: vez não chegou em %s s', tribunal, espera_maxima)
            raise TribunalOcupado('O tribunal está atendendo outras consultas do EloJudicial. Tente novamente em instantes.')
        sleep(PASSO)
    intervalo = settings.MNI_INTERVALO
    try:
        anterior = cache.get(ultima)
        if anterior is not None and (espera := anterior + intervalo - agora()) > 0:
            sleep(espera)
        yield
    finally:
        cache.set(ultima, agora(), max(intervalo, 1) * 10)
        if cache.get(trava) == token:  # não apaga a trava de outro processo se a nossa expirou
            cache.delete(trava)
