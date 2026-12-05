"""Cliente HTTP da API do OpenRouter (https://openrouter.ai/api/v1): única saída do EloJudicial para lá.

Só transporte: monta a requisição, autentica com a chave da variável de ambiente e devolve o JSON. As
regras (perfis, modelos liberados, registro das gerações) ficam em openrouter/servico.py e
openrouter/catalogo.py.

O log tem uma linha por requisição (método, caminho, status, tempo), nunca o corpo: os prompts podem
levar dados de processos. A chave nunca é registrada.
"""

import json
import logging
import urllib.error
import urllib.request
from decimal import Decimal, InvalidOperation
from time import monotonic
from urllib.parse import quote, urlencode

from django.conf import settings

logger = logging.getLogger('openrouter.requisicoes')

USER_AGENT = 'EloJudicial/1.0 (+integracao OpenRouter)'
LIMITE_RESPOSTA = 50 * 1024 * 1024  # o catálogo completo de modelos tem alguns MB


class ErroOpenRouter(Exception):
    """Falha ao falar com o OpenRouter. `status` é o HTTP (None em falha de conexão)."""

    def __init__(self, mensagem, status=None):
        super().__init__(mensagem)
        self.status = status

    def __str__(self):
        return f'{self.args[0]} (HTTP {self.status})' if self.status else self.args[0]


class ChaveAusente(ErroOpenRouter):
    def __init__(self, variavel='OPENROUTER_API_KEY'):
        super().__init__(f'Chave do OpenRouter não configurada (variável de ambiente {variavel}).')


# --- Modelos e provedores ------------------------------------------------------------------------

def listar_modelos(**filtros):
    """GET /models: catálogo de modelos (preços por token em USD, contexto, modalidades, parâmetros)."""
    return _requisitar('GET', '/models', parametros=filtros)['data']


def listar_modelos_de_embeddings():
    """GET /embeddings/models: modelos que geram embeddings (não aparecem no /models)."""
    return _requisitar('GET', '/embeddings/models')['data']


def endpoints_do_modelo(identificador):
    """GET /models/{autor}/{slug}/endpoints: provedores que servem o modelo, com preço, contexto e uptime."""
    return _requisitar('GET', f'/models/{quote(identificador, safe="/:")}/endpoints')['data']


def listar_provedores():
    """GET /providers: provedores do OpenRouter, com as políticas de dados."""
    return _requisitar('GET', '/providers')['data']


# --- Conta ---------------------------------------------------------------------------------------

def chave_atual():
    """GET /key: limite, uso (total, diário, semanal, mensal) e rótulo mascarado da chave em uso."""
    return _requisitar('GET', '/key')['data']


def creditos():
    """GET /credits: créditos comprados e usados. Exige a chave de gestão (OPENROUTER_CHAVE_GESTAO)."""
    if not settings.OPENROUTER_CHAVE_GESTAO:
        raise ChaveAusente('OPENROUTER_CHAVE_GESTAO')
    return _requisitar('GET', '/credits', chave=settings.OPENROUTER_CHAVE_GESTAO)['data']


def geracao(id_geracao):
    """GET /generation: provedor, tokens nativos, custo e latência de uma geração já concluída."""
    return _requisitar('GET', '/generation', parametros={'id': id_geracao})['data']


# --- Inferência ----------------------------------------------------------------------------------

def completar_chat(corpo, *, timeout=None):
    """POST /chat/completions com o corpo já montado (formato da OpenAI, com as extensões do OpenRouter)."""
    return _requisitar('POST', '/chat/completions', corpo=corpo, timeout=timeout)


def gerar_embeddings(modelo, entrada, **parametros):
    """POST /embeddings: vetores do texto (ou lista de textos) `entrada`."""
    return _requisitar('POST', '/embeddings', corpo={'model': modelo, 'input': entrada, **parametros})


# --- Transporte ----------------------------------------------------------------------------------

def _requisitar(metodo, caminho, *, corpo=None, parametros=None, chave=None, timeout=None):
    chave = chave or settings.OPENROUTER_API_KEY
    if not chave:
        raise ChaveAusente()
    url = settings.OPENROUTER_URL.rstrip('/') + caminho
    if parametros:
        url += '?' + urlencode(parametros)
    cabecalhos = {
        'Authorization': f'Bearer {chave}',
        'Accept': 'application/json',
        'User-Agent': USER_AGENT,
        # Identificação do aplicativo no OpenRouter (estatísticas e ranking de apps).
        'X-Title': settings.OPENROUTER_TITULO,
    }
    if settings.OPENROUTER_SITE_URL:
        cabecalhos['HTTP-Referer'] = settings.OPENROUTER_SITE_URL
    dados = None
    if corpo is not None:
        dados = json.dumps(corpo).encode('utf-8')
        cabecalhos['Content-Type'] = 'application/json'
    requisicao = urllib.request.Request(url, data=dados, headers=cabecalhos, method=metodo)

    inicio = monotonic()
    try:
        with urllib.request.urlopen(requisicao, timeout=timeout or settings.OPENROUTER_TIMEOUT) as resposta:
            status, conteudo = getattr(resposta, 'status', 200), resposta.read(LIMITE_RESPOSTA + 1)
    except urllib.error.HTTPError as exc:
        status, conteudo = exc.code, exc.read(LIMITE_RESPOSTA + 1)
    except OSError as exc:  # timeout, DNS, conexão recusada
        logger.info('%s %s: falha (%s) em %.1f s', metodo, caminho, exc.__class__.__name__, monotonic() - inicio)
        raise ErroOpenRouter(f'Falha de conexão com o OpenRouter ({exc.__class__.__name__}).') from exc
    logger.info('%s %s: HTTP %s em %.1f s, %d bytes', metodo, caminho, status, monotonic() - inicio, len(conteudo))

    if len(conteudo) > LIMITE_RESPOSTA:
        raise ErroOpenRouter('Resposta do OpenRouter maior que o limite.', status)
    try:
        json_resposta = json.loads(conteudo) if conteudo else {}
    except ValueError:
        raise ErroOpenRouter('Resposta do OpenRouter não é JSON.', status) from None
    erro = json_resposta.get('error') if isinstance(json_resposta, dict) else None
    if isinstance(erro, dict):  # o erro do provedor pode vir com HTTP 200
        raise ErroOpenRouter(erro.get('message') or 'Erro do OpenRouter.', erro.get('code') or status)
    if status >= 400:
        raise ErroOpenRouter('Erro do OpenRouter.', status)
    return json_resposta


# --- Valores numéricos da API (preços e custos chegam como texto ou float) -----------------------

def decimal(valor, padrao=None):
    try:
        numero = Decimal(str(valor))
    except (InvalidOperation, TypeError, ValueError):
        return padrao
    return numero if valor is not None and numero.is_finite() else padrao


def inteiro(valor, padrao=None):
    return valor if isinstance(valor, int) and not isinstance(valor, bool) and valor >= 0 else padrao
