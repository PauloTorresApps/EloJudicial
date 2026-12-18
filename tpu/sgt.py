"""Cliente do webservice público do SGT, o Sistema de Gestão de Tabelas Processuais Unificadas do CNJ (tpu/docs/0001).

Endereço atual: https://sgt.cloud.cnj.jus.br/api/v1/soap (a documentação oficial ainda cita
www.cnj.jus.br/sgt/sgt_ws.php, que está depreciado). SOAP no estilo RPC, público, sem login.

As requisições passam por judicial.http.requisitar: uma por vez e espaçadas, como as dos tribunais, porque
uma rajada pode levar ao bloqueio do IP. Por isso a sincronização usa as consultas que trazem uma tabela inteira
(pesquisarItemPublicoWS com "%") e a ficha de cada item é pedida só quando alguém precisa dela.
"""

import html
import http.client
import logging
import re
import urllib.error
from dataclasses import dataclass, field
from datetime import date, datetime
from xml.sax.saxutils import escape

from defusedxml import ElementTree

from judicial import http as saida
from judicial.limitador import TribunalOcupado

logger = logging.getLogger('tpu.sgt')

ENDERECO = 'https://sgt.cloud.cnj.jus.br/api/v1/soap'
NAMESPACE = 'https://sgt.cloud.cnj.jus.br/api/v1/soap'
TIMEOUT = 120  # segundos: a tabela de assuntos tem cerca de 6 MB
TAMANHO_MAXIMO = 64 * 1024 * 1024

# Campos da ficha que viram colunas; o resto fica no JSON da ficha.
CAMPOS_DA_FICHA = {'situacao': 'situacao', 'dispositivo_legal': 'dispositivo_legal', 'artigo': 'artigo',
                   'movimento': 'texto'}


class ErroSGT(Exception):
    """Falha ao consultar o SGT ou resposta que não dá para interpretar."""


@dataclass
class ItemSGT:
    codigo: int
    codigo_pai: int | None
    nome: str
    glossario: str = ''


@dataclass
class ComplementoSGT:
    seq_complemento: int
    seq_tipo_complemento: int | None
    descricao: str
    observacao: str = ''
    valores: list = field(default_factory=list)  # [[código, descrição]]
    movimentos: list = field(default_factory=list)  # fichas dos movimentos que usam o complemento (dicts)


# --- operações ---------------------------------------------------------------------------------------

def data_ultima_versao() -> date:
    """Data da última versão da TPU publicada pelo CNJ (getDataUltimaVersao)."""
    corpo = _filhos(_chamar('getDataUltimaVersao', ''))
    texto = (corpo.get('return') or '').strip()
    try:
        return datetime.strptime(texto, '%d/%m/%Y').date()
    except ValueError:
        raise ErroSGT(f'Data da última versão em formato inesperado: {texto!r}') from None


def tabela_inteira(tabela) -> list[ItemSGT]:
    """Todos os itens de uma tabela ('A', 'C' ou 'M'), numa requisição: busca pelo nome com "%".

    Traz código, pai, nome e glossário; a situação e a base legal só vêm na ficha (ficha()).
    """
    raiz = _chamar('pesquisarItemPublicoWS', _parametros(tipoTabela=tabela, tipoPesquisa='N', valorPesquisa='%'))
    itens = []
    for elemento in _todos(raiz, 'Item'):
        dados = _filhos(elemento)
        try:
            codigo = int(dados['cod_item'])
        except (KeyError, ValueError):
            continue
        pai = (dados.get('cod_item_pai') or '').strip()
        itens.append(ItemSGT(codigo=codigo, codigo_pai=int(pai) if pai.isdigit() and int(pai) else None,
                             nome=' '.join((dados.get('nome') or '').split()),
                             glossario=texto_do_glossario(dados.get('dscGlossario'))))
    return itens


def ficha(tabela, codigo) -> dict:
    """A ficha completa de um item (getArrayDetalhesItemPublicoWS): {campo: valor}; vazia se o CNJ não a tiver."""
    raiz = _chamar('getArrayDetalhesItemPublicoWS', _parametros(seqItem=codigo, tipoItem=tabela))
    dados = {}
    for item in _todos(raiz, 'item'):
        filhos = _filhos(item)
        if 'key' in filhos:
            dados[filhos['key']] = filhos.get('value') or ''
    return dados


