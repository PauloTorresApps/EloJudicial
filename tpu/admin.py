"""Gerenciamento da TPU no admin (tpu/docs/0001): consulta dos itens, atualização a partir do SGT e ficha sob demanda.

Os dados vêm do CNJ e não são editados à mão: os cadastros são só de consulta.
"""

from django.contrib import admin, messages
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.html import format_html, format_html_join
from unfold.admin import ModelAdmin
from unfold.decorators import action

from . import arvore, sgt, sincronizacao
from .models import Complemento, Item, Sincronizacao


class SomenteConsulta:
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class AcoesDeAtualizacao:
    """Botões "Atualizar TPU", "Forçar atualização" e "Versão no CNJ", nas listas de itens e de sincronizações."""

    actions_list = ['atualizar_tpu', 'forcar_atualizacao', 'versao_no_cnj']

    def _iniciar(self, request, forcar):
        try:
            sincronizacao.iniciar(request.user, forcar=forcar)
        except sincronizacao.SincronizacaoEmAndamento as exc:
            self.message_user(request, str(exc), messages.WARNING)
        else:
            self.message_user(request, 'Atualização da TPU iniciada em segundo plano. Acompanhe o resultado em '
                                       '"Sincronizações com o CNJ".', messages.SUCCESS)
        return HttpResponseRedirect(reverse('admin:tpu_sincronizacao_changelist'))

    @action(description='Atualizar TPU', icon='sync', permissions=['atualizar'])
    def atualizar_tpu(self, request):
        return self._iniciar(request, forcar=False)

    @action(description='Forçar atualização', icon='cloud_download', permissions=['atualizar'])
    def forcar_atualizacao(self, request):
        return self._iniciar(request, forcar=True)

    @action(description='Versão no CNJ', icon='event', permissions=['atualizar'])
    def versao_no_cnj(self, request):
        guardada = sincronizacao.versao_guardada()
        try:
            no_cnj = sgt.data_ultima_versao()
        except sgt.ErroSGT as exc:
            self.message_user(request, f'Versão não consultada: {exc}', messages.ERROR)
        else:
            if guardada == no_cnj:
                self.message_user(request, f'A TPU do EloJudicial já está na versão do CNJ ({no_cnj:%d/%m/%Y}).',
                                  messages.SUCCESS)
            else:
                atual = f'{guardada:%d/%m/%Y}' if guardada else 'só a carga inicial'
                self.message_user(request, f'O CNJ publicou a versão de {no_cnj:%d/%m/%Y}; a do EloJudicial é '
                                           f'{atual}. Use "Atualizar TPU".', messages.WARNING)
        return HttpResponseRedirect(request.META.get('HTTP_REFERER') or reverse('admin:tpu_item_changelist'))

    def has_atualizar_permission(self, request, obj=None):
        """Atualizar e consultar fichas fazem requisições ao CNJ: só administradores."""
        return request.user.is_superuser


class ComFichaFilter(admin.SimpleListFilter):
    title = 'ficha'
    parameter_name = 'ficha'

    def lookups(self, request, model_admin):
        return [('sim', 'Consultada'), ('nao', 'Não consultada')]

    def queryset(self, request, queryset):
        if self.value() == 'sim':
            return queryset.filter(ficha_consultada_em__isnull=False)
        if self.value() == 'nao':
            return queryset.filter(ficha_consultada_em__isnull=True)
        return queryset


class NaTpuFilter(admin.SimpleListFilter):
    title = 'na TPU atual'
    parameter_name = 'na_tpu'

    def lookups(self, request, model_admin):
        return [('sim', 'Sim'), ('nao', 'Fora da TPU')]

    def queryset(self, request, queryset):
        if self.value() == 'sim':
            return queryset.filter(removido_em__isnull=True)
        if self.value() == 'nao':
            return queryset.filter(removido_em__isnull=False)
        return queryset


