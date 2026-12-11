"""Estatísticas das execuções da síntese (planos/sintese.md, S10.2): só contagens, somas e tempos.

Nada do conteúdo dos processos: nem números, nem partes, nem motivos de falha ou mensagens dos alertas (que
citam eventos). O custo por etapa vem de sintese.llm.uso_por_etapa, que só o comando chama (regra R1).
"""

from collections import Counter
from statistics import median

from django.db.models import Count

from .models import (Alerta, DecisaoGate, EstadoFase, Execucao, MapeamentoUnidade, NarrativaFase, ResiduoVinculo,
                     TransicaoExecucao)

Estado = Execucao.Estado


def execucoes(desde=None, ate=None):
    """As execuções criadas no período (datas inclusivas; None: sem limite)."""
    consulta = Execucao.objects.all()
    if desde:
        consulta = consulta.filter(criada_em__date__gte=desde)
    if ate:
        consulta = consulta.filter(criada_em__date__lte=ate)
    return consulta


def _contagem(consulta, *campos):
    """Counter pelo campo (ou pela tupla dos campos)."""
    contagem = Counter()
    for linha in consulta.values(*campos).annotate(n=Count('pk')).order_by():
        chave = tuple(linha[c] for c in campos)
        contagem[chave if len(campos) > 1 else chave[0]] += linha['n']
    return contagem


def _minutos(inicio, fim):
    return (fim - inicio).total_seconds() / 60


def calcular(desde=None, ate=None):
    """Dicionário com as contagens das execuções do período. As chaves são os valores gravados (estados,
    situações, regras), para o comando traduzir pelos rótulos dos modelos."""
    consulta = execucoes(desde, ate)
    ids = list(consulta.values_list('pk', flat=True))
    da_execucao = {'execucao__in': ids}
    escores = list(consulta.exclude(escore=None).values_list('escore', flat=True))
    criadas = dict(consulta.values_list('pk', 'criada_em'))
    revisao = TransicaoExecucao.objects.filter(para=Estado.CONSOLIDADA, **da_execucao).values_list('execucao_id', 'em')
    tempos = sorted(_minutos(criadas[pk], em) for pk, em in revisao)
    return {
        'execucoes': len(ids),
        'usuarios': consulta.values('sintese__usuario').distinct().count(),
        'processos': consulta.values('sintese').distinct().count(),
        'por_estado': _contagem(consulta, 'estado'),
        'falhas_por_etapa': _contagem(TransicaoExecucao.objects.filter(para=Estado.FALHOU, **da_execucao), 'de'),
        'unidades': _contagem(MapeamentoUnidade.objects.filter(**da_execucao), 'situacao'),
        'residuos': _contagem(ResiduoVinculo.objects.filter(**da_execucao), 'situacao'),
        'fases': _contagem(EstadoFase.objects.filter(**da_execucao), 'situacao'),
        'narrativas': _contagem(NarrativaFase.objects.filter(versao=1, **da_execucao), 'origem'),
        'alertas': _contagem(Alerta.objects.filter(**da_execucao), 'regra', 'nivel'),
        'decisoes': _contagem(DecisaoGate.objects.filter(**da_execucao), 'decisao'),
        'escore': {'n': len(escores), 'media': sum(escores) / len(escores) if escores else None,
                   'minimo': min(escores, default=None), 'maximo': max(escores, default=None)},
        'minutos_ate_revisao': {'n': len(tempos), 'mediana': median(tempos) if tempos else None,
                                'maximo': tempos[-1] if tempos else None},
        'ids': ids,
    }