def complementos() -> list[ComplementoSGT]:
    """Todos os complementos tabelados de movimento, numa requisição (getComplementoMovimentoWS sem código)."""
    raiz = _chamar('getComplementoMovimentoWS', '<codMovimento></codMovimento>')
    resultado = []
    for elemento in _todos(raiz, 'ComplementoMovimento'):
        dados = {_local(f.tag): f for f in elemento}
        try:
            seq = int(_texto(dados.get('seqComplemento')))
        except ValueError:
            continue
        tipo = _texto(dados.get('seqTipoComplemento'))
        valores = []
        for struct in _todos(dados['arrayValoresTabelados'], 'Struct') if 'arrayValoresTabelados' in dados else []:
            v = _filhos(struct)
            if (v.get('seqComplementoTabelado') or '').isdigit():
                valores.append([int(v['seqComplementoTabelado']), (v.get('dscComplementoTabelado') or '').strip()])
        movimentos = ([_filhos(s) for s in _todos(dados['arrayMovimentosVinculados'], 'Struct')]
                      if 'arrayMovimentosVinculados' in dados else [])
        resultado.append(ComplementoSGT(
            seq_complemento=seq, seq_tipo_complemento=int(tipo) if tipo.isdigit() else None,
            descricao=_texto(dados.get('dscComplemento')), observacao=_texto(dados.get('dscObservacao')),
            valores=valores, movimentos=[m for m in movimentos if (m.get('cod_item') or '').isdigit()],
        ))
    return resultado


def colunas_da_ficha(dados) -> dict:
    """Da ficha do SGT, os valores das colunas do Item (situação, dispositivo legal, artigo, texto) e o glossário."""
    colunas = {coluna: ' '.join((dados.get(campo) or '').split()) for campo, coluna in CAMPOS_DA_FICHA.items()}
    colunas['situacao'] = colunas['situacao'][:1]
    glossario = texto_do_glossario(dados.get('dscGlossario') or dados.get('glossario'))
    if glossario:
        colunas['glossario'] = glossario
    return colunas


# --- glossário ---------------------------------------------------------------------------------------

_QUEBRAS = re.compile(r'<\s*(?:br\s*/?|/p|/li|/div)\s*>', re.I)
_TAGS = re.compile(r'<[^>]+>')


def texto_do_glossario(valor) -> str:
    """O glossário vem em HTML com os acentos como entidades (&ccedil;): vira texto simples, com os parágrafos."""
    if not valor:
        return ''
    texto = html.unescape(_TAGS.sub('', _QUEBRAS.sub('\n', html.unescape(valor))))
    linhas = (' '.join(linha.split()) for linha in texto.replace('\xa0', ' ').splitlines())
    return '\n'.join(linha for linha in linhas if linha)


# --- transporte e XML ----------------------------------------------------------------------------------

def _parametros(**valores):
    return ''.join(f'<{nome}>{escape(str(valor))}</{nome}>' for nome, valor in valores.items())


def _chamar(operacao, parametros):
    envelope = ('<?xml version="1.0" encoding="UTF-8"?>'
                '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
                f'xmlns:sgt="{NAMESPACE}"><soapenv:Body><sgt:{operacao}>{parametros}</sgt:{operacao}>'
                '</soapenv:Body></soapenv:Envelope>').encode('utf-8')
    cabecalhos = {'Content-Type': 'text/xml; charset=utf-8', 'SOAPAction': f'"{NAMESPACE}#{operacao}"'}
    try:
        resposta = saida.requisitar(ENDERECO, dados=envelope, cabecalhos=cabecalhos, timeout=TIMEOUT,
                                    limite=TAMANHO_MAXIMO)
    except TribunalOcupado as exc:
        raise ErroSGT('O CNJ está atendendo outra consulta do EloJudicial. Tente novamente em instantes.') from exc
    except TimeoutError as exc:
        raise ErroSGT('O CNJ demorou demais para responder. Tente novamente mais tarde.') from exc
    except (urllib.error.URLError, OSError, http.client.HTTPException) as exc:
        logger.warning('SGT %s: falha de conexão: %s', operacao, exc)
        raise ErroSGT('Não foi possível conectar ao SGT do CNJ. Tente novamente mais tarde.') from exc
    if len(resposta.conteudo) > TAMANHO_MAXIMO:
        raise ErroSGT('A resposta do SGT excedeu o tamanho máximo permitido.')
    try:
        raiz = ElementTree.fromstring(resposta.conteudo)
    except ElementTree.ParseError as exc:
        raise ErroSGT(f'Resposta do SGT ilegível (HTTP {resposta.status}).') from exc
    if (falha := next(_todos(raiz, 'Fault'), None)) is not None:
        mensagem = _filhos(falha).get('faultstring') or 'erro sem descrição'
        raise ErroSGT(f'O SGT recusou a consulta: {mensagem}')
    if resposta.status >= 400:
        raise ErroSGT(f'O SGT respondeu com erro (HTTP {resposta.status}).')
    corpo = next((e for e in raiz.iter() if _local(e.tag) == f'{operacao}Response'), None)
    if corpo is None:
        raise ErroSGT(f'Resposta do SGT sem {operacao}Response.')
    return corpo


def _local(tag):
    return tag.rsplit('}', 1)[-1]


def _todos(raiz, nome):
    return (e for e in raiz.iter() if _local(e.tag) == nome)


def _texto(elemento):
    return (elemento.text or '').strip() if elemento is not None else ''


def _filhos(elemento):
    """{nome local do filho: texto} dos filhos diretos."""
    return {_local(f.tag): (f.text or '') for f in elemento}
