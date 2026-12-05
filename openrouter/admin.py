import json
from datetime import timedelta
from decimal import Decimal

from django.contrib import admin, messages
from django.db.models import Count
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import number_format
from django.utils.html import format_html, format_html_join
from unfold.admin import ModelAdmin, TabularInline
from unfold.decorators import action

from . import catalogo, cliente, servico
from .models import Geracao, Modelo, ModeloReserva, Perfil

MILHAO = Decimal(1_000_000)


def usd(valor, casas=2):
    return '—' if valor is None else f'US$ {number_format(valor, casas, force_grouping=True)}'


def usd_por_milhao(preco):
    """Preço por token → por milhão de tokens, como o OpenRouter exibe."""
    return '—' if preco is None else ('grátis' if preco == 0 else usd(preco * MILHAO))


def tokens(valor):
    return '—' if valor is None else number_format(valor, force_grouping=True)


class GratuitoFilter(admin.SimpleListFilter):
    title = 'preço'
    parameter_name = 'preco'

    def lookups(self, request, model_admin):
        return [('gratis', 'Gratuitos'), ('pagos', 'Pagos')]

    def queryset(self, request, queryset):
        if self.value() == 'gratis':
            return queryset.gratuitos()
        if self.value() == 'pagos':
            return queryset.exclude(pk__in=Modelo.objects.gratuitos())
        return queryset


class AutorFilter(admin.SimpleListFilter):
    """Empresa do modelo: a parte do identificador antes da barra (openai, anthropic, google...)."""

    title = 'autor'
    parameter_name = 'autor'

    def lookups(self, request, model_admin):
        autores = {i.split('/', 1)[0] for i in Modelo.objects.values_list('identificador', flat=True) if '/' in i}
        return [(a, a) for a in sorted(autores)]

    def queryset(self, request, queryset):
        return queryset.filter(identificador__startswith=f'{self.value()}/') if self.value() else queryset


@admin.register(Modelo)
class ModeloAdmin(ModelAdmin):
    list_display = ['identificador', 'nome', 'contexto_fmt', 'entrada_fmt', 'saida_fmt', 'modalidade',
                    'habilitado', 'disponivel']
    list_filter = ['habilitado', 'disponivel', GratuitoFilter, AutorFilter, 'modalidade']
    search_fields = ['identificador', 'nome', 'descricao']
    list_per_page = 50
    actions = ['liberar', 'bloquear']
    actions_list = ['sincronizar_catalogo', 'situacao_da_conta']
    actions_detail = ['consultar_provedores']
    fieldsets = [
        (None, {'fields': ['identificador', 'nome', 'habilitado', 'disponivel', 'descricao']}),
        ('Capacidades', {'fields': ['contexto', 'max_tokens_saida', 'modalidade', 'modalidades_entrada',
                                    'modalidades_saida', 'parametros_lista', 'moderado']}),
        ('Preços (por milhão de tokens)', {'fields': ['entrada_fmt', 'saida_fmt', 'preco_requisicao',
                                                      'preco_imagem']}),
        ('Provedores', {'fields': ['provedores_tabela', 'provedores_atualizados_em']}),
        ('OpenRouter', {'classes': ['collapse'], 'fields': [
            'slug_canonico', 'publicado_em', 'expira_em', 'sincronizado_em', 'dados_json']}),
    ]

    def get_readonly_fields(self, request, obj=None):
        # Tudo vem do OpenRouter; só a liberação de uso é decidida aqui.
        return [c for secao in self.fieldsets for c in secao[1]['fields'] if c != 'habilitado']

    def get_queryset(self, request):
        # O JSON bruto e os provedores só aparecem no detalhe (carregados lá, sob demanda).
        return super().get_queryset(request).defer('dados', 'provedores')

    def has_add_permission(self, request):
        return False  # os modelos entram pela sincronização do catálogo

    @admin.display(description='contexto', ordering='contexto')
    def contexto_fmt(self, obj):
        return tokens(obj.contexto)

    @admin.display(description='entrada (US$/M tokens)', ordering='preco_entrada')
    def entrada_fmt(self, obj):
        return usd_por_milhao(obj.preco_entrada)

    @admin.display(description='saída (US$/M tokens)', ordering='preco_saida')
    def saida_fmt(self, obj):
        return usd_por_milhao(obj.preco_saida)

    @admin.display(description='parâmetros suportados')
    def parametros_lista(self, obj):
        return ', '.join(obj.parametros_suportados) or '—'

    @admin.display(description='dados do OpenRouter')
    def dados_json(self, obj):
        return format_html('<pre style="white-space: pre-wrap">{}</pre>',
                           json.dumps(obj.dados, indent=2, ensure_ascii=False))

    @admin.display(description='provedores')
    def provedores_tabela(self, obj):
        if not obj.provedores:
            return 'Não consultados. Use "Consultar provedores", no alto da página.'
        # Cada item é um endpoint do GET /models/{id}/endpoints, como a API devolve.
        linhas = format_html_join('', '<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>', (
            (e.get('provider_name') or e.get('name'), tokens(e.get('context_length')),
             usd_por_milhao(cliente.decimal((e.get('pricing') or {}).get('prompt'))),
             usd_por_milhao(cliente.decimal((e.get('pricing') or {}).get('completion'))),
             e.get('quantization') or '—',
             '—' if e.get('uptime_last_30m') is None else f'{e["uptime_last_30m"]:.1f}%')
            for e in obj.provedores
        ))
        return format_html(
            '<table class="w-full text-sm"><thead><tr><th class="text-left">provedor</th><th>contexto</th>'
            '<th>entrada/M</th><th>saída/M</th><th>quantização</th><th>uptime 30 min</th></tr></thead>'
            '<tbody>{}</tbody></table>', linhas)

    @admin.action(description='Liberar para uso')
    def liberar(self, request, queryset):
        n = queryset.update(habilitado=True)
        self.message_user(request, f'{n} modelos liberados para uso.', messages.SUCCESS)

    @admin.action(description='Bloquear o uso')
    def bloquear(self, request, queryset):
        em_uso = (Perfil.objects.filter(ativo=True, modelo__in=queryset)
                  .values_list('chave', flat=True))
        n = queryset.update(habilitado=False)
        self.message_user(request, f'{n} modelos bloqueados.', messages.SUCCESS)
        if em_uso:
            self.message_user(request, 'Estes perfis ativos ficaram sem o modelo principal: '
                              + ', '.join(em_uso), messages.WARNING)

    @action(description='Sincronizar catálogo', icon='sync', permissions=['change'])
    def sincronizar_catalogo(self, request):
        try:
            resultado = catalogo.sincronizar_modelos()
        except cliente.ErroOpenRouter as exc:
            self.message_user(request, f'Catálogo não sincronizado: {exc}', messages.ERROR)
        else:
            nivel = messages.WARNING if resultado.perfis_afetados else messages.SUCCESS
            self.message_user(request, f'Catálogo sincronizado: {resultado}', nivel)
        return HttpResponseRedirect(reverse('admin:openrouter_modelo_changelist'))

    @action(description='Situação da conta', icon='account_balance_wallet')
    def situacao_da_conta(self, request):
        for nivel, texto in situacao_da_conta():
            self.message_user(request, texto, nivel)
        return HttpResponseRedirect(reverse('admin:openrouter_modelo_changelist'))

    @action(description='Consultar provedores', icon='hub', permissions=['change'])
    def consultar_provedores(self, request, object_id):
        modelo = get_object_or_404(Modelo, pk=object_id)
        try:
            provedores = catalogo.atualizar_provedores(modelo)
        except cliente.ErroOpenRouter as exc:
            self.message_user(request, f'Provedores não consultados: {exc}', messages.ERROR)
        else:
            self.message_user(request, f'{len(provedores)} provedores servem {modelo}.', messages.SUCCESS)
        return HttpResponseRedirect(reverse('admin:openrouter_modelo_change', args=[object_id]))


