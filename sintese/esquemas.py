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
# Validados pelo responsável no 🛑 C3 (2026-12-05), para todas as competências (cível, família, fazenda,
# infância, juizados, execução, criminal), não só as do desenvolvimento, que são quase todas penais.
# Mudar um campo ou um valor é mudar a versão: as extrações antigas deixam de ser reaproveitadas.

VERSAO_EXTRACAO_PECA = 4  # 3: resultado de cada referência (sintese/docs/0049); 4: leitura vazia conferida (0056)
# Versões anteriores ainda reaproveitadas: o esquema é o mesmo, e a leitura vale se passar na conferência da leitura
# vazia (sintese.leitura_vazia.aproveitavel).
VERSOES_COMPATIVEIS_DA_EXTRACAO = (3,)

TipoDeAto = Literal['inicial', 'resposta', 'peticao', 'recurso', 'contrarrazoes', 'alegacoes_finais',
                    'decisao', 'despacho', 'sentenca', 'acordao', 'acordo_ou_transacao', 'certidao',
                    'termo_ou_ata', 'manifestacao_ministerial', 'laudo_ou_parecer', 'calculo',
                    'documento_de_prova', 'peca_de_investigacao_ou_administrativa', 'comunicacao', 'outro']
Autor = Literal['juizo', 'tribunal', 'ministerio_publico', 'defensoria', 'advocacia', 'advocacia_publica',
                'parte_sem_advogado', 'serventia', 'auxiliar_da_justica', 'orgao_publico', 'terceiro',
                'indeterminado']
Resultado = Literal['deferido', 'indeferido', 'parcialmente_deferido',
                    'procedente', 'improcedente', 'parcialmente_procedente',
                    'provido', 'nao_provido', 'parcialmente_provido', 'nao_conhecido',
                    'homologado', 'extinto_sem_merito', 'nao_se_aplica', 'indeterminado']
Relacao = Literal['impugna', 'recorre', 'aprecia', 'cumpre', 'responde', 'complementa', 'menciona']
TipoDeItem = Literal['pedido', 'determinacao', 'prazo', 'obrigacao_ou_condenacao']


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
    """Pedido feito, determinação dada, prazo fixado ou obrigação imposta (pagar, fazer, cumprir pena) na peça."""
    tipo: TipoDeItem
    descricao: str
    destinatario: str | None
    prazo_dias: int | None
    trecho: Trecho


@dataclass
class Referencia:
    """Outro documento do processo a que a peça se refere, pelo identificador do índice (sem o prefixo doc:).
    relacao aprecia só quando a peça decide sobre o documento citado. resultado: o que a peça decidiu sobre ele
    (deferido, homologado...); nao_se_aplica quando não decide sobre ele, mesmo que dê andamento (vista, intimação para
    manifestação, diligência) ou só o mencione."""
    documento: str
    relacao: Relacao
    resultado: Resultado
    trecho: Trecho


@dataclass
class ExtracaoPeca:
    """Extração estruturada de uma peça (ou de um trecho dela) do processo. tipo_de_ato: inicial inclui
    denúncia, queixa-crime, execução e reconvenção; resposta inclui contestação, impugnação, resposta à
    acusação e defesa prévia; recurso inclui apelação, agravo, embargos de declaração e RESE;
    acordo_ou_transacao inclui ANPP, transação penal e suspensão condicional; peca_de_investigacao_ou_administrativa
    inclui inquérito, boletim de ocorrência, auto de prisão em flagrante e processo administrativo. autor:
    auxiliar_da_justica é perito, contador, administrador judicial, conciliador ou oficial de justiça;
    orgao_publico inclui polícia, conselho tutelar e INSS. resultado: deferido/indeferido para pedidos;
    procedente/improcedente para o mérito (no penal, procedente é condenação e improcedente é absolvição);
    provido/nao_provido/nao_conhecido para recursos; nao_se_aplica quando a peça não decide nada."""
    tipo_de_ato: TipoDeAto
    autor: Autor
    resumo: str
    resultado: Resultado
    fatos: list[Fato]
    itens: list[Item]
    referencias: list[Referencia]
    incertezas: list[str]


# --- Vinculação: resíduo por LLM (S5, camada 4) ---------------------------------------------------

