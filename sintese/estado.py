"""Estado do processo por fase (planos/sintese.md, S7): aplicação do delta pelo código, sem LLM (regra R1).

A LLM (perfil sintese-consolidar, em sintese.consolidacao) só diz o que mudou na fase (esquemas.DeltaFase);
quem confere e aplica é este módulo. O estado ao fim de uma fase:

    {"itens": {chave: {categoria, descricao, situacao, envolvido, prazo_dias, documentos, desde_fase,
                       historico: [{fase, situacao, documentos, observacao}]}},
     "decisoes": {id_documento: vigência}}

As decisões não são itens: a vigência vem de sintese.vigencia (pelos vínculos) e prevalece sobre a leitura
da LLM. Os itens foram escolhidos pelo responsável em 2026-12-07 (esquemas.Categoria).
"""

import copy
import re

from .comum import identificador
from .esquemas import SITUACOES_POR_CATEGORIA
from .fases import fase_do_evento
from .vigencia import calcular

CITACAO = re.compile(r'\[doc:([^\]\s]+)\]')
_CHAVE = re.compile(r'^[a-z0-9][a-z0-9-]{0,79}$')


def vazio():
    return {'itens': {}, 'decisoes': {}}


def documentos_da_fase(pecas, fases, fase):
    """Os documentos da execução que caem na fase (as `fases` da execução, em ordem), na ordem do processo."""
    return [d for d in pecas.documentos if fase_do_evento(fases, d.evento) == fase]


def decisoes(pecas, vinculos, ate):
    """{id_documento: vigência} dos atos decisórios até a posição `ate` (o fim da fase)."""
    return {d.id_documento: situacao for d, (situacao, _, _) in calcular(pecas, vinculos, ate).items()}


def problemas(delta, anterior, da_fase, ate_a_fase):
    """Os problemas do delta. `da_fase`: ids dos documentos da fase; `ate_a_fase`: ids até o fim dela."""
    erros = []
    itens = anterior['itens']
    novas = {}
    for i, item in enumerate(delta.novos):
        caminho = f'novos[{i}]'
        if not _CHAVE.match(item.chave):
            erros.append(f'{caminho}.chave: use minúsculas, números e hífens (até 80 caracteres)')
        elif item.chave in itens or item.chave in novas:
            erros.append(f'{caminho}.chave: "{item.chave}" já existe no estado; use mudancas para alterá-lo')
        if item.situacao not in SITUACOES_POR_CATEGORIA[item.categoria]:
            erros.append(f'{caminho}.situacao: {item.situacao} não vale para {item.categoria} '
                         f'(use {sorted(SITUACOES_POR_CATEGORIA[item.categoria])})')
        if CITACAO.search(item.descricao):
            erros.append(f'{caminho}.descricao: não cite [doc:...] na descrição; os documentos vão em documentos')
        if not item.documentos:
            erros.append(f'{caminho}.documentos: cite ao menos um documento')
        erros.extend(f'{caminho}.documentos: {d} não existe no índice ou é posterior à fase'
                     for d in item.documentos if identificador(d) not in ate_a_fase)
        novas[item.chave] = item.categoria
    for i, mudanca in enumerate(delta.mudancas):
        caminho = f'mudancas[{i}]'
        categoria = itens[mudanca.chave]['categoria'] if mudanca.chave in itens else novas.get(mudanca.chave)
        if categoria is None:
            erros.append(f'{caminho}.chave: "{mudanca.chave}" não existe no estado anterior nem nos novos')
        elif mudanca.situacao not in SITUACOES_POR_CATEGORIA[categoria]:
            erros.append(f'{caminho}.situacao: {mudanca.situacao} não vale para {categoria}')
        if not mudanca.documentos:
            erros.append(f'{caminho}.documentos: cite a peça desta fase que causou a mudança')
        erros.extend(f'{caminho}.documentos: {d} não é peça desta fase'
                     for d in mudanca.documentos if identificador(d) not in da_fase)
    return erros


def aplicar(anterior, delta, fase_ordem):
    """O estado novo: o anterior com os itens novos e as mudanças do delta (já conferido por `problemas`)."""
    novo = copy.deepcopy(anterior)
    itens = novo['itens']
    for item in delta.novos:
        documentos = [identificador(d) for d in item.documentos]
        itens[item.chave] = {
            'categoria': item.categoria, 'descricao': item.descricao, 'situacao': item.situacao,
            'envolvido': item.envolvido, 'prazo_dias': item.prazo_dias, 'documentos': documentos,
            'desde_fase': fase_ordem,
            'historico': [{'fase': fase_ordem, 'situacao': item.situacao, 'documentos': documentos, 'observacao': None}],
        }
    for mudanca in delta.mudancas:
        item = itens[mudanca.chave]
        documentos = [identificador(d) for d in mudanca.documentos]
        item['situacao'] = mudanca.situacao
        item['documentos'] += [d for d in documentos if d not in item['documentos']]
        item['historico'].append({'fase': fase_ordem, 'situacao': mudanca.situacao, 'documentos': documentos,
                                  'observacao': mudanca.observacao})
    return novo


def citacoes(texto):
    """Os id_documento citados no texto como [doc:<id>], na ordem e sem repetir."""
    vistos = []
    for c in CITACAO.findall(texto):
        if c not in vistos:
            vistos.append(c)
    return vistos
