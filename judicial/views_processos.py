import re
from collections import Counter
from urllib.parse import urlsplit

from django.contrib import messages
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db.models import Count, F, Q
from django.db.models.functions import Coalesce, Greatest
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import avisos, mni, senhas, sincronizacao
from .arquivos import nome_de_arquivo
from .models import AvisoPendente, Parte as ParteGravada, Processo as ProcessoGravado, ProcessoAssunto
from .preferencias import ambiente_padrao, avisos_todos_prazos, definir_avisos_todos_prazos
from . import chaves_processo
from .selecao_documentos import (documentos_da_tabela, lembrar_documentos, selecao_anterior, selecao_da_ultima_ingestao,
                                 selecao_do_baixado, selecao_inicial, selecao_sugerida,
                                 sugestao)
from .avisos import (
    agrupar_urgentes, avisos_guardados, chave_do_processo, filtrar_por_prazo, resumir_audiencias, resumir_prazos,
    separar_por_situacao, ultima_consulta,
)
from .views_sistemas import (
    SESSAO_AMBIENTE, _avisos_ja_consultados, _destino_seguro, ambiente_ativo, ambiente_de_trabalho, consultar_avisos,
    credencial_do_usuario,
)


SESSAO_BUSCA = 'busca_processo'
# Paginação da tabela de eventos (feita no navegador; ver static/judicial/eventos.js).
EVENTOS_POR_PAGINA = [(10, '10'), (25, '25'), (35, '35'), (50, '50'), (100, '100'), (0, 'Tudo')]
EVENTOS_POR_PAGINA_PADRAO = 35
TRAVA_ABRIR_PRAZO = 120  # segundos: acima do tempo máximo de uma chamada ao tribunal


def buscar(request):
    """Recebe o número digitado na barra do topo e abre a consulta no ambiente de trabalho."""
    if referer := _destino_seguro(request, request.META.get('HTTP_REFERER', '')):
        partes = urlsplit(referer)
        voltar = partes.path + (f'?{partes.query}' if partes.query else '')
    else:
        voltar = reverse('painel:index')
    try:
        numero = mni.normalizar_numero_processo(request.GET.get('numero', ''))
    except mni.NumeroInvalido as exc:
        messages.error(request, str(exc))
        # Mantém o que foi digitado no campo da barra, para o usuário corrigir.
        request.session[SESSAO_BUSCA] = request.GET.get('numero', '')[:25]
        return redirect(voltar)

    ambiente = ambiente_de_trabalho(request)
    if ambiente is None:
        messages.warning(request, 'Escolha o sistema e o ambiente de trabalho para consultar o processo.')
        return redirect('inicio')
    return redirect('sistemas:processo', sistema_pk=ambiente.sistema_id, pk=ambiente.pk, numero=numero)


def numero_valido(numero):
    try:
        return mni.normalizar_numero_processo(numero)
    except mni.NumeroInvalido as exc:
        raise Http404(str(exc)) from exc


def _marcar(request):
    """?marcar=sugestao: a seleção sugerida por outro módulo (atualização da síntese, judicial/docs/0019);
    ?marcar=tipo: a regra de sempre, sem a última seleção ingerida (judicial/docs/0027)."""
    valor = request.GET.get('marcar')
    return valor if valor in ('sugestao', 'tipo') else ''


def processo(request, sistema_pk, pk, numero):
    ambiente = ambiente_ativo(sistema_pk, pk)
    numero = numero_valido(numero)
    request.session[SESSAO_AMBIENTE] = ambiente.pk
    return render(request, 'judicial/processos/processo.html', {
        'marcar': _marcar(request),
        'ambiente': ambiente,
        'sistema': ambiente.sistema,
        'numero': numero,
        'numero_formatado': mni.formatar_numero_processo(numero),
        'credencial': credencial_do_usuario(request, ambiente.sistema),
        'senha_ok': senhas.obter(request, ambiente.sistema) is not None,
    })


