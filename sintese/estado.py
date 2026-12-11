"""Estado do processo por fase (planos/sintese.md, S7): aplicação do delta pelo código, sem LLM (regra R1).

A LLM (perfil sintese-consolidar, em sintese.consolidacao) só diz o que mudou na fase (esquemas.DeltaFase);
quem confere e aplica é este módulo. O estado ao fim de uma fase:

    {"versao": VERSAO_CONSOLIDACAO,
     "itens": {chave: {categoria, descricao, situacao, envolvido, polos, prazo_dias, documentos, desde_fase,
                       historico: [{fase, situacao, documentos, observacao}]}},
     "efeitos": [{decisao, efeito, documentos, observacao, fase}],
     "decisoes": {id_documento: vigência},
     "processo": {situacao, evento, transito}}

`polos` e `efeitos` vêm da versão 2 (planos/olhadinha.md, E2); um estado sem `versao` é da versão 1. Os efeitos
(revogação, anulação…) são os que a LLM leu nas peças, conferidos aqui. `processo` (a situação do processo pelos
movimentos do tribunal) vem da E3; estados anteriores não o têm.

As decisões não são itens: a vigência vem de sintese.vigencia, que combina os movimentos do tribunal, os
efeitos conferidos e os recursos, nesta ordem de confiança (sintese/docs/0021). Os itens foram escolhidos pelo responsável em 2026-12-07 (esquemas.Categoria).
"""

import copy
import re

from .comum import identificador
from .esquemas import POLOS_FIXOS, SITUACOES_POR_CATEGORIA, VERSAO_CONSOLIDACAO
from .fases import fase_do_evento
from .tabelas import verificacao, vigencia
from . import vigencia as vigencia_das_decisoes

CITACAO = re.compile(r'\[doc:([^\]\s]+)\]')
_CHAVE = re.compile(r'^[a-z0-9][a-z0-9-]{0,79}$')


def vazio():
    return {'versao': VERSAO_CONSOLIDACAO, 'itens': {}, 'efeitos': [], 'decisoes': {}}


def documentos_da_fase(pecas, fases, fase):
    """Os documentos da execução que caem na fase (as `fases` da execução, em ordem), na ordem do processo."""
    return [d for d in pecas.documentos if fase_do_evento(fases, d.evento) == fase]


def ate_o_fim_da_fase(pecas, fase):
    """(ate, ate_evento) para com_vigencia: a posição do último documento até o fim da fase (o último dela, ou o
    último antes dela, se ela não tem documento) e o último evento dela (None: a fase vai até o fim)."""
    ate_evento = fase.evento_final
    ate = max((d.chave_ordem for d in pecas.documentos if ate_evento is None or (d.evento or 0) <= ate_evento),
              default=0)
    return ate, ate_evento


def com_vigencia(dados, pecas, vinculos, ate, ate_evento):
    """O estado com a vigência das decisões e a situação do processo ao fim da fase (`ate`: a posição do último
    documento até ela; `ate_evento`: o último evento dela), pelos efeitos já registrados em `dados`."""
    resultado = vigencia_das_decisoes.calcular(pecas, vinculos, dados.get('efeitos', []), ate, ate_evento)
    return {**dados, 'decisoes': resultado.situacoes(), 'processo': resultado.processo}


def problemas(delta, anterior, da_fase, ate_a_fase, polos=frozenset(), tipos=None, ordem=None, decisorios=None):
    """Os problemas do delta. `da_fase`: ids dos documentos da fase; `ate_a_fase`: ids até o fim dela; `polos`: os
    códigos de polo do processo (Execucao.partes); `tipos` e `ordem`: {id_documento: tipo de ato} e
    {id_documento: posição no processo}, para os efeitos sobre decisões; `decisorios`: os ids que têm vigência
    (vinculos.Pecas.decisorio; sem ele, pelo tipo)."""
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
        erros.extend(_problemas_dos_polos(caminho, item.polos, polos))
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
    for i, efeito in enumerate(delta.efeitos):
        erros.extend(_problemas_do_efeito(f'efeitos[{i}]', efeito, da_fase, ate_a_fase, tipos or {}, ordem or {},
                                           decisorios))
    return erros


def _problemas_dos_polos(caminho, valores, polos):
    validos = set(polos) | set(POLOS_FIXOS)
    if not valores:
        return [f'{caminho}.polos: informe ao menos um (ou nao_identificado)']
    erros = [f'{caminho}.polos: {v} não é polo do processo (use {", ".join(sorted(polos))} ou um dos valores '
             f'fixos)' for v in valores if v not in validos]
    sozinhos = [v for v in ('nao_identificado', 'todos_os_polos') if v in valores]
    if sozinhos and len(valores) > 1:
        erros.append(f'{caminho}.polos: {sozinhos[0]} vai sozinho')
    return erros


def _problemas_do_efeito(caminho, efeito, da_fase, ate_a_fase, tipos, ordem, decisorios=None):
    erros = []
    decisao = identificador(efeito.decisao)
    if decisao not in ate_a_fase:
        erros.append(f'{caminho}.decisao: {efeito.decisao} não existe no índice ou é posterior à fase')
    elif (decisao not in decisorios) if decisorios is not None else (tipos.get(decisao) not in vigencia()['decisorios']):
        erros.append(f'{caminho}.decisao: {efeito.decisao} não é decisão, sentença nem acórdão')
    if not efeito.documentos:
        erros.append(f'{caminho}.documentos: cite a peça desta fase que produziu o efeito')
    atos_do_juizo = verificacao()['atos_do_juizo']
    for d in efeito.documentos:
        doc = identificador(d)
        if doc not in da_fase:
            erros.append(f'{caminho}.documentos: {d} não é peça desta fase')
        elif tipos.get(doc) not in atos_do_juizo:
            erros.append(f'{caminho}.documentos: {d} não é ato do juízo ou do tribunal')
        elif decisao in ordem and ordem[decisao] >= ordem.get(doc, 0):
            erros.append(f'{caminho}.decisao: precisa ser anterior a {d}')
    return erros


def aplicar(anterior, delta, fase_ordem):
    """O estado novo: o anterior com os itens novos e as mudanças do delta (já conferido por `problemas`)."""
    novo = copy.deepcopy(anterior)
    # A versão é a do estado inicial da execução: uma execução que começou a redigir as fases na versão 1 (sem
    # `versao`) continua 1, mesmo que as fases seguintes já tragam os polos, porque os itens antigos não os têm.
    novo['versao'] = anterior.get('versao', 1)
    itens = novo['itens']
    for item in delta.novos:
        documentos = [identificador(d) for d in item.documentos]
        itens[item.chave] = {
            'categoria': item.categoria, 'descricao': item.descricao, 'situacao': item.situacao,
            'envolvido': item.envolvido, 'polos': list(item.polos), 'prazo_dias': item.prazo_dias,
            'documentos': documentos,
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
    novo['efeitos'] = novo.get('efeitos', []) + [
        {'decisao': identificador(e.decisao), 'efeito': e.efeito, 'documentos': [identificador(d) for d in e.documentos],
         'observacao': e.observacao, 'fase': fase_ordem} for e in delta.efeitos]
    return novo


def citacoes(texto):
    """Os id_documento citados no texto como [doc:<id>], na ordem e sem repetir."""
    vistos = []
    for c in CITACAO.findall(texto):
        if c not in vistos:
            vistos.append(c)
    return vistos
