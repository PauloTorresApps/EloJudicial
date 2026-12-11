"""Montagem da síntese por template (planos/sintese.md, S7), sem LLM (regra R1).

A situação atual sai só do estado ao fim da última fase (EstadoFase); o histórico, das narrativas.
O texto para o usuário nunca traz o id_documento (pedido do responsável em 2026-12-07): cada citação
[doc:<id>] dos registros internos vira o evento e o nome do arquivo, como a ingestão o grava
("[evento 8.1, 0008_001_DECDESPA1]"). Os ids ficam só no estado e nas narrativas, para a verificação (S8).
"""

from django.template.loader import render_to_string

from . import perspectiva
from .estado import CITACAO
from .models import DocumentoAnalisado, EstadoFase, NarrativaFase, StatusDecisao, VersaoSintese
from .tabelas import tpu_fases, vigencia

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
    """A vigência de cada decisão: a gravada no fim da consolidação (StatusDecisao, com a peça e o evento que a
    mudaram) ou, sem ela, a do estado final."""
    por_id = {d.id_documento: d for d in execucao.documentos.all()}
    rotulos = dict(StatusDecisao.Situacao.choices)
    gravadas = {s.documento.id_documento: s for s in
                StatusDecisao.objects.filter(execucao=execucao).select_related('documento', 'alterada_por')}
    linhas = []
    for i, situacao in sorted(estado_final.get('decisoes', {}).items(), key=lambda par: por_id[par[0]].chave_ordem
                              if par[0] in por_id else 0):
        if i not in por_id:
            continue
        status = gravadas.get(i)
        situacao = status.situacao if status else situacao
        por = ''
        if status and status.alterada_por_id and situacao != StatusDecisao.Situacao.RECURSO_PENDENTE:
            por = f' por [doc:{status.alterada_por.id_documento}]'
        elif status and status.evento:
            por = f' pelo evento {status.evento}'
        linhas.append({'numero': por_id[i].numero_exibido, 'descricao': (por_id[i].descricao or 'decisão').lower(),
                       'situacao': rotulos.get(situacao, situacao).lower(), 'id': i, 'por': por})
    return linhas


def _processo(estado_final):
    """A situação do processo pelos movimentos do tribunal ('' em estado anterior à E3)."""
    processo = estado_final.get('processo')
    if not processo:
        return ''
    nomes = vigencia()['situacoes_do_processo']
    texto = nomes.get(processo['situacao'], processo['situacao'])
    if processo['evento'] and processo['situacao'] != 'em_andamento':
        texto += f' (evento {processo["evento"]})'
    if processo.get('transito') and processo['situacao'] != 'transitado_em_julgado':
        texto += f'; transitado em julgado no evento {processo["transito"]}'
    return texto


def nome_do_arquivo(documento):
    """O nome do arquivo como a ingestão o grava, sem extensão: evento_sequência_rótulo (0008_001_DECDESPA1)."""
    rotulo = documento.rotulo or documento.descricao or 'documento'
    if documento.evento and documento.sequencia:
        return f'{documento.evento:04d}_{documento.sequencia:03d}_{rotulo}'
    return rotulo


def citacao(documento):
    return f'[evento {documento.numero_exibido}, {nome_do_arquivo(documento)}]'


def legivel(texto, documentos):
    """Troca cada [doc:<id>] pelo evento e o nome do arquivo; id desconhecido vira 'documento não identificado'."""
    por_id = {d.id_documento: d for d in documentos}
    return CITACAO.sub(lambda m: citacao(por_id[m.group(1)]) if m.group(1) in por_id
                       else '[documento não identificado]', texto)


def sem_ids(texto, documentos):
    """Como `legivel`, e também os ids soltos (em mensagens de erro de validação, que podem chegar ao usuário)."""
    texto = legivel(texto, documentos)
    for d in sorted(documentos, key=lambda d: -len(d.id_documento)):
        if d.id_documento in texto:
            texto = texto.replace(f'doc:{d.id_documento}', d.id_documento).replace(d.id_documento, citacao(d))
    return texto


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
        'processo': dados_basicos, 'perspectiva': perspectiva.rotulo(execucao.perspectiva),
        'ultimo_evento': max((d.evento for d in documentos if d.evento), default='—'),
        'analisados': len(com_texto), 'total': len(documentos),
        'situacao': _situacao(final), 'decisoes': _decisoes(execucao, final), 'situacao_processo': _processo(final),
        'fases': [{'ordem': f.ordem, 'narrativa': narrativas.get(f.pk, ''),
                   'nome': nomes.get(f.tipo, f.tipo) + (f' ({f.ciclo}º ciclo)' if f.ciclo > 1 else '')
                   + (f', eventos {f.evento_inicial} a {f.evento_final}' if f.evento_inicial else '')} for f in fases],
        'alertas': list(execucao.alertas.exclude(nivel='info')),
        # Modo degradado (S10.4): 1 = só a linha do tempo; maior = a partir daquela fase. Sem a leitura das peças até
        # o fim, os itens do estado (pedidos, determinações...) ficariam velhos: a situação atual não os lista.
        'sem_ia_desde': execucao.sem_ia_desde_fase,
    }
    if execucao.sem_ia_desde_fase is not None:
        contexto['situacao'] = []
    return legivel(render_to_string('sintese/sintese.md', contexto), documentos).strip() + '\n'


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