def situacao_da_conta():
    """Mensagens (nível, texto) com o uso e o limite da chave e, com a chave de gestão, os créditos."""
    try:
        chave = cliente.chave_atual()
    except cliente.ErroOpenRouter as exc:
        return [(messages.ERROR, f'Chave não consultada: {exc}')]
    def v(nome):
        return cliente.decimal(chave.get(nome))
    limite = ('sem limite' if chave.get('limit') is None else
              f'limite {usd(v("limit"))}' + (f' ({chave["limit_reset"]})' if chave.get('limit_reset') else '')
              + f', restam {usd(v("limit_remaining"))}')
    resultado = [(messages.INFO,
                  f'Chave {chave.get("label", "")}: uso total {usd(v("usage"))} (hoje {usd(v("usage_daily"))}, '
                  f'semana {usd(v("usage_weekly"))}, mês {usd(v("usage_monthly"))}); {limite}.'
                  + (' Conta no nível gratuito.' if chave.get('is_free_tier') else ''))]
    try:
        cred = cliente.creditos()
    except cliente.ChaveAusente:
        pass
    except cliente.ErroOpenRouter as exc:
        resultado.append((messages.WARNING, f'Créditos não consultados: {exc}'))
    else:
        comprados, usados = cliente.decimal(cred.get('total_credits')), cliente.decimal(cred.get('total_usage'))
        saldo = comprados - usados if comprados is not None and usados is not None else None
        resultado.append((messages.INFO, f'Créditos da conta: comprados {usd(comprados)}, usados {usd(usados)}, '
                                         f'saldo {usd(saldo)}.'))
    return resultado


class ModeloReservaInline(TabularInline):
    model = ModeloReserva
    fields = ['ordem', 'modelo']
    autocomplete_fields = ['modelo']
    extra = 0
    tab = True


