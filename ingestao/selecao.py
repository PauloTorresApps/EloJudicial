"""A última seleção ingerida, para a tela do processo marcar de novo o que o usuário escolheu (judicial/docs/0027).

Vale o lote mais recente do usuário para o processo, terminado ou não: cada ingestão leva a seleção inteira (a síntese
usa só o lote vigente, sintese/docs/0018), então o último lote é o que o usuário escolheu por último.
"""

from .models import ArquivoIngerido, LoteIngestao


def da_ultima_ingestao(usuario, ambiente, numero):
    """{'ids': ids dos documentos, 'em': quando o lote foi criado}, ou None se o usuário nunca ingeriu o processo."""
    lote = (LoteIngestao.objects
            .filter(usuario=usuario, ambiente=ambiente, numero_processo=numero, arquivos__isnull=False)
            .order_by('-criado_em', '-pk').first())
    if lote is None:
        return None
    ids = set(ArquivoIngerido.objects.filter(lote=lote).values_list('id_documento', flat=True))
    return {'ids': ids, 'em': lote.criado_em}