VERSAO_VINCULO_RESIDUAL = 5  # 2: contexto (sintese/docs/0038); 3: ato excluído (0039); 4: prompt novo (0042);
# 5: documento não ingerido (0046)

SituacaoDoVinculo = Literal['vinculado', 'sem_vinculo', 'contexto', 'nao_ingerido', 'indeterminado']


@dataclass
class VinculoResidual:
    """A que documento anterior a peça em análise se refere, escolhido só entre os candidatos. situacao:
    vinculado quando o texto mostra a ligação (documento, relacao e trecho preenchidos); sem_vinculo quando a
    peça não se refere a nenhum documento anterior (por exemplo, a petição inicial ou um documento de prova
    avulso); contexto quando a peça trata da situação geral do processo ou de um fato já registrado nos autos
    (por exemplo, o despacho que só impulsiona o processo, a comunicação de que o mandado de prisão foi cumprido, o
    despacho que exclui outro juntado por equívoco), ou de um ato que não existe mais nos autos (excluído ou
    cancelado), sem responder a uma peça específica entre os candidatos; indeterminado só quando a peça responde a
    uma peça específica, mas o texto não permite dizer com segurança qual, ou ela não está entre os candidatos;
    nao_ingerido quando a peça responde a uma peça específica e ela é provavelmente um candidato marcado como não
    ingerido, mas a ligação só se apoia na descrição e na ordem do índice (documento, relacao e trecho preenchidos; o
    sistema pede ao usuário que o ingira, sem criar o vínculo). Se o texto identifica o candidato não ingerido com
    segurança (cita o evento ou o descreve sem ambiguidade), é vinculado.
    A decisão que recebe a denúncia aprecia a denúncia (vinculado). Fora de vinculado e nao_ingerido, documento,
    relacao e trecho são nulos. relacao: impugna, recorre, aprecia (decide sobre), cumpre, responde,
    complementa ou menciona."""
    situacao: SituacaoDoVinculo
    documento: str | None
    relacao: Relacao | None
    trecho: Trecho | None
    justificativa: str


# --- Ordem dos documentos de cada evento (sintese/docs/0048) --------------------------------------

VERSAO_ORDEM_DO_EVENTO = 1


@dataclass
class DocumentoNaOrdem:
    """Um documento do evento, na posição em que deve ficar. documento: o [doc:<id>] dele. data_do_ato: a data
    em que o ato foi praticado ou assinado, como escrita no texto, ou nula se o texto não a traz (a data citada de
    outro ato, de uma lei ou de um fato narrado não serve). motivo: em poucas palavras, por que ele fica nesta
    posição (a data, a continuação de outro documento, a ordem lógica dos atos)."""
    documento: str
    data_do_ato: str | None
    motivo: str


@dataclass
class OrdemNoEvento:
    """Os documentos do evento na ordem em que os atos aconteceram: pela data do ato e, sem data ou no empate, pela
    ordem lógica (o auto de prisão antes da decisão que o homologa, a denúncia antes do recebimento, a página
    seguinte logo depois da anterior). Cada documento enviado aparece uma vez, nem mais nem menos."""
    documentos: list[DocumentoNaOrdem]
    justificativa: str


# --- Consolidação: estado e narrativa por fase (S7) -----------------------------------------------
# Itens do estado escolhidos pelo responsável em 2026-12-07 (proposta completa). Mudar um campo ou um valor
# é mudar a versão.

VERSAO_CONSOLIDACAO = 2  # 2: polos dos itens e efeitos sobre decisões anteriores (planos/olhadinha.md, E2)

Categoria = Literal['pedido', 'determinacao', 'medida', 'obrigacao', 'questao']
SituacaoDoItem = Literal[
    'pendente', 'deferido', 'indeferido', 'parcialmente_deferido', 'prejudicado',  # pedido
    'cumprida', 'descumprida', 'sem_efeito',  # determinação (e pendente)
    'vigente', 'revogada', 'extinta',  # medida (e cumprida)
    'em_aberto', 'em_cumprimento',  # obrigação (e cumprida, extinta)
    'aberta', 'resolvida',  # questão
]
# Valores de `ItemNovo.polos` além dos códigos de polo do processo (os da lista de partes do índice).
POLOS_FIXOS = ('todos_os_polos', 'juizo', 'serventia', 'ministerio_publico', 'nao_parte', 'nao_identificado')
EfeitoSobreDecisao = Literal['revogada', 'reconsiderada', 'anulada', 'cassada', 'suspensa', 'modificada_por_embargos',
                             'substituida', 'restabelecida']

