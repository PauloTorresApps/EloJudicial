"""Linha do tempo da fase, sem IA (planos/sintese.md, S10.4; sintese/docs/0031). Sem LLM (regra R1).

O texto do modo degradado: cada evento da fase, com a data e a descrição do movimento, e os documentos
juntados nele, com as citações [doc:<id>] (a montagem as troca pelo evento e o nome do arquivo). O evento acima
do teto de sigilo da execução aparece como no índice: só "evento sigiloso".
"""

from django.utils import timezone

from .models import DocumentoAnalisado


def _data(valor):
    return timezone.localtime(valor).strftime('%d/%m/%Y') if valor else 'sem data'


def _documento(d):
    nao_ingerido = ' (não ingerido)' if d.situacao == DocumentoAnalisado.Situacao.NAO_INGERIDO else ''
    return f'  - {d.descricao or d.rotulo or "documento"}{nao_ingerido} [doc:{d.id_documento}]'


def texto(pecas, fase, teto):
    """A linha do tempo da `fase`. `pecas`: sintese.vinculos.Pecas da execução; `teto`: o teto de sigilo dela."""
    linhas = []
    sem_movimento = dict(pecas.por_evento)
    for numero in sorted(n for n in pecas.movimentos if fase.contem(n)):
        mv = pecas.movimentos[numero]
        if mv.nivel_sigilo is not None and mv.nivel_sigilo > teto:
            descricao = 'evento sigiloso'
        else:
            descricao = mv.descricao or 'sem descrição'
        linhas.append(f'- Evento {numero} ({_data(mv.data_hora)}): {descricao}')
        linhas.extend(_documento(d) for d in sem_movimento.pop(numero, []))
    # Documento sem movimento conhecido na fase (sem evento cai na última fase): no fim, na ordem do processo.
    soltos = [d for evento, docs in sem_movimento.items() for d in docs if fase.contem(evento)]
    if soltos:
        linhas.append('- Documentos sem evento identificado:')
        linhas.extend(_documento(d) for d in sorted(soltos, key=lambda d: d.chave_ordem))
    if not linhas:
        return 'Nenhum evento nesta fase.'
    return 'Linha do tempo (sem IA):\n\n' + '\n'.join(linhas)