@admin.register(Perfil)
class PerfilAdmin(ModelAdmin):
    list_display = ['chave', 'descricao', 'modelo', 'total_reservas', 'situacao_modelo', 'ativo']
    list_filter = ['ativo', 'negar_coleta_dados', 'somente_zdr']
    search_fields = ['chave', 'descricao', 'modelo__identificador']
    list_select_related = ['modelo']
    autocomplete_fields = ['modelo']
    readonly_fields = ['criado_em', 'atualizado_em', 'uso_30_dias']
    inlines = [ModeloReservaInline]
    actions_detail = ['testar']
    fieldsets = [
        (None, {'fields': ['chave', 'descricao', 'modelo', 'ativo']}),
        ('Requisição', {'fields': ['prompt_sistema', 'temperatura', 'max_tokens', 'parametros_extras']}),
        ('Provedores', {'fields': ['ordenar_provedores', 'ordem_provedores', 'ignorar_provedores',
                                   'permitir_outros_provedores', 'negar_coleta_dados', 'somente_zdr']}),
        ('Uso', {'fields': ['uso_30_dias', 'criado_em', 'atualizado_em']}),
    ]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(n_reservas=Count('reservas'))

    @admin.display(description='reservas', ordering='n_reservas')
    def total_reservas(self, obj):
        return obj.n_reservas

    @admin.display(description='modelo utilizável', boolean=True)
    def situacao_modelo(self, obj):
        return obj.modelo.utilizavel

    @admin.display(description='últimos 30 dias')
    def uso_30_dias(self, obj):
        if not obj.pk:
            return '—'
        return resumo_de_uso(obj.geracoes.filter(criado_em__gte=timezone.now() - timedelta(days=30)))

    @action(description='Testar perfil', icon='play_arrow', permissions=['change'])
    def testar(self, request, object_id):
        perfil = get_object_or_404(Perfil, pk=object_id)
        try:
            resposta = servico.completar(perfil, 'Responda apenas com a palavra: ok', usuario=request.user,
                                         origem='admin:teste')
        except cliente.ErroOpenRouter as exc:
            self.message_user(request, f'O teste falhou: {exc}', messages.ERROR)
        else:
            g = resposta.geracao
            self.message_user(request, f'Resposta: "{resposta.texto.strip()[:200]}". Modelo {g.modelo_usado}, '
                              f'provedor {g.provedor or "—"}, {g.duracao_ms} ms, custo {usd(g.custo, 6)}.',
                              messages.SUCCESS)
        return HttpResponseRedirect(reverse('admin:openrouter_perfil_change', args=[object_id]))


@admin.register(Geracao)
class GeracaoAdmin(ModelAdmin):
    list_display = ['criado_em', 'perfil', 'origem', 'modelo_usado_fmt', 'provedor', 'tokens_fmt', 'custo_fmt',
                    'duracao_ms', 'sucesso']
    # Sem filtro por provedor/modelo (SELECT DISTINCT na tabela toda a cada página): a busca cobre os dois.
    list_filter = ['sucesso', 'perfil']
    search_fields = ['id_geracao', 'modelo_solicitado', 'modelo_usado', 'provedor', 'origem', 'erro']
    list_select_related = ['perfil']
    date_hierarchy = 'criado_em'
    actions_list = ['resumo_do_uso']
    actions_detail = ['atualizar_estatisticas']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description='modelo', ordering='modelo_usado')
    def modelo_usado_fmt(self, obj):
        return obj.modelo_usado or obj.modelo_solicitado

    @admin.display(description='tokens (entrada/saída)')
    def tokens_fmt(self, obj):
        return f'{tokens(obj.tokens_entrada)} / {tokens(obj.tokens_saida)}'

    @admin.display(description='custo', ordering='custo')
    def custo_fmt(self, obj):
        return usd(obj.custo, 6)

    @action(description='Resumo do uso', icon='summarize')
    def resumo_do_uso(self, request):
        agora = timezone.localtime()
        for titulo, desde in [('Hoje', agora.replace(hour=0, minute=0, second=0, microsecond=0)),
                              ('Últimos 30 dias', agora - timedelta(days=30))]:
            self.message_user(request, f'{titulo}: {resumo_de_uso(Geracao.objects.filter(criado_em__gte=desde))}',
                              messages.INFO)
        return HttpResponseRedirect(reverse('admin:openrouter_geracao_changelist'))

    @action(description='Atualizar pelo OpenRouter', icon='sync')
    def atualizar_estatisticas(self, request, object_id):
        geracao = get_object_or_404(Geracao, pk=object_id)
        try:
            servico.atualizar_estatisticas(geracao)
        except cliente.ErroOpenRouter as exc:
            self.message_user(request, f'Estatísticas não obtidas: {exc}', messages.ERROR)
        else:
            self.message_user(request, 'Estatísticas atualizadas pelo OpenRouter.', messages.SUCCESS)
        return HttpResponseRedirect(reverse('admin:openrouter_geracao_change', args=[object_id]))


def resumo_de_uso(geracoes):
    uso = geracoes.resumo()
    return (f'{uso["n"]} gerações ({uso["falhas"]} com erro), {tokens(uso["entrada"])} tokens de entrada, '
            f'{tokens(uso["saida"])} de saída, custo {usd(uso["custo"], 4)}')