def processo_dados(request, sistema_pk, pk, numero):
    """Fragmento HTML com o processo. Sincronizado há menos de uma hora, vem do banco sem falar com o
    tribunal; ?atualizar=1 (botão "Atualizar") verifica as alterações mesmo assim (judicial/docs/0004).
    Com a chave (campo "Chave do processo" ao lado do botão, no corpo do POST: nunca no endereço, que vai para os
    registros de acesso; judicial/docs/0011), a consulta ao tribunal leva a chave do processo, que fica lembrada
    nesta sessão para o download dos documentos (judicial/docs/0010).
    Fora da validade, vem do banco enquanto o worker verifica, e a tela recarrega sozinha (judicial/docs/0005).
    """
    ambiente = ambiente_ativo(sistema_pk, pk)
    numero = numero_valido(numero)
    sistema = ambiente.sistema
    credencial = credencial_do_usuario(request, sistema)
    senha_hash = senhas.obter(request, sistema)
    atualizar = request.GET.get('atualizar') == '1'
    chave = request.POST.get('chave', '').strip() if atualizar else ''  # só com o "Atualizar"; nunca do endereço
    contexto = {
        'ambiente': ambiente, 'sistema': sistema, 'credencial': credencial,
        'numero': numero, 'numero_formatado': mni.formatar_numero_processo(numero),
        'voltar_para': reverse('sistemas:processo', args=[sistema.pk, ambiente.pk, numero]),
        'opcoes_por_pagina': EVENTOS_POR_PAGINA,
        'por_pagina_padrao': EVENTOS_POR_PAGINA_PADRAO,
        # O campo mostra a chave lembrada: o próximo "Atualizar" a envia de novo.
        'chave': chave if atualizar else chaves_processo.lembrada(request, ambiente, numero),
        'marcar': _marcar(request),
    }
    if credencial is None or senha_hash is None:
        contexto['pedir_senha'] = True
        return render(request, 'judicial/processos/_processo.html', contexto)

    try:
        # Sincroniza com o tribunal só no necessário (consultarAlteracao) e monta o processo do banco.
        # Com dados guardados, a tela não espera o tribunal: o worker verifica e a tela recarrega (docs/0005).
        acesso = sincronizacao.abrir(request.user, ambiente, credencial.login, senha_hash, numero,
                                     forcar=atualizar, chave=chave)
    except sincronizacao.EmSincronizacao as exc:
        contexto.update(em_sincronizacao=True, carregando=str(exc))  # a tela tenta de novo sozinha
    except mni.ErroMNI as exc:
        contexto['erro'] = str(exc)
    else:
        if atualizar and (not chave or acesso.chave_enviada):
            # Os downloads (abrir documento, ingerir) passam a levá-la; o campo vazio a esquece (judicial/docs/0010).
            # Só a chave que foi mesmo ao tribunal: com a fila ocupada com o processo, ela não foi (o aviso diz).
            chaves_processo.lembrar(request, ambiente, numero, chave)
        resultado = acesso.resultado
        contexto['aviso'] = acesso.aviso
        contexto['em_sincronizacao'] = acesso.em_sincronizacao
        contexto['verificando'] = acesso.verificando
        contexto['sincronizado_em'] = acesso.registro.sincronizado_em if acesso.registro else None
        if resultado.processo is not None:
            if not resultado.processo.numero:
                resultado.processo.numero = numero
            documentos = documentos_da_tabela(resultado.processo)
            if contexto['marcar'] == 'sugestao' and (sugerida := sugestao(request.user, ambiente, numero)) is not None:
                contexto.update(selecao_sugerida(documentos, sugerida))
            else:
                marcados = sistema.codigos_marcados()
                padrao = selecao_inicial(documentos, marcados)
                padrao.update(selecao_do_baixado(resultado.processo, documentos, marcados) or {})
                anterior = (None if contexto['marcar'] == 'tipo'
                            else selecao_anterior(request.user, ambiente, numero))
                pela_ingestao = anterior and selecao_da_ultima_ingestao(resultado.processo, documentos, anterior, padrao)
                contexto.update(pela_ingestao or padrao)
            lembrar_documentos(request.user, ambiente, numero, documentos)
        if mni.falha_de_autenticacao(resultado):
            senhas.esquecer(request, sistema)
            contexto['pedir_senha'] = True
            contexto['erro_senha'] = ' '.join(resultado.mensagens)
        contexto['resultado'] = resultado
    return render(request, 'judicial/processos/_processo.html', contexto)


