import mimetypes
import re
from urllib.parse import urlsplit

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, F, Q
from django.db.models.functions import Coalesce, Greatest
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse

from . import mni, senhas, sincronizacao
from .models import Ambiente
from .models import Parte as ParteGravada, Processo as ProcessoGravado
from .preferencias import ambiente_padrao
from .selecao_documentos import documentos_da_tabela, lembrar_documentos, selecao_inicial
from .avisos import agrupar_por_tipo, avisos_guardados, ultima_consulta
from .views_sistemas import (
    SESSAO_AMBIENTE, _avisos_ja_consultados, _destino_seguro, ambiente_ativo, consultar_avisos, credencial_do_usuario,
)


SESSAO_BUSCA = 'busca_processo'
# Paginação da tabela de eventos (feita no navegador; ver static/judicial/eventos.js).
EVENTOS_POR_PAGINA = [(10, '10'), (25, '25'), (35, '35'), (50, '50'), (100, '100'), (0, 'Tudo')]
EVENTOS_POR_PAGINA_PADRAO = 35


def _ambiente_de_trabalho(request):
    """Ambiente em uso na sessão; se não houver, o ambiente padrão do usuário."""
    ambiente = Ambiente.objects.ativos().filter(pk=request.session.get(SESSAO_AMBIENTE)).first()
    return ambiente or ambiente_padrao(request.user)


def buscar(request):
    """Recebe o número digitado na barra do topo e abre a consulta no ambiente de trabalho."""
    if referer := _destino_seguro(request, request.META.get('HTTP_REFERER', '')):
        partes = urlsplit(referer)
        voltar = partes.path + (f'?{partes.query}' if partes.query else '')
    else:
        voltar = reverse('inicio')
    try:
        numero = mni.normalizar_numero_processo(request.GET.get('numero', ''))
    except mni.NumeroInvalido as exc:
        messages.error(request, str(exc))
        # Mantém o que foi digitado no campo da barra, para o usuário corrigir.
        request.session[SESSAO_BUSCA] = request.GET.get('numero', '')[:25]
        return redirect(voltar)

    ambiente = _ambiente_de_trabalho(request)
    if ambiente is None:
        messages.warning(request, 'Escolha o sistema e o ambiente de trabalho para consultar o processo.')
        return redirect('sistemas:lista')
    return redirect('sistemas:processo', sistema_pk=ambiente.sistema_id, pk=ambiente.pk, numero=numero)


def numero_valido(numero):
    try:
        return mni.normalizar_numero_processo(numero)
    except mni.NumeroInvalido as exc:
        raise Http404(str(exc)) from exc


def processo(request, sistema_pk, pk, numero):
    ambiente = ambiente_ativo(sistema_pk, pk)
    numero = numero_valido(numero)
    request.session[SESSAO_AMBIENTE] = ambiente.pk
    return render(request, 'judicial/processos/processo.html', {
        'ambiente': ambiente,
        'sistema': ambiente.sistema,
        'numero': numero,
        'numero_formatado': mni.formatar_numero_processo(numero),
        'credencial': credencial_do_usuario(request, ambiente.sistema),
        'senha_ok': senhas.obter(request, ambiente.sistema) is not None,
    })


def processo_dados(request, sistema_pk, pk, numero):
    """Fragmento HTML com o resultado da consulta do processo (MNI consultarProcesso)."""
    ambiente = ambiente_ativo(sistema_pk, pk)
    numero = numero_valido(numero)
    sistema = ambiente.sistema
    credencial = credencial_do_usuario(request, sistema)
    senha_hash = senhas.obter(request, sistema)
    contexto = {
        'ambiente': ambiente, 'sistema': sistema, 'credencial': credencial,
        'numero': numero, 'numero_formatado': mni.formatar_numero_processo(numero),
        'voltar_para': reverse('sistemas:processo', args=[sistema.pk, ambiente.pk, numero]),
        'opcoes_por_pagina': EVENTOS_POR_PAGINA,
        'por_pagina_padrao': EVENTOS_POR_PAGINA_PADRAO,
    }
    if credencial is None or senha_hash is None:
        contexto['pedir_senha'] = True
        return render(request, 'judicial/processos/_processo.html', contexto)

    try:
        # Sincroniza com o tribunal só no necessário (consultarAlteracao) e monta o processo do banco.
        acesso = sincronizacao.acessar(request.user, ambiente, credencial.login, senha_hash, numero)
    except mni.ErroMNI as exc:
        contexto['erro'] = str(exc)
    else:
        resultado = acesso.resultado
        contexto['aviso'] = acesso.aviso
        if resultado.processo is not None:
            if not resultado.processo.numero:
                resultado.processo.numero = numero
            documentos = documentos_da_tabela(resultado.processo)
            contexto.update(selecao_inicial(documentos, sistema.codigos_marcados()))
            lembrar_documentos(request.user, ambiente, numero, documentos)
        if mni.falha_de_autenticacao(resultado):
            senhas.esquecer(request, sistema)
            contexto['pedir_senha'] = True
            contexto['erro_senha'] = ' '.join(resultado.mensagens)
        contexto['resultado'] = resultado
    return render(request, 'judicial/processos/_processo.html', contexto)


