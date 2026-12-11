"""Telas da síntese (planos/sintese.md, S9): gerar com estimativa, acompanhar, revisar e decidir, histórico.

Tudo filtrado pelo dono (regra R12): execução de outro usuário dá 404. Com o módulo desligado, 404.
"""

from functools import wraps

from django.contrib import messages
from django.db.models import Max
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
from django.views.decorators.http import require_POST

from . import apresentacao, citados, documento, fonte, llm, olhadinha, progresso, tasks
from . import perspectiva as ponto_de_vista
from . import execucao as fluxo
from .models import DecisaoGate, Execucao, Sintese

Estado = Execucao.Estado
PRIORIDADE = {'erro': 0, 'aviso': 1, 'info': 2}


def exige_habilitado(view):
    """Com o módulo desligado (SINTESE_HABILITADO), as telas da síntese não existem: 404."""
    @wraps(view)
    def _view(request, *args, **kwargs):
        if not fluxo.habilitado():
            raise Http404
        return view(request, *args, **kwargs)
    return _view


def _execucao_do_usuario(request, pk):
    e = get_object_or_404(Execucao.objects.select_related('sintese'), pk=pk, sintese__usuario=request.user)
    fluxo.interromper_se_parada(e)  # a tela não fica esperando uma execução que parou
    return e


def _resumo(request, sintese):
    return fonte.resumos(request.user, [sintese.processo_id]).get(sintese.processo_id)


@exige_habilitado
def sinteses(request):
    lista = list(Sintese.objects.filter(usuario=request.user).order_by('-criada_em'))
    resumos = fonte.resumos(request.user, [s.processo_id for s in lista])
    linhas = [{'sintese': s, 'processo': resumos.get(s.processo_id), 'ultima': s.execucoes.order_by('-pk').first()}
              for s in lista]
    return render(request, 'sintese/sinteses.html', {'linhas': linhas})