# Tipos exibidos no navegador; os demais são sempre baixados.
TIPOS_EXIBIVEIS = {'application/pdf', 'text/html', 'text/plain', 'image/png', 'image/jpeg', 'image/gif'}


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

    # Nome do documento (ex.: CERTANTCRIM1) e número do evento vêm do link da tela do processo, só para as
    # mensagens de erro dizerem qual documento falhou (judicial/docs/0018).
    nome_documento = request.GET.get('nome', '').strip()[:120] or id_documento
    evento = request.GET.get('evento', '').strip()
    qual = f'o documento {nome_documento}' + (f' do evento {evento}' if evento.isdigit() else '')

    try:
        resultado = mni.consultar_documento(ambiente, credencial.login, senha_hash, numero, id_documento,
                                            chave=chaves_processo.lembrada(request, ambiente, numero))
    except mni.ErroMNI as exc:
        messages.error(request, f'Não foi possível abrir {qual}: {exc}')
        return redirect(pagina_processo)
    if mni.falha_de_autenticacao(resultado):
        senhas.esquecer(request, sistema)
        messages.error(request, f'O tribunal recusou a senha. Informe-a novamente para abrir {qual}.')
        return redirect(pagina_processo)
    doc = resultado.por_id([id_documento]).get(id_documento) if resultado.sucesso else None
    if doc is None:
        motivo = (' '.join(resultado.mensagens) or 'o tribunal não enviou o conteúdo.') if not resultado.sucesso else (
            'o tribunal não enviou o documento. Se o processo tiver chave, informe-a ao lado do "Atualizar" e clique nele.')
        if ambiente.homologacao:
            # Na homologação o tribunal tem os dados dos processos, mas nem sempre o arquivo de cada documento; a
            # recusa vem genérica (ex.: "Erro processando operação consultar"). judicial/docs/0016.
            motivo = motivo.rstrip('.') + ('. Este é um ambiente de homologação, onde o tribunal nem sempre tem o '
                                           'arquivo dos documentos: confira se ele abre no próprio sistema de homologação.')
        messages.error(request, f'Não foi possível abrir {qual}: {motivo}')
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
    nome = nome_de_arquivo(nome, mimetype)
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
    """Processos gravados do usuário (sincronizados ou registrados pelos avisos) no ambiente de trabalho, só os dele."""
    ambiente = ambiente_de_trabalho(request)
    if ambiente is None:
        messages.warning(request, 'Escolha o sistema e o ambiente de trabalho para ver os processos.')
        return redirect('inicio')
    request.session[SESSAO_AMBIENTE] = ambiente.pk
    processos = processos_do_usuario(request.user).filter(ambiente=ambiente)
    busca = request.GET.get('q', '').strip()[:100]
    so_avisos = request.GET.get('origem') == 'avisos'
    if busca:
        digitos = re.sub(r'\D', '', busca)
        criterio = Q(pessoas__nome__icontains=busca) | Q(classe_descricao__icontains=busca)
        if len(digitos) >= 4:
            criterio |= Q(numero__contains=digitos)
        processos = processos.filter(criterio).distinct()
    if so_avisos:
        processos = processos.filter(cabecalho_sincronizado_em__isnull=True)
    pagina = Paginator(processos, PROCESSOS_POR_PAGINA).get_page(request.GET.get('pagina'))
    _resumir_processos(pagina.object_list)
    parametros = request.GET.copy()
    parametros.pop('pagina', None)
    return render(request, 'judicial/processos/lista.html', {
        'pagina': pagina, 'ambiente': ambiente, 'busca': busca,
        'so_avisos': so_avisos, 'filtrando': bool(busca or so_avisos),
        'parametros': parametros.urlencode(),
    })


