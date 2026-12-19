"""Seleção dos documentos na tabela de eventos do processo.

Cada documento (inclusive vinculado) tem um toggle, que vem marcado quando o tipo local
do documento está na lista do sistema judicial (ver TipoDocumentoMarcado). Os marcados
podem ser enviados para a ingestão (app ingestao). No processo baixado, vêm marcados só os do
começo e os do fim (judicial/docs/0021); na atualização da síntese, os sugeridos (judicial/docs/0019). No processo
já ingerido, a última seleção ingerida e, nos eventos novos, a regra de sempre (judicial/docs/0027).
"""

import tomllib
import unicodedata
from functools import cache as memorizar
from pathlib import Path

from django.conf import settings
from django.core.cache import cache

TABELA_DO_BAIXADO = Path(__file__).resolve().parent / 'dados' / 'processo_baixado.toml'


def documentos_da_tabela(processo):
    """Documentos na ordem em que aparecem na tabela, com os vinculados e as repetições
    (um documento pode estar em mais de um evento)."""
    documentos = [d for mov in processo.movimentos for d in mov.documentos]
    for doc in documentos:  # a lista cresce com os vinculados durante o laço
        documentos.extend(doc.vinculados)
    return documentos


def selecao_inicial(documentos, codigos_marcados: set[str]) -> dict:
    """Contexto da seleção: ids que vêm marcados, quantos toggles vêm marcados e o total de toggles."""
    marcados = [d for d in documentos if d.tipo_local in codigos_marcados]
    return {
        'documentos_marcados': {d.id for d in marcados},
        'arquivos_selecionados': len(marcados),
        'total_arquivos': len(documentos),
    }


def selecao_sugerida(documentos, sugestao) -> dict:
    """Como selecao_inicial, mas pela sugestão de outro módulo (sugerir_selecao): os documentos de `ids` (que continuam)
    e os dos eventos posteriores a `desde_evento` (os novos), qualquer que seja o tipo (judicial/docs/0019)."""
    ids, desde = set(sugestao['ids']), sugestao['desde_evento']
    novos = {d.id for d in documentos if d.evento is not None and d.evento > desde}
    citados = {d.id for d in documentos if d.id in set(sugestao.get('citados', ()))} - novos
    mantidos = {d.id for d in documentos if d.id in ids} - novos - citados
    marcados = novos | mantidos | citados
    return {
        'documentos_marcados': marcados,
        'arquivos_selecionados': sum(1 for d in documentos if d.id in marcados),
        'total_arquivos': len(documentos),
        'sugestao': {'desde_evento': desde, 'novos': len(novos), 'mantidos': len(mantidos), 'citados': len(citados)},
    }


# --- processo baixado (judicial/docs/0021) -------------------------------------------------
# Baixa definitiva depois de um julgamento: vêm marcados os documentos do começo (os do primeiro evento com
# documentos, pelo tipo) e os do fim (do primeiro julgamento antes da baixa em diante: pelo tipo, e todos os dos
# eventos de julgamento). Só a marcação muda: o usuário confere e marca o que quiser.

@memorizar
def tabela_do_baixado():
    with TABELA_DO_BAIXADO.open('rb') as arquivo:
        dados = tomllib.load(arquivo)
    return {'baixa': set(dados['baixa']), 'julgamentos': set(dados['julgamentos']),
            'baixa_que_nao_encerra': tuple(dados['baixa_que_nao_encerra'])}


def _sem_acento(texto):
    return ''.join(c for c in unicodedata.normalize('NFD', texto or '') if unicodedata.category(c) != 'Mn').lower()


def _codigo_em(movimento, codigos):
    return movimento.codigo_nacional in codigos or movimento.codigo_pai_nacional in codigos


def selecao_do_baixado(processo, documentos, codigos_marcados: set[str]) -> dict | None:
    """Como selecao_inicial, para o processo baixado; None se não é o caso. Processo baixado em que a regra não vale
    (baixa por migração ou remessa, ou sem julgamento antes da baixa) devolve só o motivo, e a seleção pelo tipo
    continua."""
    if _sem_acento(processo.situacao).strip() != 'baixado':
        return None
    tabela = tabela_do_baixado()
    movimentos = sorted(processo.movimentos, key=lambda m: m.numero)
    baixas = [m for m in movimentos if _codigo_em(m, tabela['baixa'])]
    if not baixas or any(p in _sem_acento(baixas[-1].descricao) for p in tabela['baixa_que_nao_encerra']):
        return {'baixado': {'normal': 'a última baixa não é definitiva (migração, remessa ou redistribuição)'
                                      if baixas else 'não há movimento de baixa'}}
    baixa = baixas[-1].numero
    julgamentos = [m.numero for m in movimentos if _codigo_em(m, tabela['julgamentos']) and m.numero < baixa]
    if not julgamentos:
        return {'baixado': {'normal': 'não há julgamento antes da baixa'}}
    desde, eventos_de_julgamento = julgamentos[0], set(julgamentos)
    primeiro = next((m.numero for m in movimentos if m.documentos), None)
    inicio = {d.id for d in documentos if d.evento == primeiro and d.tipo_local in codigos_marcados}
    fim = {d.id for d in documentos if d.evento is not None and d.evento >= desde
           and (d.tipo_local in codigos_marcados or d.evento in eventos_de_julgamento)}
    marcados = inicio | fim
    return {
        'documentos_marcados': marcados,
        'arquivos_selecionados': sum(1 for d in documentos if d.id in marcados),
        'total_arquivos': len(documentos),
        'baixado': {'inicio_evento': primeiro, 'inicio': len(inicio), 'desde_evento': desde, 'fim': len(fim - inicio),
                    'baixa_evento': baixa},
    }