# Tipos exibidos no navegador; os demais são sempre baixados.
TIPOS_EXIBIVEIS = {'application/pdf', 'text/html', 'text/plain', 'image/png', 'image/jpeg', 'image/gif'}


def _nome_arquivo(nome, mimetype):
    base = re.sub(r'[^\w.-]+', '_', nome or '', flags=re.ASCII).strip('._')[:80] or 'documento'
    extensao = mimetypes.guess_extension(mimetype) or ''
    if extensao == '.htm':
        extensao = '.html'
    return base if base.lower().endswith(extensao) else base + extensao


def documento(request, sistema_pk, pk, numero, id_documento):
    """Entrega o arquivo de um documento do processo (MNI consultarDocumentosProcesso)."""
    ambiente = ambiente_ativo(sistema_pk, pk)
    numero = numero_valido(numero)
    sistema = ambiente.sistema
    pagina_processo = reverse('sistemas:processo', args=[sistema.pk, ambiente.pk, numero])
    credencial = credencial_do_usuario(request, sistema)
    senha_hash = senhas.obter(request, sistema)
    if credencial is None or senha_hash is None:
        messages.warning(request, f'Informe sua senha do {sistema.nome} para abrir o documento.')
        return redirect(pagina_processo)

    try:
        resultado = mni.consultar_documento(ambiente, credencial.login, senha_hash, numero, id_documento)
    except mni.ErroMNI as exc:
        messages.error(request, f'Não foi possível abrir o documento: {exc}')
        return redirect(pagina_processo)
    if mni.falha_de_autenticacao(resultado):
        senhas.esquecer(request, sistema)
        messages.error(request, 'O tribunal recusou a senha. Informe-a novamente para abrir o documento.')
        return redirect(pagina_processo)
    doc = resultado.por_id([id_documento]).get(id_documento) if resultado.sucesso else None
    if doc is None:
        motivo = ' '.join(resultado.mensagens) or 'o tribunal não enviou o conteúdo.'
        messages.error(request, f'Não foi possível abrir o documento: {motivo}')
        return redirect(pagina_processo)
    return resposta_documento(request, doc.dados, doc.mimetype_base, doc.encoding, request.GET.get('nome', id_documento))


def resposta_documento(request, dados, mimetype, encoding, nome):
    """Entrega um documento vindo do tribunal (também usado pela ingestão), isolado do sistema.

    ?baixar força o download; tipos fora de TIPOS_EXIBIVEIS são sempre baixados.
    """
    exibir = mimetype in TIPOS_EXIBIVEIS and 'baixar' not in request.GET
    tipo_resposta = mimetype
    if mimetype.startswith('text/'):
        tipo_resposta = f'{mimetype}; charset={encoding or "utf-8"}'
    resposta = HttpResponse(dados, content_type=tipo_resposta)
    nome = _nome_arquivo(nome, mimetype)
    resposta['Content-Disposition'] = f'{"inline" if exibir else "attachment"}; filename="{nome}"'
    resposta['X-Content-Type-Options'] = 'nosniff'
    resposta['Cache-Control'] = 'private, no-store'
    resposta['Referrer-Policy'] = 'no-referrer'
    if mimetype != 'application/pdf':
        # Documentos (sobretudo HTML) vêm de fora: isola a página e bloqueia scripts.
        resposta['Content-Security-Policy'] = "sandbox; default-src 'none'; img-src data:; style-src 'unsafe-inline'"
    return resposta


# --- processos sincronizados ------------------------------------------------------------------------

PROCESSOS_POR_PAGINA = 25


def lista(request):
    """Processos gravados do usuário (sincronizados ou registrados pelos avisos), só os dele."""
    processos = processos_do_usuario(request.user)
    ambientes = (Ambiente.objects.filter(pk__in=ProcessoGravado.objects.filter(usuario=request.user).values('ambiente_id'))
                 .select_related('sistema').order_by('sistema__nome', 'ordem'))
    busca = request.GET.get('q', '').strip()[:100]
    ambiente_pk = request.GET.get('ambiente', '')
    so_avisos = request.GET.get('origem') == 'avisos'
    if busca:
        digitos = re.sub(r'\D', '', busca)
        criterio = Q(pessoas__nome__icontains=busca) | Q(classe_descricao__icontains=busca)
        if len(digitos) >= 4:
            criterio |= Q(numero__contains=digitos)
        processos = processos.filter(criterio).distinct()
    if ambiente_pk.isdigit():
        processos = processos.filter(ambiente_id=int(ambiente_pk))
    if so_avisos:
        processos = processos.filter(cabecalho_sincronizado_em__isnull=True)
    pagina = Paginator(processos, PROCESSOS_POR_PAGINA).get_page(request.GET.get('pagina'))
    _resumir_partes(pagina.object_list)
    parametros = request.GET.copy()
    parametros.pop('pagina', None)
    return render(request, 'judicial/processos/lista.html', {
        'pagina': pagina, 'ambientes': ambientes, 'busca': busca, 'ambiente_pk': ambiente_pk,
        'so_avisos': so_avisos, 'filtrando': bool(busca or ambiente_pk or so_avisos),
        'parametros': parametros.urlencode(),
    })


