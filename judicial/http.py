"""Única saída HTTP do EloJudicial para os tribunais (SOAP do MNI e download do WSDL).

Toda requisição passa pelo limitador (judicial/limitador.py): uma por vez por tribunal, com
intervalo mínimo, porque rajadas de requisições podem levar ao bloqueio do IP. Nenhum outro
módulo deve chamar urllib.request.urlopen (há um teste que verifica isso).
"""

import urllib.error
import urllib.request
from dataclasses import dataclass

from .limitador import registrar_sobrecarga, registrar_sucesso, vez_do_tribunal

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
    As demais falhas são propagadas: limitador.TribunalOcupado, TimeoutError, URLError, OSError.

    Timeout, falha de conexão e HTTP 429/502/503/504 são sinais de sobrecarga: o limitador reduz o ritmo das
    requisições ao tribunal (judicial/docs/0006). As demais respostas, inclusive o SOAP Fault, contam como normais.
    """
    requisicao = urllib.request.Request(url, data=dados, headers={'User-Agent': USER_AGENT, **(cabecalhos or {})})
    with vez_do_tribunal(url):
        try:
            with urllib.request.urlopen(requisicao, timeout=timeout) as resposta:
                resultado = Resposta(resposta.read(limite + 1), _tipo(resposta), getattr(resposta, 'status', 200))
        except urllib.error.HTTPError as exc:
            resultado = Resposta(exc.read(limite + 1), _tipo(exc), exc.code)
            if exc.code in SINAIS_DE_SOBRECARGA:
                registrar_sobrecarga(url, f'HTTP {exc.code}', pedido=_retry_after(exc))
                return resultado
        except (TimeoutError, urllib.error.URLError, OSError) as exc:
            registrar_sobrecarga(url, f'falha de conexão ({exc.__class__.__name__})')
            raise
        registrar_sucesso(url)
        return resultado


def _tipo(resposta):
    cabecalhos = getattr(resposta, 'headers', None)
    return cabecalhos.get('Content-Type', '') if cabecalhos else ''


def _retry_after(exc):
    """Retry-After em segundos (a forma com data não é usada pelos tribunais; ignorada)."""
    valor = (getattr(exc, 'headers', None) or {}).get('Retry-After', '')
    return int(valor) if str(valor).strip().isdigit() else None