# --- última seleção ingerida (judicial/docs/0027) ------------------------------------------
# Reaberto um processo já ingerido, vêm marcados os documentos da última ingestão do usuário (o que ele escolheu,
# inclusive o que marcou à mão e o que desmarcou) e, nos eventos que apareceram depois dela, os da regra de sempre
# (tipo ou processo baixado). Quem sabe o que foi ingerido é a ingestão: ela registra aqui a função que informa
# (registrar_selecao_anterior), e o judicial continua sem depender dela.

_FONTES_DA_SELECAO_ANTERIOR = []


def registrar_selecao_anterior(funcao):
    """`funcao(usuario, ambiente, numero)` devolve {'ids': ids ingeridos, 'em': quando} da última ingestão, ou None."""
    if funcao not in _FONTES_DA_SELECAO_ANTERIOR:
        _FONTES_DA_SELECAO_ANTERIOR.append(funcao)


def selecao_anterior(usuario, ambiente, numero):
    for funcao in _FONTES_DA_SELECAO_ANTERIOR:
        if (anterior := funcao(usuario, ambiente, numero)) is not None:
            return anterior
    return None


def _evento_novo(movimento, desde):
    return movimento.data_hora is not None and movimento.data_hora > desde


def selecao_da_ultima_ingestao(processo, documentos, anterior, padrao: dict) -> dict | None:
    """Como selecao_inicial, pela última seleção ingerida (`anterior`, de selecao_anterior). `padrao`: a seleção de
    sempre (tipo ou processo baixado), que vale nos eventos registrados depois da ingestão. None se nenhum documento
    da ingestão está na tabela (outro processo com o mesmo número, ou tabela trocada): fica a seleção de sempre."""
    ids = set(anterior['ids'])
    mantidos = {d.id for d in documentos if d.id in ids}
    if not mantidos:
        return None
    eventos_novos = {m.numero for m in processo.movimentos if _evento_novo(m, anterior['em'])}
    novos = {d.id for d in documentos if d.evento in eventos_novos and d.id in padrao.get('documentos_marcados', ())}
    novos -= mantidos
    marcados = mantidos | novos
    return {
        'documentos_marcados': marcados,
        'arquivos_selecionados': sum(1 for d in documentos if d.id in marcados),
        'total_arquivos': len(documentos),
        'anterior': {'em': anterior['em'], 'mantidos': len(mantidos), 'novos': len(novos),
                     'eventos_novos': len(eventos_novos)},
    }


# --- sugestão de seleção (atualização da síntese) ------------------------------------------
# Quem sugere (a síntese, pela sua fonte) guarda no cache os ids e o último evento que já considera; a tela do
# processo aberta com ?marcar=sugestao usa a sugestão em vez dos tipos marcados. Some com o prazo da senha.

def _chave_sugestao(usuario, ambiente, numero):
    return f'processo:sugestao:v1:{usuario.pk}:{ambiente.pk}:{numero}'


def sugerir_selecao(usuario, ambiente, numero, ids, desde_evento, citados=()):
    """`citados`: documentos ainda não ingeridos que peças lidas citam (judicial/docs/0022); vêm marcados e são
    contados à parte."""
    valor = {'ids': sorted(ids), 'desde_evento': int(desde_evento)}
    if citados:
        valor['citados'] = sorted(citados)
    cache.set(_chave_sugestao(usuario, ambiente, numero), valor, settings.MNI_SENHA_TTL)


def sugestao(usuario, ambiente, numero):
    """{ids, desde_evento} sugeridos para o processo, ou None (não há ou expirou)."""
    return cache.get(_chave_sugestao(usuario, ambiente, numero))


# --- documentos exibidos (para a ingestão dos selecionados) --------------------------------
# Guardados no cache (Redis sem persistência) com o prazo da senha: a ingestão usa nomes e
# tipos sem consultar o processo inteiro de novo, e só aceita ids que estavam na tabela.

def _chave(usuario, ambiente, numero):
    # v3: a tupla ganhou a sequência no evento; itens no formato antigo ficam ignorados (expiram sozinhos).
    return f'processo:documentos:v3:{usuario.pk}:{ambiente.pk}:{numero}'


def lembrar_documentos(usuario, ambiente, numero, documentos):
    cache.set(
        _chave(usuario, ambiente, numero),
        {d.id: (d.nome, d.descricao, d.tipo_local, d.evento, d.sequencia) for d in documentos if d.id},
        settings.MNI_SENHA_TTL,
    )


def documentos_lembrados(usuario, ambiente, numero):
    """{id: (nome, descrição, tipo local, evento, sequência no evento)} da última exibição do processo, ou None se expirou."""
    return cache.get(_chave(usuario, ambiente, numero))
