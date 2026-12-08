"""Telas da síntese (planos/sintese.md, S9): gerar com estimativa, acompanhar, revisar e decidir, histórico.

Tudo filtrado pelo dono (regra R12): execução de outro usuário dá 404. Com o módulo desligado, 404.
"""

from functools import wraps

from django.contrib import messages
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from . import apresentacao, fonte, llm, tasks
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


@exige_habilitado
@require_POST
def gerar(request, ambiente_pk, numero):
    voltar = request.POST.get('voltar_para') or reverse('sintese:sinteses')
    try:
        processo_id = fonte.processo_por_numero(request.user, ambiente_pk, numero)
        execucao, criada = tasks.gerar(request.user, processo_id)
    except fonte.NaoEncontrado:
        messages.warning(request, 'Consulte o processo antes de gerar a síntese.')
        return redirect(voltar)
    except (fluxo.ExecucaoRecusada, llm.ConfiguracaoInvalida) as exc:
        messages.error(request, str(exc))
        return redirect(voltar)
    if not criada:
        messages.info(request, 'Já há uma síntese deste processo em andamento.')
    return redirect('sintese:execucao', execucao.pk)


@exige_habilitado
def sintese(request, pk):
    """Histórico das execuções da síntese de um processo."""
    s = get_object_or_404(Sintese, pk=pk, usuario=request.user)
    execucoes = []
    for e in s.execucoes.order_by('-pk'):
        perfis = e.perfis or {}
        execucoes.append({'execucao': e, 'custo': llm.gasto_da_execucao(e),
                          'modelos': sorted({r['modelo'] for r in perfis.values() if r.get('modelo')}),
                          'documentos': e.documentos.count(), 'fases': e.fases.count(),
                          'versoes': e.versoes.count()})
    return render(request, 'sintese/sintese.html', {'sintese': s, 'processo': _resumo(request, s),
                                                    'execucoes': execucoes})


def _contexto_da_execucao(request, e):
    alertas = sorted(e.alertas.all(), key=lambda a: (PRIORIDADE.get(a.nivel, 3), a.pk))
    contexto = {'execucao': e, 'processo': _resumo(request, e.sintese), 'custo': llm.gasto_da_execucao(e),
                'alertas': alertas, 'em_andamento': e.estado in fluxo.EM_ANDAMENTO and e.estado != Estado.PREPARADA,
                'decisoes': e.decisoes.select_related('usuario').order_by('em')}
    if e.estado == Estado.PREPARADA:
        contexto['estimativa'] = llm.estimar_execucao(e)
        contexto['nao_ingeridas'] = [a for a in alertas if a.regra == 'decisao_nao_ingerida']
    contexto.update(_andamento(e))
    versao = fluxo.versao_atual(e)
    if versao:
        contexto['versao'] = versao
        contexto['texto'] = apresentacao.html(versao.markdown, e)
        contexto['editavel'] = apresentacao.legivel(versao.markdown, e)
        contexto['versoes'] = list(e.versoes.order_by('numero'))
        if versao.versao_base_id:
            contexto['diff'] = apresentacao.diferencas(apresentacao.legivel(versao.versao_base.markdown, e),
                                                       contexto['editavel'])
    return contexto


def _andamento(e):
    total_unidades = e.unidades.count()
    return {
        'unidades': total_unidades, 'mapeadas': e.mapeamentos.count(),
        'fases_total': e.fases.count(), 'fases_prontas': e.estados.count(),
        'pecas_por_vincular': e.pecas_por_vincular, 'residuos': e.residuos.count(),
    }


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
        messages.success(request, {'confirmar': 'Síntese confirmada.', 'editar': 'Nova versão gravada; confira e confirme.',
                                   'rejeitar': 'Síntese rejeitada.', 'descartar': 'Execução descartada.'}[decisao])
    return redirect('sintese:execucao', e.pk)
