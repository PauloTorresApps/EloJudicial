"""Única saída HTTP do EloJudicial para os tribunais (SOAP do MNI e download do WSDL) e para o CNJ (SGT, a TPU;
tpu/docs/0001).

Toda requisição passa pelo limitador (judicial/limitador.py): uma por vez por tribunal, com
intervalo mínimo, porque rajadas de requisições podem levar ao bloqueio do IP. Nenhum outro
módulo fala com os tribunais nem com o CNJ. A única outra saída HTTP é openrouter/cliente.py, só para o OpenRouter
(judicial/tests/test_limitador.py verifica que ninguém mais chama urllib.request.urlopen).
"""

import http.client
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass
from time import monotonic
from urllib.parse import urlsplit

from .limitador import em_segundo_plano, registrar_resposta, vez_do_tribunal

# Uma linha por requisição ao tribunal (host, operação, origem, status, tempo, tamanho), nunca o corpo nem a
# senha. Logger próprio para poder ser filtrado ou silenciado (ELOJUDICIAL_LOG_NIVEL / LOGGING).
logger = logging.getLogger('judicial.requisicoes')

USER_AGENT = 'EloJudicial/1.0 (+integracao MNI)'
SINAIS_DE_SOBRECARGA = {429, 502, 503, 504}


@dataclass
class Resposta:
    conteudo: bytes  # até limite + 1 bytes: quem chama compara com o limite
    tipo: str = ''  # Content-Type
    status: int = 200


def requisitar(url, *, timeout, limite, dados=None, cabecalhos=None) -> Resposta:
    """GET (ou POST, com `dados`) na vez do tribunal, lendo no máximo limite + 1 bytes.

    Erro HTTP volta como Resposta com o status (o SOAP Fault vem com HTTP 500 e corpo XML).
    As demais falhas são propagadas: limitador.TribunalOcupado, TimeoutError, URLError, OSError,
    http.client.HTTPException (ex.: IncompleteRead, quando o tribunal fecha a conexão no meio da resposta).

    Timeout, falha de conexão e HTTP 429/502/503/504 são sinais de sobrecarga: o limitador reduz o ritmo das
    requisições ao tribunal (judicial/docs/0006). As demais respostas, inclusive o SOAP Fault, contam como normais.
    """
    requisicao = urllib.request.Request(url, data=dados, headers={'User-Agent': USER_AGENT, **(cabecalhos or {})})
    operacao = (cabecalhos or {}).get('SOAPAction', '').strip('"').rsplit('/', 1)[-1] or ('GET' if dados is None else 'POST')
    origem = 'segundo plano' if em_segundo_plano() else 'tela'
    host = urlsplit(url).hostname
    with vez_do_tribunal(url):
        inicio = monotonic()
        pedido = None
        try:
            with urllib.request.urlopen(requisicao, timeout=timeout) as resposta:
                resultado = Resposta(resposta.read(limite + 1), _tipo(resposta), getattr(resposta, 'status', 200))
        except urllib.error.HTTPError as exc:
            resultado = Resposta(exc.read(limite + 1), _tipo(exc), exc.code)
            pedido = _retry_after(exc)
        except (OSError, http.client.HTTPException) as exc:
            # timeout, URLError, conexão recusada ou reiniciada; resposta cortada no meio (IncompleteRead) ou malformada
            logger.info('%s %s [%s]: falha (%s) em %.1f s', host, operacao, origem, exc.__class__.__name__,
                        monotonic() - inicio)
            registrar_resposta(url, f'falha de conexão ({exc.__class__.__name__})')
            raise
        logger.info('%s %s [%s]: HTTP %s em %.1f s, %d bytes', host, operacao, origem, resultado.status,
                    monotonic() - inicio, len(resultado.conteudo))
        sobrecarga = resultado.status in SINAIS_DE_SOBRECARGA
        registrar_resposta(url, f'HTTP {resultado.status}' if sobrecarga else '', pedido=pedido if sobrecarga else None)
        return resultado


def _tipo(resposta):
    cabecalhos = getattr(resposta, 'headers', None)
    return cabecalhos.get('Content-Type', '') if cabecalhos else ''


def _retry_after(exc):
    """Retry-After em segundos (a forma com data não é usada pelos tribunais; ignorada)."""
    valor = (getattr(exc, 'headers', None) or {}).get('Retry-After', '')
    return int(valor) if str(valor).strip().isdigit() else None