def processos_do_usuario(usuario):
    """Do mais recentemente atualizado ao mais antigo, com a contagem de avisos ainda pendentes (e dos urgentes)."""
    criado = F('criado_em')
    return (
        ProcessoGravado.objects.filter(usuario=usuario)
        .select_related('ambiente__sistema')
        .annotate(
            atualizado_em=Greatest(Coalesce('cabecalho_sincronizado_em', criado),
                                   Coalesce('movimentos_sincronizados_em', criado),
                                   Coalesce('documentos_sincronizados_em', criado)),
            avisos_pendentes=Count('avisos', filter=Q(avisos__pendente=True), distinct=True),
            avisos_urgentes=Count('avisos', filter=Q(avisos__pendente=True, avisos__urgente=True), distinct=True),
        )
        .order_by('-atualizado_em', '-pk')
    )


def _resumir_processos(processos):
    """Resumo de cada processo das listas (/processos e Painel), em duas consultas para a página:

    - polo_ativo / polo_passivo: nome da 1ª parte e quantas mais há; rotulo_ativo / rotulo_passivo: o nome do polo
      dado pelo tribunal (ex.: AUTOR, INVESTIGADO, RÉU), ou "Polo ativo"/"Polo passivo" (mni.comum.POLOS);
    - assunto: o assunto principal, só o primeiro nível (ex.: "Estelionato"); assunto_completo: o caminho inteiro,
      como o tribunal envia ("Estelionato, Crimes contra o Patrimônio, DIREITO PENAL");
    - rotulo_avisos: "N avisos pendentes", se o queryset trouxe avisos_pendentes.
    """
    processos = list(processos)
    polos = {p.pk: {} for p in processos}  # {processo: {código do polo: (rótulo do tribunal, [nomes])}}
    partes = (ParteGravada.objects.filter(polo__processo__in=processos, polo__codigo__in=('AT', 'PA'),
                                          parte_principal__isnull=True)
              .select_related('polo', 'pessoa').order_by('polo__processo', 'polo__codigo', 'ordem', 'pk'))
    for parte in partes:
        polo = parte.polo
        if polo.codigo not in polos[polo.processo_id]:
            polos[polo.processo_id][polo.codigo] = (polo.descricao.strip(), [])
        polos[polo.processo_id][polo.codigo][1].append(parte.pessoa.nome if parte.pessoa else parte.interesse_publico)
    assuntos = {}
    for assunto in (ProcessoAssunto.objects.filter(processo__in=processos)
                    .order_by('processo', '-principal', 'ordem', 'pk').only('processo_id', 'descricao')):
        assuntos.setdefault(assunto.processo_id, assunto.descricao.strip())
    for p in processos:
        for codigo, lado in (('AT', 'ativo'), ('PA', 'passivo')):
            rotulo, nomes = polos[p.pk].get(codigo, ('', []))
            setattr(p, f'polo_{lado}', _resumo(nomes))
            setattr(p, f'rotulo_{lado}', rotulo or mni.comum.POLOS[codigo])
        p.assunto_completo = assuntos.get(p.pk, '')
        p.assunto = p.assunto_completo.split(',')[0].strip()
        n = getattr(p, 'avisos_pendentes', 0)
        p.rotulo_avisos = f'{n} aviso{"s" if n > 1 else ""} pendente{"s" if n > 1 else ""}' if n else ''


def _resumo(nomes):
    if not nomes:
        return ''
    return nomes[0] + (f' e mais {len(nomes) - 1}' if len(nomes) > 1 else '')


# --- Painel: página principal do ambiente (processos com avisos pendentes) ----------------------------

