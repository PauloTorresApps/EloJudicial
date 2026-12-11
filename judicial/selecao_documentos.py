"""Seleção dos documentos na tabela de eventos do processo.

Cada documento (inclusive vinculado) tem um toggle, que vem marcado quando o tipo local
do documento está na lista do sistema judicial (ver TipoDocumentoMarcado). Os marcados
podem ser enviados para a ingestão (app ingestao).
"""

from django.conf import settings
from django.core.cache import cache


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
    mantidos = {d.id for d in documentos if d.id in ids} - novos
    marcados = novos | mantidos
    return {
        'documentos_marcados': marcados,
        'arquivos_selecionados': sum(1 for d in documentos if d.id in marcados),
        'total_arquivos': len(documentos),
        'sugestao': {'desde_evento': desde, 'novos': len(novos), 'mantidos': len(mantidos)},
    }


# --- sugestão de seleção (atualização da síntese) ------------------------------------------
# Quem sugere (a síntese, pela sua fonte) guarda no cache os ids e o último evento que já considera; a tela do
# processo aberta com ?marcar=sugestao usa a sugestão em vez dos tipos marcados. Some com o prazo da senha.

def _chave_sugestao(usuario, ambiente, numero):
    return f'processo:sugestao:v1:{usuario.pk}:{ambiente.pk}:{numero}'


def sugerir_selecao(usuario, ambiente, numero, ids, desde_evento):
    cache.set(_chave_sugestao(usuario, ambiente, numero), {'ids': sorted(ids), 'desde_evento': int(desde_evento)},
              settings.MNI_SENHA_TTL)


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
