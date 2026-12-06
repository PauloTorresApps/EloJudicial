"""Tabelas de domínio do módulo (sintese/dados/*.toml), lidas com o tomllib da biblioteca padrão.

A estrutura fica no código, o conteúdo nos arquivos; o conteúdo foi validado no checkpoint C3 do plano
(regra R3) em 2026-12-05.
"""

import functools
import tomllib
from pathlib import Path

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