@admin.register(Item)
class ItemAdmin(AcoesDeAtualizacao, SomenteConsulta, ModelAdmin):
    list_display = ['codigo', 'nome', 'tabela', 'codigo_pai', 'situacao', 'tem_ficha', 'na_tpu']
    list_display_links = ['codigo', 'nome']
    list_filter = ['tabela', 'situacao', ComFichaFilter, NaTpuFilter]
    search_fields = ['=codigo', 'nome', 'glossario']
    list_per_page = 100
    actions_detail = ['consultar_ficha']
    fieldsets = [
        (None, {'fields': ['tabela', 'codigo', 'nome', 'caminho', 'filhos', 'glossario', 'removido_em']}),
        ('Ficha do CNJ (consultada sob demanda)', {'fields': [
            'situacao', 'dispositivo_legal', 'artigo', 'texto', 'ficha_tabela', 'ficha_versao_tpu',
            'ficha_consultada_em', 'complementos']}),
    ]
    readonly_fields = ['tabela', 'codigo', 'nome', 'caminho', 'filhos', 'glossario', 'removido_em', 'situacao',
                       'dispositivo_legal', 'artigo', 'texto', 'ficha_tabela', 'ficha_versao_tpu',
                       'ficha_consultada_em', 'complementos']

    @admin.display(description='ficha', boolean=True)
    def tem_ficha(self, obj):
        return obj.ficha_consultada_em is not None

    @admin.display(description='na TPU', boolean=True)
    def na_tpu(self, obj):
        return obj.removido_em is None

    @admin.display(description='caminho na árvore')
    def caminho(self, obj):
        cadeia = list(reversed(arvore.ancestrais(obj.tabela, obj.codigo)))
        nomes = arvore.nomes(obj.tabela)
        return format_html_join(' › ', '{} ({})', ((nomes.get(c, '?'), c) for c in cadeia)) or '—'

    @admin.display(description='filhos')
    def filhos(self, obj):
        filhos = Item.objects.filter(tabela=obj.tabela, codigo_pai=obj.codigo).order_by('codigo')
        if not filhos:
            return '—'
        return format_html_join(format_html('<br>'), '<a href="{}">{} - {}</a>', (
            (reverse('admin:tpu_item_change', args=[f.pk]), f.codigo, f.nome) for f in filhos))

    @admin.display(description='ficha completa')
    def ficha_tabela(self, obj):
        if not obj.ficha:
            return 'Não consultada. Use "Consultar ficha no CNJ".'
        return format_html('<table>{}</table>', format_html_join(
            '', '<tr><th style="text-align:left;padding-right:1em">{}</th><td>{}</td></tr>',
            sorted(obj.ficha.items())))

    @admin.display(description='complementos')
    def complementos(self, obj):
        if obj.tabela != 'M':
            return '—'
        usados = [c for c in Complemento.objects.all() if obj.codigo in c.movimentos]
        return format_html_join(format_html('<br>'), '<a href="{}">{}</a>', (
            (reverse('admin:tpu_complemento_change', args=[c.pk]), c.descricao) for c in usados)) or '—'

    @action(description='Consultar ficha no CNJ', icon='description', permissions=['atualizar'])
    def consultar_ficha(self, request, object_id):
        item = get_object_or_404(Item, pk=object_id)
        try:
            sincronizacao.consultar_ficha(item, forcar=True)
        except sgt.ErroSGT as exc:
            self.message_user(request, f'Ficha não consultada: {exc}', messages.ERROR)
        else:
            self.message_user(request, f'Ficha do código {item.codigo} atualizada.', messages.SUCCESS)
        return HttpResponseRedirect(reverse('admin:tpu_item_change', args=[object_id]))


@admin.register(Complemento)
class ComplementoAdmin(SomenteConsulta, ModelAdmin):
    list_display = ['descricao', 'seq_complemento', 'seq_tipo_complemento', 'total_valores', 'total_movimentos']
    search_fields = ['descricao', 'observacao']
    readonly_fields = ['seq_complemento', 'seq_tipo_complemento', 'descricao', 'observacao', 'valores_lista',
                       'movimentos_lista']
    exclude = ['valores', 'movimentos']

    @admin.display(description='valores')
    def total_valores(self, obj):
        return len(obj.valores)

    @admin.display(description='movimentos')
    def total_movimentos(self, obj):
        return len(obj.movimentos)

    @admin.display(description='valores tabelados')
    def valores_lista(self, obj):
        return format_html_join(format_html('<br>'), '{} ({})', ((d, c) for c, d in obj.valores)) or '—'

    @admin.display(description='movimentos que o usam')
    def movimentos_lista(self, obj):
        itens = Item.objects.filter(tabela='M', codigo__in=obj.movimentos).order_by('codigo')
        return format_html_join(format_html('<br>'), '<a href="{}">{} - {}</a>', (
            (reverse('admin:tpu_item_change', args=[i.pk]), i.codigo, i.nome) for i in itens)) or '—'


@admin.register(Sincronizacao)
class SincronizacaoAdmin(AcoesDeAtualizacao, SomenteConsulta, ModelAdmin):
    list_display = ['iniciada_em', 'situacao', 'versao', 'resumo', 'forcada', 'usuario']
    list_filter = ['situacao']
    readonly_fields = ['iniciada_em', 'concluida_em', 'situacao', 'versao', 'forcada', 'usuario', 'resumo', 'erro']
    exclude = ['contagens']

    @admin.display(description='resultado')
    def resumo(self, obj):
        if obj.erro:
            return obj.erro
        partes = []
        for chave, rotulo in (('M', 'movimentos'), ('C', 'classes'), ('A', 'assuntos')):
            if c := obj.contagens.get(chave):
                partes.append(f'{c["total"]} {rotulo} ({c["novos"]} novos, {c["alterados"]} alterados, '
                              f'{c["removidos"]} fora da TPU)')
        if c := obj.contagens.get('complementos'):
            partes.append(f'{c["total"]} complementos')
        return '; '.join(partes) or '—'