def painel(request):
    """Processos com avisos pendentes no ambiente de trabalho, agrupados por tipo de comunicação.

    Mostra na hora o que está guardado. Na primeira abertura do ambiente na sessão, consulta o tribunal
    em seguida (htmx); depois, só pelo botão.
    """
    ambiente = ambiente_de_trabalho(request)
    if ambiente is None:
        messages.warning(request, 'Escolha o sistema e o ambiente de trabalho.')
        return redirect('inicio')
    request.session[SESSAO_AMBIENTE] = ambiente.pk
    credencial = credencial_do_usuario(request, ambiente.sistema)
    contexto = _contexto_avisos(request, ambiente, credencial)
    contexto['senha_ok'] = senhas.obter(request, ambiente.sistema) is not None
    contexto['consultar_agora'] = not contexto['pedir_senha'] and not _avisos_ja_consultados(request, ambiente)
    contexto['padrao'] = ambiente_padrao(request.user)
    return render(request, 'judicial/painel.html', contexto)


def painel_avisos(request):
    """Fragmento: consulta os avisos no tribunal (consultarAvisosPendentes) e redesenha os grupos.

    O toggle "Todos os prazos" do Painel chega em ?todos_prazos=true (desligado, não vem) e fica guardado
    nas preferências do usuário. Ele só filtra a exibição (judicial/docs/0012): com ?so_filtro=1 (troca do
    toggle) a tela é redesenhada sem consultar o tribunal.
    """
    ambiente = ambiente_de_trabalho(request)
    if ambiente is None:
        raise Http404('Sem ambiente de trabalho.')
    todos_prazos = request.GET.get('todos_prazos') == 'true'
    if todos_prazos != avisos_todos_prazos(request.user):
        definir_avisos_todos_prazos(request.user, todos_prazos)
    credencial = credencial_do_usuario(request, ambiente.sistema)
    consulta = None if request.GET.get('so_filtro') == '1' else consultar_avisos(request, ambiente, credencial)
    contexto = _contexto_avisos(request, ambiente, credencial, consulta=consulta, todos_prazos=todos_prazos)
    return render(request, 'judicial/processos/_avisos_por_tipo.html', contexto)


@require_POST
def abrir_prazo(request, pk):
    """Dá ciência no tribunal de um aviso "aguardando abertura", o que abre o prazo. Irreversível: a tela
    pede confirmação antes. Com escopo=processo, de todos os avisos pendentes do processo; senão, só deste.
    Volta ao Painel com o resultado numa mensagem.
    """
    ambiente = ambiente_de_trabalho(request)
    if ambiente is None:
        raise Http404('Sem ambiente de trabalho.')
    aviso = get_object_or_404(AvisoPendente, pk=pk, usuario=request.user, ambiente=ambiente, pendente=True)
    todos = request.POST.get('escopo') == 'processo' and bool(aviso.numero_processo)
    painel_url = reverse('painel:index')
    if not aviso.pode_abrir_prazo:
        messages.warning(request, 'O prazo deste aviso já foi aberto ou ele não aguarda abertura.')
        return redirect(painel_url)
    credencial = credencial_do_usuario(request, ambiente.sistema)
    senha_hash = senhas.obter(request, ambiente.sistema)
    if credencial is None or senha_hash is None:
        messages.warning(request, f'Informe a senha do {ambiente.sistema.nome} para abrir o prazo.')
        return redirect(painel_url)
    # Um clique duplo (ou "este aviso" e "todos" ao mesmo tempo) não pode virar duas chamadas ao tribunal
    # para o mesmo processo: a segunda falharia, porque os avisos já foram consumidos.
    trava = f'abrir-prazo:{request.user.pk}:{ambiente.pk}:{chave_do_processo(aviso)}'
    if not cache.add(trava, True, TRAVA_ABRIR_PRAZO):
        messages.info(request, 'Já há uma abertura de prazo em andamento neste processo.')
        return redirect(painel_url)
    numero = aviso.numero_processo_formatado or 'sem número'
    try:
        resultado, atingidos = avisos.abrir_prazo(request.user, aviso, credencial.login, senha_hash,
                                                  todos_do_processo=todos)
    except mni.ErroMNI as exc:
        messages.error(request, f'O prazo do processo {numero} não foi aberto: {exc}')
        return redirect(painel_url)
    finally:
        cache.delete(trava)
    if mni.falha_de_autenticacao(resultado):
        senhas.esquecer(request, ambiente.sistema)
        messages.error(request, 'O tribunal recusou a senha; informe-a de novo. O prazo não foi aberto.')
    elif not resultado.sucesso:
        detalhe = ' '.join(resultado.mensagens) or 'tente novamente em instantes.'
        messages.error(request, f'O tribunal não abriu o prazo do processo {numero}: {detalhe}')
    else:
        _mensagem_prazos_abertos(request, numero, atingidos, todos)
    return redirect(painel_url)


