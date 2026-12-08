"""Montagem da síntese por template (planos/sintese.md, S7), sem LLM (regra R1).

A situação atual sai só do estado ao fim da última fase (EstadoFase); o histórico, das narrativas. As
citações ficam como [doc:<id_documento>]: a tela (S9) as troca pelo número oficial do evento.
"""

from django.template.loader import render_to_string

from .models import DocumentoAnalisado, EstadoFase, NarrativaFase, StatusDecisao, VersaoSintese
from .tabelas import tpu_fases

GRUPOS = [('pedido', 'Pedidos'), ('determinacao', 'Determinações'), ('medida', 'Medidas'),
          ('obrigacao', 'Obrigações e condenações'), ('questao', 'Questões em aberto')]
SITUACOES = {
    'pendente': 'pendente', 'deferido': 'deferido', 'indeferido': 'indeferido',
    'parcialmente_deferido': 'parcialmente deferido', 'prejudicado': 'prejudicado', 'cumprida': 'cumprida',
    'descumprida': 'descumprida', 'sem_efeito': 'sem efeito', 'vigente': 'vigente', 'revogada': 'revogada',
    'extinta': 'extinta', 'em_aberto': 'em aberto', 'em_cumprimento': 'em cumprimento', 'aberta': 'aberta',
    'resolvida': 'resolvida',
}


def _situacao(estado_final):
    grupos = []
    for categoria, titulo in GRUPOS:
        itens = [{**item, 'situacao': SITUACOES.get(item['situacao'], item['situacao']),
                  'citacoes': ' '.join(f'[doc:{d}]' for d in item['documentos'])}
                 for item in estado_final.get('itens', {}).values() if item['categoria'] == categoria]
        if itens:
            grupos.append({'titulo': titulo, 'itens': itens})
    return grupos


def _decisoes(execucao, estado_final):
    por_id = {d.id_documento: d for d in execucao.documentos.all()}
    rotulos = dict(StatusDecisao.Situacao.choices)
    return [{'numero': por_id[i].numero_exibido, 'descricao': (por_id[i].descricao or 'decisão').lower(),
             'situacao': rotulos.get(s, s).lower(), 'id': i}
            for i, s in sorted(estado_final.get('decisoes', {}).items(), key=lambda par: por_id[par[0]].chave_ordem)
            if i in por_id]


def markdown(execucao, dados_basicos):
    fases = list(execucao.fases.order_by('ordem'))
    estados = {e.fase_id: e for e in EstadoFase.objects.filter(execucao=execucao)}
    final = estados[fases[-1].pk].estado if fases and fases[-1].pk in estados else {}
    narrativas = {}
    for n in NarrativaFase.objects.filter(execucao=execucao).order_by('versao'):
        narrativas[n.fase_id] = n.texto  # a versão mais nova fica
    documentos = list(execucao.documentos.all())
    com_texto = [d for d in documentos if d.situacao in DocumentoAnalisado.COM_TEXTO]
    nomes = tpu_fases()['fases']
    contexto = {
        'processo': dados_basicos,
        'ultimo_evento': max((d.evento for d in documentos if d.evento), default='—'),
        'analisados': len(com_texto), 'total': len(documentos),
        'situacao': _situacao(final), 'decisoes': _decisoes(execucao, final),
        'fases': [{'ordem': f.ordem, 'narrativa': narrativas.get(f.pk, ''),
                   'nome': nomes.get(f.tipo, f.tipo) + (f' ({f.ciclo}º ciclo)' if f.ciclo > 1 else '')
                   + (f', eventos {f.evento_inicial} a {f.evento_final}' if f.evento_inicial else '')} for f in fases],
        'alertas': list(execucao.alertas.exclude(nivel='info')),
    }
    return render_to_string('sintese/sintese.md', contexto).strip() + '\n'


def gerar_versao(execucao, dados_basicos):
    """A versão 1 da execução (idempotente)."""
    if existente := execucao.versoes.filter(numero=1).first():
        return existente
    documentos = list(execucao.documentos.all())
    fontes = [d.nivel_sigilo for d in documentos if d.situacao in DocumentoAnalisado.COM_TEXTO and d.nivel_sigilo is not None]
    return VersaoSintese.objects.create(
        execucao=execucao, numero=1, markdown=markdown(execucao, dados_basicos), origem=VersaoSintese.Origem.GERADA,
        ultimo_documento=documentos[-1].id_documento if documentos else '',
        sigilo_maximo=max(fontes, default=None))
