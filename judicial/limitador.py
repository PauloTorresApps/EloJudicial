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

RITMO ADAPTATIVO (judicial/docs/0006): o TJTO bloqueia por IP quem abusa, e pelo mesmo IP podem sair consultas
que este limitador não vê. Cada sinal de sobrecarga do tribunal (timeout, falha de conexão, HTTP 429/502/503/504)
dobra o intervalo entre as requisições a ele, até MNI_INTERVALO_MAXIMO (ou o Retry-After, se maior). A cada
SUCESSOS_PARA_ACELERAR respostas normais seguidas, o intervalo cai 25%, até voltar a MNI_INTERVALO. Com o ritmo
reduzido, a tela que teria de esperar além da sua paciência recebe TribunalOcupado em vez de ficar presa.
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
RENOVAR_TRAVA = 60  # segundos: na espera do intervalo com a trava tomada, renova a trava a cada trecho deste tamanho
PASSO = 0.2  # segundos entre as tentativas de pegar a trava
ESPERA_TELA = 20  # telas: a espera + a requisição (até 60 s) ficam abaixo dos 120 s do nginx (judicial/docs/0028)
ESPERA_SEGUNDO_PLANO = 30 * 60  # segundo plano: cede a vez às telas pelo tempo que for preciso, até este limite
MARCA_TELA_TTL = 2  # segundos: a marca some logo depois que a última tela deixa de esperar
SUCESSOS_PARA_ACELERAR = 5  # respostas normais seguidas para reduzir o intervalo reduzido em 25%
FATOR_RECUPERACAO = 0.75
INTERVALO_APOS_SINAL = 4  # segundos: intervalo mínimo depois de um sinal de sobrecarga
RETRY_AFTER_MAXIMO = 60 * 60  # segundos: teto para o Retry-After pedido pelo tribunal
RITMO_TTL = 6 * 60 * 60  # segundos: sem requisições nesse tempo, o ritmo volta ao normal

_espera_maxima = contextvars.ContextVar('espera_maxima', default=ESPERA_TELA)
_em_segundo_plano = contextvars.ContextVar('em_segundo_plano', default=False)


class TribunalOcupado(Exception):
    """A vez de falar com o tribunal não chegou dentro da espera máxima."""


OCUPADO = 'O tribunal está atendendo outras consultas do EloJudicial. Tente novamente em instantes.'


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
    de_segundo_plano = _em_segundo_plano.get()
    limite = monotonic() + espera_maxima
    while True:
        if de_segundo_plano:
            if cache.get(tela_esperando) is None and cache.add(trava, token, TRAVA_TTL):
                break  # sem tela esperando: o segundo plano disputa a vez normalmente
        elif cache.add(trava, token, TRAVA_TTL):
            break
        else:
            cache.set(tela_esperando, True, MARCA_TELA_TTL)  # tela na espera: o segundo plano cede
        if monotonic() >= limite:
            logger.warning('Tribunal %s ocupado: vez não chegou em %s s', tribunal, espera_maxima)
            raise TribunalOcupado(OCUPADO)
        sleep(PASSO)
    intervalo = intervalo_atual(tribunal)
    requisitou = False
    try:
        anterior = cache.get(ultima)
        if anterior is not None and (espera := anterior + intervalo - agora()) > 0:
            if monotonic() + espera > limite:
                # Quem não pode esperar tanto (a tela, sobretudo com o ritmo reduzido, docs/0006) não fica preso na trava.
                logger.warning('Tribunal %s: próxima requisição só em %.0f s, além da espera de %s s',
                               tribunal, espera, espera_maxima)
                if intervalo > settings.MNI_INTERVALO:
                    raise TribunalOcupado('O tribunal deu sinais de sobrecarga, e o EloJudicial reduziu o ritmo das '
                                          'consultas a ele. Tente novamente em instantes.')
                raise TribunalOcupado(OCUPADO)
            _esperar_com_a_trava(tribunal, trava, token, espera)
        requisitou = True
        yield
    finally:
        if requisitou:
            # Relê o intervalo: a resposta pode tê-lo aumentado (sobrecarga, Retry-After), e a marca precisa durar
            # mais que ele, senão some antes da hora e a próxima requisição sai sem esperar.
            cache.set(ultima, agora(), max(intervalo, intervalo_atual(tribunal), 1) * 10)
        if cache.get(trava) == token:  # não apaga a trava de outro processo se a nossa expirou
            cache.delete(trava)