def _mensagem_prazos_abertos(request, numero, atingidos, todos):
    finais = sorted({timezone.localtime(a.data_final_prazo).date() for a in atingidos if a.data_final_prazo})
    sem_data = sum(1 for a in atingidos if not a.data_final_prazo)
    if not atingidos:  # por processo: o tribunal deu a ciência, mas nenhum aviso guardado aguardava abertura
        messages.warning(request, f'O tribunal registrou a ciência no processo {numero}. Confira a situação dos '
                                  'prazos no próprio sistema do tribunal.')
        return
    if finais:
        quantos = f'{len(atingidos) - sem_data} avisos' if todos and len(atingidos) - sem_data > 1 else ''
        datas = ', '.join(f'{d:%d/%m/%Y}' for d in finais)
        messages.success(request, f'Prazo aberto{f" em {quantos}" if quantos else ""} no processo {numero}. '
                                  f'Prazo final: {datas}.')
    if sem_data:
        # Ex.: usuário de serviço do eproc configurado para não abrir prazo na consulta do teor, ou prazo do DJEN.
        avisos_txt = f'{sem_data} aviso{"s" if sem_data > 1 else ""}' if todos else 'o aviso'
        messages.warning(request, f'Ciência registrada no processo {numero}, mas o tribunal não informou o prazo '
                                  f'final para {avisos_txt}. Confira a situação do prazo no próprio sistema do tribunal.')


def _contexto_avisos(request, ambiente, credencial, consulta=None, todos_prazos=None):
    """Contexto de _avisos_por_tipo.html. todos_prazos: o filtro da exibição; sem ele, a preferência guardada."""
    if todos_prazos is None:
        todos_prazos = avisos_todos_prazos(request.user)
    todos = list(avisos_guardados(request.user, ambiente).select_related('processo'))
    # O filtro vale para as seções e os totais. Os urgentes e o próximo prazo final usam todos os avisos: o
    # toggle não pode esconder um urgente nem o aviso de um prazo que está acabando.
    guardados = filtrar_por_prazo(todos, todos_prazos)
    secoes = separar_por_situacao(guardados, com_abertas=todos_prazos)
    urgentes = agrupar_urgentes(todos)
    # Todas as instâncias: cada aviso traz a sua (select_related), e cada cartão usa a do primeiro aviso do grupo.
    _resumir_processos([p.registro for g in [urgentes, *(g for s in secoes for g in s.grupos)] if g
                        for p in g.processos if p.registro])
    # Para o diálogo de abertura de prazo: quantos avisos de cada processo aguardam abertura.
    aguardando = Counter(a.numero_processo for a in todos if a.pode_abrir_prazo and a.numero_processo)
    for a in todos:
        a.aguardando_no_processo = aguardando.get(a.numero_processo, 0)
    return {
        'ambiente': ambiente, 'sistema': ambiente.sistema, 'credencial': credencial,
        'secoes': secoes, 'urgentes': urgentes,
        # Aba aberta na Fila de trabalho: a primeira etapa com avisos.
        'etapa_inicial': next((s.codigo for s in secoes if s.total_avisos), secoes[0].codigo),
        'total_avisos': len(guardados),
        'total_processos': len({chave_do_processo(a) for a in guardados}),
        'prazos': resumir_prazos(todos, timezone.localdate()),
        'audiencias': resumir_audiencias(todos, timezone.localdate()),
        'ultima_consulta': ultima_consulta(request.user, ambiente),
        'voltar_para': reverse('painel:index'),
        'pedir_senha': credencial is None or senhas.obter(request, ambiente.sistema) is None,  # a consulta pode mudar
        'todos_prazos': todos_prazos,
        **(consulta or {'novos': set()}),
    }
