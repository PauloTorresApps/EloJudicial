"""Esquemas das saídas da LLM (planos/sintese.md, S3.3; sintese/docs/0008).

Cada saída é um dataclass. `json_schema(cls)` dá o JSON Schema que vai em `response_format` (no modo
estrito: todos os campos obrigatórios, nada além deles) e `validar(cls, dados)` revalida localmente a
resposta, devolvendo a instância. Sem Pydantic e sem jsonschema (nenhuma dependência nova).

Tipos aceitos: str, int, float, bool, Literal[...] (enum fechado), list[T], T | None e dataclasses aninhados.
"""

import dataclasses
from dataclasses import dataclass
import types
import typing
from typing import Literal, Union


class SaidaInvalida(ValueError):
    """A resposta não segue o esquema; a mensagem diz onde (vai de volta ao modelo na nova tentativa)."""


_PRIMITIVOS = {str: 'string', int: 'integer', float: 'number', bool: 'boolean'}


def _opcional(tipo):
    """(T, True) para T | None; (tipo, False) para os demais."""
    origem = typing.get_origin(tipo)
    if origem in (Union, types.UnionType):
        args = [a for a in typing.get_args(tipo) if a is not type(None)]
        if len(args) == 1 and len(typing.get_args(tipo)) == 2:
            return args[0], True
        raise TypeError(f'União não suportada: {tipo}')
    return tipo, False


def _schema_do_tipo(tipo):
    tipo, opcional = _opcional(tipo)
    origem = typing.get_origin(tipo)
    if dataclasses.is_dataclass(tipo):
        schema = json_schema(tipo)
    elif origem is Literal:
        valores = list(typing.get_args(tipo))
        schema = {'type': _PRIMITIVOS[type(valores[0])], 'enum': valores}
    elif origem is list:
        (item,) = typing.get_args(tipo)
        schema = {'type': 'array', 'items': _schema_do_tipo(item)}
    elif tipo in _PRIMITIVOS:
        schema = {'type': _PRIMITIVOS[tipo]}
    else:
        raise TypeError(f'Tipo não suportado no esquema: {tipo}')
    if opcional:
        return {'anyOf': [schema, {'type': 'null'}]}
    return schema


def json_schema(cls):
    """JSON Schema estrito do dataclass (campos na ordem da declaração)."""
    dicas = typing.get_type_hints(cls, include_extras=True)
    campos = dataclasses.fields(cls)
    schema = {
        'type': 'object',
        'properties': {c.name: _schema_do_tipo(dicas[c.name]) for c in campos},
        'required': [c.name for c in campos],
        'additionalProperties': False,
    }
    if cls.__doc__ and not cls.__doc__.startswith(f'{cls.__name__}('):  # o __doc__ automático não serve
        schema['description'] = ' '.join(cls.__doc__.split())
    return schema


def response_format(cls, estrito=True):
    """O `response_format` da requisição: json_schema (saída estruturada) ou json_object (só JSON)."""
    if not estrito:
        return {'type': 'json_object'}
    return {'type': 'json_schema', 'json_schema': {'name': cls.__name__, 'strict': True, 'schema': json_schema(cls)}}


def _validar_tipo(tipo, valor, caminho):
    tipo, opcional = _opcional(tipo)
    if valor is None:
        if opcional:
            return None
        raise SaidaInvalida(f'{caminho}: valor nulo não permitido')
    origem = typing.get_origin(tipo)
    if dataclasses.is_dataclass(tipo):
        return _validar_objeto(tipo, valor, caminho)
    if origem is Literal:
        if valor not in typing.get_args(tipo):
            raise SaidaInvalida(f'{caminho}: {valor!r} não é um dos valores permitidos {list(typing.get_args(tipo))}')
        return valor
    if origem is list:
        if not isinstance(valor, list):
            raise SaidaInvalida(f'{caminho}: esperava uma lista')
        (item,) = typing.get_args(tipo)
        return [_validar_tipo(item, v, f'{caminho}[{i}]') for i, v in enumerate(valor)]
    if tipo is float and isinstance(valor, int) and not isinstance(valor, bool):
        return float(valor)
    if tipo in _PRIMITIVOS and (not isinstance(valor, tipo) or (tipo is int and isinstance(valor, bool))):
        raise SaidaInvalida(f'{caminho}: esperava {_PRIMITIVOS[tipo]}, veio {type(valor).__name__}')
    return valor


def _validar_objeto(cls, dados, caminho):
    if not isinstance(dados, dict):
        raise SaidaInvalida(f'{caminho or "raiz"}: esperava um objeto')
    dicas = typing.get_type_hints(cls, include_extras=True)
    nomes = [c.name for c in dataclasses.fields(cls)]
    if faltando := [n for n in nomes if n not in dados]:
        raise SaidaInvalida(f'{caminho or "raiz"}: faltam os campos {faltando}')
    if sobrando := sorted(set(dados) - set(nomes)):
        raise SaidaInvalida(f'{caminho or "raiz"}: campos não previstos {sobrando}')
    return cls(**{n: _validar_tipo(dicas[n], dados[n], f'{caminho}.{n}' if caminho else n) for n in nomes})


def validar(cls, dados):
    """A instância de `cls` a partir do JSON já decodificado; SaidaInvalida se não seguir o esquema."""
    return _validar_objeto(cls, dados, '')


# --- MAP: extração de uma peça (S4) ---------------------------------------------------------------
# Provisório até o 🛑 C3 (regra R3): os valores dos enums são estrutura, não tabela jurídica validada.
# Mudar um campo ou um valor é mudar a versão: as extrações antigas deixam de ser reaproveitadas.

VERSAO_EXTRACAO_PECA = 1

TipoDeAto = Literal['peticao', 'decisao', 'despacho', 'sentenca', 'acordao', 'certidao', 'termo_ou_ata',
                    'manifestacao_ministerial', 'laudo_ou_parecer', 'documento_de_prova', 'comunicacao', 'outro']
Autor = Literal['juizo', 'tribunal', 'ministerio_publico', 'defensoria', 'advocacia', 'serventia', 'policia',
                'perito', 'terceiro', 'indeterminado']
Resultado = Literal['deferido', 'indeferido', 'parcialmente_deferido', 'nao_se_aplica', 'indeterminado']
Relacao = Literal['impugna', 'aprecia', 'cumpre', 'responde', 'complementa', 'menciona']
TipoDeItem = Literal['pedido', 'determinacao', 'prazo']


@dataclass
class Trecho:
    """Cópia literal e curta do texto da peça, com o número da página em que está."""
    pagina: int
    texto: str


@dataclass
class Fato:
    """Fato processual ou material relatado na peça."""
    descricao: str
    data: str | None  # como escrita na peça; a ordem do processo nunca vem daqui (regra R2)
    trecho: Trecho


@dataclass
class Item:
    """Pedido feito, determinação dada ou prazo fixado na peça."""
    tipo: TipoDeItem
    descricao: str
    destinatario: str | None
    prazo_dias: int | None
    trecho: Trecho


@dataclass
class Referencia:
    """Outro documento do processo a que a peça se refere, pelo identificador do índice (sem o prefixo doc:)."""
    documento: str
    relacao: Relacao
    trecho: Trecho


@dataclass
class ExtracaoPeca:
    """Extração estruturada de uma peça (ou de um trecho dela) do processo."""
    tipo_de_ato: TipoDeAto
    autor: Autor
    resumo: str
    resultado: Resultado
    fatos: list[Fato]
    itens: list[Item]
    referencias: list[Referencia]
    incertezas: list[str]