def _esperar_com_a_trava(tribunal, trava, token, espera):
    """Dorme a espera do intervalo sem largar a trava: o intervalo (até MNI_INTERVALO_MAXIMO, ou o Retry-After, até
    RETRY_AFTER_MAXIMO) pode passar de TRAVA_TTL, e a trava expirada deixaria outro processo entrar e requisitar junto.
    Por isso a espera vai em trechos, renovando a trava antes de cada um (judicial/docs/0023)."""
    while espera > 0:
        if cache.get(trava) != token:  # expirou apesar da renovação (ex.: Redis reiniciado): não requisita junto
            logger.warning('Tribunal %s: a trava expirou durante a espera do intervalo', tribunal)
            raise TribunalOcupado(OCUPADO)
        cache.touch(trava, TRAVA_TTL)
        trecho = min(espera, RENOVAR_TRAVA)
        sleep(trecho)
        espera -= trecho
    cache.touch(trava, TRAVA_TTL)  # a requisição começa com a validade inteira da trava


# --- ritmo adaptativo (judicial/docs/0006) --------------------------------------------------------------

def em_segundo_plano():
    """Se o código em execução está num bloco segundo_plano() (ex.: para o log das requisições)."""
    return _em_segundo_plano.get()


def _chave_ritmo(tribunal):
    return f'mni:ritmo:{tribunal}'


def intervalo_atual(tribunal):
    """Intervalo (segundos) entre as requisições ao tribunal: MNI_INTERVALO, ou mais se ele deu sinais de sobrecarga."""
    if not settings.MNI_RITMO_ADAPTATIVO:
        return settings.MNI_INTERVALO
    return _intervalo(cache.get(_chave_ritmo(tribunal)))


def _intervalo(reduzido):
    """O intervalo efetivo dado o ritmo guardado no Redis (None: ritmo normal)."""
    return max(settings.MNI_INTERVALO, reduzido) if reduzido is not None else settings.MNI_INTERVALO


def registrar_resposta(url, sobrecarga='', pedido=None):
    """Ajusta o ritmo do tribunal pela resposta, chamado por judicial.http dentro da vez do tribunal (uma requisição
    por vez, então sem disputa no ajuste).

    sobrecarga: o sinal recebido (ex.: 'HTTP 503'), que dobra o intervalo; vazio, a resposta foi normal e, com o ritmo
    reduzido, conta para a volta gradual. pedido: Retry-After, em segundos.
    """
    if not settings.MNI_RITMO_ADAPTATIVO:
        return
    tribunal = chave_tribunal(url)
    ritmo, sucessos = _chave_ritmo(tribunal), f'mni:ritmo:sucessos:{tribunal}'
    base = settings.MNI_INTERVALO
    reduzido = cache.get(ritmo)
    atual = _intervalo(reduzido)
    if sobrecarga:
        novo = min(max(atual * 2, INTERVALO_APOS_SINAL), settings.MNI_INTERVALO_MAXIMO)
        if pedido:
            novo = max(novo, min(pedido, RETRY_AFTER_MAXIMO))
        cache.set(ritmo, novo, RITMO_TTL)
        cache.delete(sucessos)
        logger.warning('Tribunal %s: %s; intervalo entre requisições de %.0f s para %.0f s.', tribunal, sobrecarga, atual, novo)
        return
    if reduzido is None:
        return  # ritmo normal
    seguidos = (cache.get(sucessos) or 0) + 1
    if seguidos < SUCESSOS_PARA_ACELERAR:
        cache.set(sucessos, seguidos, RITMO_TTL)
        return
    cache.delete(sucessos)
    novo = atual * FATOR_RECUPERACAO
    if novo <= base:
        cache.delete(ritmo)
        logger.info('Tribunal %s: ritmo normal de novo (%.0f s entre requisições).', tribunal, base)
    else:
        cache.set(ritmo, novo, RITMO_TTL)
        logger.info('Tribunal %s: intervalo entre requisições de %.0f s para %.0f s.', tribunal, atual, novo)
