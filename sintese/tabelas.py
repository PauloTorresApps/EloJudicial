"""Tabelas de domínio do módulo (sintese/dados/*.toml), lidas com o tomllib da biblioteca padrão.

A estrutura fica no código, o conteúdo nos arquivos; o conteúdo foi validado no checkpoint C3 do plano
(regra R3) em 2026-12-05.
"""

import functools
import re
import tomllib
from datetime import datetime
from pathlib import Path

from django.utils import timezone

DADOS = Path(__file__).resolve().parent / 'dados'


@functools.cache
def _ler(nome):
    with open(DADOS / f'{nome}.toml', 'rb') as f:
        return tomllib.load(f)


@functools.cache
def _naturezas():
    """{descrição normalizada: (natureza, nível do alerta)}."""
    return {
        _normalizar(descricao): (natureza, dados['nivel'])
        for natureza, dados in _ler('tipos_decisorios')['naturezas'].items()
        for descricao in dados['descricoes']
    }


def _normalizar(texto):
    return (texto or '').strip().upper()


def complemento_omitido(complemento):
    """O complemento do evento fica fora do índice (nomes de servidores e magistrados; sintese/dados/indice.toml)."""
    return complemento.startswith(tuple(_ler('indice')['complementos_omitidos']))


def tipo_formal(descricao):
    """O documento é formal: não vai à LLM, só entra no índice (sintese/dados/tipos_formais.toml)."""
    return _normalizar(descricao) in {_normalizar(d) for d in _ler('tipos_formais')['descricoes']}


def natureza_bloqueante(natureza):
    """Documento desta natureza sem análise impede a síntese (sintese/dados/naturezas_bloqueantes.toml)."""
    return bool(natureza) and natureza in _ler('naturezas_bloqueantes')['naturezas']


def natureza_do_documento(descricao):
    """('sentenca' | 'acordao' | 'decisao', nível do alerta) ou ('', '') se o tipo não é decisório."""
    return _naturezas().get(_normalizar(descricao), ('', ''))


# --- vinculação e vigência (S5) -------------------------------------------------------------------

def regras_vinculo():
    """A tabela inteira (sintese/dados/regras_vinculo.toml); as camadas ficam em sintese.vinculos."""
    return _ler('regras_vinculo')


@functools.cache
def _padroes_estruturais():
    estrutural = regras_vinculo()['estrutural']
    return re.compile(estrutural['padrao_trecho']), re.compile(estrutural['padrao_evento'])


def eventos_referidos(complementos):
    """Os números dos eventos citados nos complementos ("Refer. aos Eventos: 75 e 77"), em ordem e sem repetir."""
    trecho, evento = _padroes_estruturais()
    numeros = []
    for complemento in complementos:
        for achado in trecho.finditer(complemento or ''):
            numeros.extend(int(n) for n in evento.findall(achado.group(0)) if int(n) not in numeros)
    return numeros


_MARCACAO = re.compile(r'^\s*(?:Local\s*(?P<local>.*?)\s*-\s+)?(?P<data>\d{2}/\d{2}/\d{4})\s+(?P<hora>\d{2}:\d{2})(?:[.\s].*)?$')


def marcacao(complementos):
    """(data e hora, local) marcados nos complementos de uma movimentação do eproc ("Local Sala de Audiências -
    05/08/2026 15:00" ou só "18/07/2024 13:00"), ou (None, ''). Só isso: "Movimentado por" (nome do servidor)
    não é lido (sintese/docs/0036)."""
    for complemento in complementos:
        if achado := _MARCACAO.match(complemento or ''):
            quando = datetime.strptime(f'{achado["data"]} {achado["hora"]}', '%d/%m/%Y %H:%M')
            return timezone.make_aware(quando), (achado['local'] or '')[:255]
    return None, ''


def vigencia():
    """A regra da vigência das decisões e da situação do processo (sintese/dados/vigencia.toml)."""
    return _ler('vigencia')


@functools.cache
def efeitos_dos_movimentos():
    """{'decisao': {código TPU: efeito}, 'processo': {código TPU: situação}}, pelo código exato."""
    tabela = vigencia()
    return {secao: {item['codigo']: efeito for efeito, itens in tabela[secao].items() for item in itens}
            for secao in ('decisao', 'processo')}


# --- TPU e fases (S6) -----------------------------------------------------------------------------

TPU = DADOS / 'tpu'


@functools.cache
def _arvore(tabela):
    """{código: código do pai} da TPU (sintese/dados/tpu/<tabela>.tsv, gerado por manage.py gerar_tpu)."""
    pais = {}
    with open(TPU / f'{tabela}.tsv', encoding='utf-8') as f:
        for linha in f:
            if linha.startswith('#') or not linha.strip():
                continue
            codigo, pai, *_ = linha.rstrip('\n').split('\t')
            pais[int(codigo)] = int(pai) if pai else None
    return pais


@functools.cache
def nomes_tpu(tabela):
    """{código: nome} da TPU (a quarta coluna de sintese/dados/tpu/<tabela>.tsv)."""
    nomes = {}
    with open(TPU / f'{tabela}.tsv', encoding='utf-8') as f:
        for linha in f:
            if linha.startswith('#') or not linha.strip():
                continue
            codigo, _, _, nome, *_ = linha.rstrip('\n').split('\t') + ['']
            nomes[int(codigo)] = nome
    return nomes


def ancestrais(tabela, codigo):
    """O código e os seus ancestrais na TPU, do próprio à raiz; [] se o código não existir."""
    pais = _arvore(tabela)
    cadeia = []
    while codigo is not None and codigo in pais and codigo not in cadeia:
        cadeia.append(codigo)
        codigo = pais[codigo]
    return cadeia


def tpu_fases():
    """A tabela de fases (sintese/dados/tpu_fases.toml)."""
    return _ler('tpu_fases')


def verificacao():
    """A tabela da verificação (sintese/dados/verificacao.toml)."""
    return _ler('verificacao')


def olhadinha():
    """Textos e listas do quadro da Olhadinha (sintese/dados/olhadinha.toml)."""
    return _ler('olhadinha')


def glossario():
    """Rótulos simples e termos explicados da Olhadinha (sintese/dados/glossario.toml)."""
    return _ler('glossario')