SITUACOES_POR_CATEGORIA = {
    'pedido': {'pendente', 'deferido', 'indeferido', 'parcialmente_deferido', 'prejudicado'},
    'determinacao': {'pendente', 'cumprida', 'descumprida', 'sem_efeito'},
    'medida': {'vigente', 'revogada', 'cumprida', 'extinta'},
    'obrigacao': {'em_aberto', 'em_cumprimento', 'cumprida', 'extinta'},
    'questao': {'aberta', 'resolvida'},
}


@dataclass
class ItemNovo:
    """Item que surge nesta fase. categoria: pedido (feito por uma parte, o MP ou terceiro); determinacao
    (ordem do juízo a alguém, com prazo se houver); medida (cautelar, protetiva, prisão, tutela provisória);
    obrigacao (pagar, fazer, não fazer, cumprir pena ou condição); questao (ponto controvertido ou pendência
    que não é pedido nem ordem). chave: identificador curto e estável, em minúsculas com hífens, único no
    estado. situacao: uma das válidas para a categoria (pedido: pendente, deferido, indeferido,
    parcialmente_deferido, prejudicado; determinacao: pendente, cumprida, descumprida, sem_efeito; medida:
    vigente, revogada, cumprida, extinta; obrigacao: em_aberto, em_cumprimento, cumprida, extinta; questao:
    aberta, resolvida). envolvido: quem pediu (pedido) ou a quem se dirige (determinação, medida,
    obrigação), em texto. polos: o mesmo, pelo código do polo que aparece antes do nome de cada parte na lista
    de partes do índice (por exemplo AT ou PA); o que se dirige a advogado, defensor ou "à defesa" vai para o
    polo da parte representada. Valores fixos: todos_os_polos (todas as partes), juizo, serventia,
    ministerio_publico (o Ministério Público que não está na lista de partes), nao_parte (quem recebe a ordem
    sem estar na lista de partes: empresa oficiada, banco, perito, órgão público) e nao_identificado (prefira-o
    a adivinhar; sozinho). documentos: os [doc:<id>] que sustentam o item."""
    categoria: Categoria
    chave: str
    descricao: str
    situacao: SituacaoDoItem
    envolvido: str | None
    polos: list[str]
    prazo_dias: int | None
    documentos: list[str]


@dataclass
class Mudanca:
    """Mudança de situação de um item que já está no estado anterior ou que surgiu nesta fase, pela chave.
    documentos: a peça desta fase que causou a mudança."""
    chave: str
    situacao: SituacaoDoItem
    documentos: list[str]
    observacao: str | None


@dataclass
class Efeito:
    """Efeito de um ato desta fase sobre uma decisão anterior, além do julgamento de recurso (que o sistema já
    calcula). decisao: o [doc:<id>] da decisão, sentença ou acórdão afetado, anterior às peças citadas.
    efeito: revogada, reconsiderada, anulada, cassada (por tribunal), suspensa (os efeitos), modificada_por_embargos
    (embargos de declaração acolhidos com alteração), substituida (por outra decisão sobre o mesmo ponto) ou
    restabelecida (volta a valer). documentos: a peça desta fase, do juízo ou do tribunal, que produziu o efeito.
    observacao: o alcance, se parcial."""
    decisao: str
    efeito: EfeitoSobreDecisao
    documentos: list[str]
    observacao: str | None


@dataclass
class DeltaFase:
    """O que mudou no estado do processo durante a fase: itens novos, mudanças de situação e efeitos sobre
    decisões anteriores. Só o que as peças da fase mostram; o que não mudou não entra."""
    novos: list[ItemNovo]
    mudancas: list[Mudanca]
    efeitos: list[Efeito]
    incertezas: list[str]


@dataclass
class NarrativaDaFase:
    """Narrativa da fase em português, em ordem cronológica, em parágrafos curtos. Cada afirmação sobre um
    ato cita a peça como [doc:<id>]."""
    paragrafos: list[str]