def _voltar_para(request):
    """O caminho de volta (tela do processo ou do lote); só caminho local, nunca outro site."""
    destino = request.POST.get('voltar_para') or request.GET.get('voltar_para') or ''
    if not url_has_allowed_host_and_scheme(destino, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        destino = ''
    return destino or reverse('sintese:sinteses')


@exige_habilitado
def gerar(request, ambiente_pk, numero):
    """GET: a escolha da perspectiva (os polos do processo ou a visão neutra, sintese/docs/0015).
    POST: cria (ou retoma) a execução com a perspectiva escolhida."""
    voltar = _voltar_para(request)
    try:
        processo_id = fonte.processo_por_numero(request.user, ambiente_pk, numero)
        partes = fonte.partes(request.user, processo_id)
    except fonte.NaoEncontrado:
        messages.warning(request, 'Consulte o processo antes de gerar a síntese.')
        return redirect(voltar)
    if request.method != 'POST':
        return render(request, 'sintese/perspectiva.html', {
            'processo': fonte.resumos(request.user, [processo_id])[processo_id], 'voltar_para': voltar,
            'opcoes': ponto_de_vista.opcoes(partes), 'neutra': ponto_de_vista.NEUTRA,
            'escolhida': request.GET.get('perspectiva', '')})
    try:
        escolhida = ponto_de_vista.escolher(partes, request.POST.get('perspectiva', ''))
        execucao, criada = tasks.gerar(request.user, processo_id, escolhida)
    except ponto_de_vista.PerspectivaInvalida as exc:
        messages.warning(request, str(exc))
        return redirect(f'{reverse("sintese:gerar", args=[ambiente_pk, numero])}?{urlencode({"voltar_para": voltar})}')
    except (fluxo.ExecucaoRecusada, llm.ConfiguracaoInvalida) as exc:
        messages.error(request, str(exc))
        return redirect(voltar)
    if not criada:
        if ponto_de_vista.chave(execucao.perspectiva) != ponto_de_vista.chave(escolhida):
            messages.warning(request, 'Já há uma síntese deste processo em andamento, com a perspectiva de '
                                      f'{ponto_de_vista.rotulo(execucao.perspectiva)}. Descarte-a para gerar com outra.')
        else:
            messages.info(request, 'Já há uma síntese deste processo em andamento.')
    return redirect('sintese:execucao', execucao.pk)


@exige_habilitado
def sintese(request, pk):
    """Histórico das execuções da síntese de um processo."""
    s = get_object_or_404(Sintese, pk=pk, usuario=request.user)
    execucoes = []
    for e in s.execucoes.order_by('-pk'):
        perfis = e.perfis or {}
        execucoes.append({'execucao': e, 'custo': llm.gasto_da_execucao(e), 'perspectiva': ponto_de_vista.rotulo(e.perspectiva),
                          'modelos': sorted({r['modelo'] for r in perfis.values() if r.get('modelo')}),
                          'documentos': e.documentos.count(), 'fases': e.fases.count(),
                          'versoes': e.versoes.count()})
    return render(request, 'sintese/sintese.html', {'sintese': s, 'processo': _resumo(request, s),
                                                    'execucoes': execucoes})


def _contexto_da_execucao(request, e):
    alertas = sorted(e.alertas.all(), key=lambda a: (PRIORIDADE.get(a.nivel, 3), a.pk))
    contexto = {'execucao': e, 'processo': _resumo(request, e.sintese), 'custo': llm.gasto_da_execucao(e),
                'perspectiva': ponto_de_vista.rotulo(e.perspectiva), 'perspectiva_chave': ponto_de_vista.chave(e.perspectiva),
                'alertas': alertas, 'em_andamento': e.estado in fluxo.EM_ANDAMENTO and e.estado != Estado.PREPARADA,
                'decisoes': e.decisoes.select_related('usuario').order_by('em')}
    contexto['citados'] = [a for a in alertas if a.regra == citados.REGRA]  # sintese/docs/0040
    if e.estado == Estado.PREPARADA:
        contexto['estimativa'] = llm.estimar_execucao(e)
        contexto['nao_ingeridas'] = [a for a in alertas if a.regra == 'decisao_nao_ingerida']
        contexto['ingestao_mudou'] = fluxo.ingestao_mudou(e)
    contexto.update(_andamento(e))
    # Atualização (S10.1, sintese/docs/0033): buscar os documentos novos a partir de uma síntese pronta.
    contexto['atualizavel'] = e.estado in ATUALIZAVEIS and e.movimentos.exists()
    versao = fluxo.versao_atual(e)
    if versao:
        contexto['versao'] = versao
        contexto['texto'] = apresentacao.html(versao.markdown, e)
        if quadro := olhadinha.markdown(e):  # planos/olhadinha.md: acima do texto, fora da edição (P5)
            contexto['olhadinha'] = apresentacao.html(quadro, e)
        contexto['editavel'] = apresentacao.legivel(versao.markdown, e)
        contexto['versoes'] = list(e.versoes.order_by('numero'))
        if versao.versao_base_id:
            contexto['diff'] = apresentacao.diferencas(apresentacao.legivel(versao.versao_base.markdown, e),
                                                       contexto['editavel'])
    return contexto


def _andamento(e):
    """As etapas da execução, com cada peça e fase (sintese/progresso.py)."""
    return {'etapas': progresso.etapas(e)}


@exige_habilitado
def execucao(request, pk):
    return render(request, 'sintese/execucao.html', _contexto_da_execucao(request, _execucao_do_usuario(request, pk)))


@exige_habilitado
def andamento(request, pk):
    """Fragmento do acompanhamento (htmx, a cada 3 s). Quando a etapa que espera o usuário chega, recarrega."""
    e = _execucao_do_usuario(request, pk)
    if e.estado not in fluxo.EM_ANDAMENTO or e.estado == Estado.PREPARADA:
        resposta = HttpResponse()
        resposta['HX-Refresh'] = 'true'
        return resposta
    return render(request, 'sintese/_andamento.html', {'execucao': e, 'custo': llm.gasto_da_execucao(e),
                                                       'em_andamento': True, **_andamento(e)})


@exige_habilitado
@require_POST
def aprovar(request, pk):
    e = _execucao_do_usuario(request, pk)
    try:
        tasks.aprovar(e, request.user)
    except fluxo.TransicaoInvalida:
        messages.warning(request, 'A estimativa já foi aprovada ou a execução mudou de estado.')
    return redirect('sintese:execucao', e.pk)


ATUALIZAVEIS = (Estado.CONSOLIDADA, Estado.CONFIRMADA)


@exige_habilitado
@require_POST
def atualizar(request, pk):
    """Atualização da síntese (S10.1, sintese/docs/0033): abre a tela do processo com os documentos que a síntese já
    considera e os dos eventos novos marcados para a ingestão; depois, "Gerar síntese" reaproveita o que não mudou."""
    e = _execucao_do_usuario(request, pk)
    ultimo = e.movimentos.aggregate(n=Max('numero'))['n']
    processo = _resumo(request, e.sintese)
    if e.estado not in ATUALIZAVEIS or ultimo is None or processo is None:
        messages.warning(request, 'Só uma síntese pronta pode ser atualizada.')
        return redirect('sintese:execucao', e.pk)
    ids = list(e.documentos.exclude(arquivo=None).values_list('id_documento', flat=True))
    fonte.sugerir_atualizacao(request.user, e.sintese.processo_id, ids, ultimo)
    messages.info(request, 'Confira os documentos marcados, ingira e, ao fim da ingestão, gere a síntese de novo: as '
                           'fases que não mudaram são reaproveitadas, sem custo.')
    url = reverse('sistemas:processo', args=[processo.sistema_id, processo.ambiente_id, processo.numero])
    return redirect(f'{url}?{urlencode({"marcar": "sugestao"})}')


@exige_habilitado
@require_POST
def ingerir_citados(request, pk):
    """Abre a tela do processo com os documentos que peças lidas citam e que não foram ingeridos marcados, além dos que a
    síntese já considera (sintese/docs/0040). Depois da ingestão: preparar de novo ou, numa síntese pronta, gerar de
    novo, reaproveitando as fases que não mudaram (0033)."""
    e = _execucao_do_usuario(request, pk)
    faltantes = citados.ids_faltantes(e)
    ultimo = e.movimentos.aggregate(n=Max('numero'))['n']
    processo = _resumo(request, e.sintese)
    if e.estado not in (Estado.PREPARADA, *ATUALIZAVEIS) or not faltantes or ultimo is None or processo is None:
        messages.warning(request, 'Não há documentos citados a ingerir nesta execução.')
        return redirect('sintese:execucao', e.pk)
    ids = list(e.documentos.exclude(arquivo=None).values_list('id_documento', flat=True))
    fonte.sugerir_atualizacao(request.user, e.sintese.processo_id, ids, ultimo, citados=faltantes)
    depois = ('prepare a síntese de novo' if e.estado == Estado.PREPARADA
              else 'gere a síntese de novo: as fases que não mudaram são reaproveitadas, sem custo')
    messages.info(request, f'Confira os documentos marcados, ingira e, ao fim da ingestão, {depois}.')
    url = reverse('sistemas:processo', args=[processo.sistema_id, processo.ambiente_id, processo.numero])
    return redirect(f'{url}?{urlencode({"marcar": "sugestao"})}')


@exige_habilitado
@require_POST
def linha_do_tempo(request, pk):
    """Na execução preparada: só a linha do tempo, sem IA e sem custo (modo degradado, S10.4)."""
    e = _execucao_do_usuario(request, pk)
    try:
        tasks.so_linha_do_tempo(e, request.user)
    except fluxo.TransicaoInvalida:
        messages.warning(request, 'A execução já mudou de estado.')
    return redirect('sintese:execucao', e.pk)


@exige_habilitado
@require_POST
def decidir(request, pk):
    e = _execucao_do_usuario(request, pk)
    decisao = request.POST.get('decisao', '')
    if decisao not in DecisaoGate.Decisao.values:
        raise Http404
    try:
        versao = int(request.POST['versao']) if request.POST.get('versao') else None
    except ValueError:
        raise Http404 from None
    try:
        fluxo.decidir(e.pk, request.user, decisao, versao, texto=request.POST.get('texto', ''),
                      comentario=request.POST.get('comentario', ''))
    except fluxo.Conflito as exc:
        messages.error(request, str(exc))
    except fluxo.DecisaoInvalida as exc:
        messages.warning(request, str(exc))
    else:
        messages.success(request, {'confirmar': 'Síntese confirmada. O documento está disponível em PDF e Markdown.',
                                   'editar': 'Nova versão gravada; confira e confirme.',
                                   'rejeitar': 'Síntese rejeitada.', 'descartar': 'Execução descartada.'}[decisao])
    return redirect('sintese:execucao', e.pk)


@exige_habilitado
def baixar(request, pk, formato):
    """O documento da síntese confirmada (sintese/docs/0011): só a versão confirmada, só para o dono."""
    e = _execucao_do_usuario(request, pk)
    decisao = documento.confirmacao(e)
    if decisao is None or formato not in ('md', 'pdf'):
        raise Http404
    arquivo = documento.gerar(e, decisao, formato, _resumo(request, e.sintese))
    resposta = HttpResponse(arquivo.conteudo, content_type=arquivo.tipo)
    resposta['Content-Disposition'] = f'attachment; filename="{arquivo.nome}"'
    resposta['Cache-Control'] = 'private, no-store'
    return resposta