def processos_do_usuario(usuario):
    """Do mais recentemente atualizado ao mais antigo, com a contagem de avisos ainda pendentes."""
    criado = F('criado_em')
    return (
        ProcessoGravado.objects.filter(usuario=usuario)
        .select_related('ambiente__sistema')
        .annotate(
            atualizado_em=Greatest(Coalesce('cabecalho_sincronizado_em', criado),
                                   Coalesce('movimentos_sincronizados_em', criado),
                                   Coalesce('documentos_sincronizados_em', criado)),
            avisos_pendentes=Count('avisos', filter=Q(avisos__pendente=True), distinct=True),
        )
        .order_by('-atualizado_em', '-pk')
    )


def _resumir_partes(processos):
    """processo.polo_ativo / polo_passivo: nome da 1ª parte e quantas mais há, numa consulta para a página."""
    processos = list(processos)
    por_processo = {p.pk: {} for p in processos}
    partes = (ParteGravada.objects.filter(polo__processo__in=processos, polo__codigo__in=('AT', 'PA'),
                                          parte_principal__isnull=True)
              .select_related('polo', 'pessoa').order_by('polo__processo', 'polo__codigo', 'ordem', 'pk'))
    for parte in partes:
        nome = parte.pessoa.nome if parte.pessoa else parte.interesse_publico
        por_processo[parte.polo.processo_id].setdefault(parte.polo.codigo, []).append(nome)
    for p in processos:
        nomes = por_processo[p.pk]
        p.polo_ativo, p.polo_passivo = _resumo(nomes.get('AT')), _resumo(nomes.get('PA'))
        n = getattr(p, 'avisos_pendentes', 0)
        p.rotulo_avisos = f'{n} aviso{"s" if n > 1 else ""} pendente{"s" if n > 1 else ""}' if n else ''


def _resumo(nomes):
    if not nomes:
        return ''
    return nomes[0] + (f' e mais {len(nomes) - 1}' if len(nomes) > 1 else '')


# --- processos com avisos pendentes (tela inicial depois do login) -----------------------------------

def avisos(request):
    """Processos com avisos pendentes no ambiente de trabalho, agrupados por tipo de comunicação.

    Mostra na hora o que está guardado. Na primeira abertura do ambiente na sessão (a mesma marcação da
    tela do ambiente), consulta o tribunal em seguida (htmx); depois, só pelo botão.
    """
    ambiente = _ambiente_de_trabalho(request)
    if ambiente is None:
        messages.warning(request, 'Escolha o sistema e o ambiente de trabalho para ver os avisos pendentes.')
        return redirect('sistemas:lista')
    request.session[SESSAO_AMBIENTE] = ambiente.pk
    credencial = credencial_do_usuario(request, ambiente.sistema)
    contexto = _contexto_avisos(request, ambiente, credencial)
    contexto['consultar_agora'] = (credencial is not None and senhas.obter(request, ambiente.sistema) is not None
                                   and not _avisos_ja_consultados(request, ambiente))
    contexto['pedir_senha'] = credencial is None or senhas.obter(request, ambiente.sistema) is None
    return render(request, 'judicial/processos/avisos.html', contexto)


def avisos_dados(request):
    """Fragmento: consulta os avisos no tribunal (consultarAvisosPendentes) e redesenha os grupos."""
    ambiente = _ambiente_de_trabalho(request)
    if ambiente is None:
        raise Http404('Sem ambiente de trabalho.')
    credencial = credencial_do_usuario(request, ambiente.sistema)
    contexto = _contexto_avisos(request, ambiente, credencial, consulta=consultar_avisos(request, ambiente, credencial))
    return render(request, 'judicial/processos/_avisos_por_tipo.html', contexto)


def _contexto_avisos(request, ambiente, credencial, consulta=None):
    guardados = list(avisos_guardados(request.user, ambiente).select_related('processo'))
    urgentes, grupos = agrupar_por_tipo(guardados)
    registros = {p.registro.pk: p.registro for g in [urgentes, *grupos] if g for p in g.processos if p.registro}
    _resumir_partes(registros.values())
    return {
        'ambiente': ambiente, 'sistema': ambiente.sistema, 'credencial': credencial,
        'urgentes': urgentes, 'grupos': grupos,
        'total_avisos': len(guardados),
        'total_processos': len({a.numero_processo or a.pk for a in guardados}),
        'ultima_consulta': ultima_consulta(request.user, ambiente),
        'voltar_para': reverse('processos:avisos'),
        **(consulta or {'novos': set()}),
    }
