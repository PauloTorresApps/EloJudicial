"""Apresentação da síntese na tela (planos/sintese.md, S9), sem LLM e sem dependência nova.

A síntese é Markdown do próprio template (sintese/templates/sintese/sintese.md) ou editado pelo usuário: o
conversor cobre só o subconjunto usado (títulos, listas, negrito, parágrafos) e escapa todo o HTML antes.
Cada citação "[evento 8.1, 0008_001_DECDESPA1]" vira link para o texto extraído (ou o original) do
arquivo ingerido, pelas views da ingestão, que conferem o dono.
"""

import difflib
import re

from django.urls import reverse
from django.utils.html import escape
from django.utils.safestring import mark_safe

from .models import DocumentoAnalisado
from . import montagem
from .montagem import nome_do_arquivo

CITACAO_LEGIVEL = re.compile(r'\[evento ([0-9.?]+), ([^\]\s]+)\]')
_NEGRITO = re.compile(r'\*\*(.+?)\*\*')
_LINK = 'text-primary-600 underline decoration-dotted hover:text-primary-700 dark:text-primary-500'


def _links(execucao):
    """{(número exibido, nome do arquivo): url} dos documentos com arquivo ingerido."""
    links = {}
    for d in execucao.documentos.all():
        if d.arquivo_id:
            nome = 'ingestao:texto' if d.situacao in DocumentoAnalisado.COM_TEXTO else 'ingestao:original'
            links[d.numero_exibido, nome_do_arquivo(d)] = reverse(nome, args=[d.arquivo_id])
    return links


def _linha(texto, links):
    """Uma linha já escapada, com negrito e citações."""
    texto = _NEGRITO.sub(r'<strong class="text-important">\1</strong>', texto)

    def citar(m):
        url = links.get((m.group(1), m.group(2)))
        rotulo = f'evento {m.group(1)}, {m.group(2)}'
        if url:
            return f'[<a href="{url}" target="_blank" rel="noopener" class="{_LINK}">{rotulo}</a>]'
        return f'<span class="text-subtle" title="Documento não ingerido">[{rotulo}]</span>'
    return CITACAO_LEGIVEL.sub(citar, texto)


def legivel(markdown, execucao):
    """O Markdown sem [doc:<id>] (versões gravadas antes da troca na montagem ainda os têm): nunca mostrar o id."""
    return montagem.legivel(markdown, list(execucao.documentos.all()))


def html(markdown, execucao):
    """O HTML da síntese (seguro: o texto é escapado antes de qualquer marcação)."""
    links = _links(execucao)
    markdown = legivel(markdown, execucao)
    partes, lista, paragrafo = [], [], []

    def fechar():
        if lista:
            partes.append('<ul class="flex flex-col gap-1 list-disc mb-3 pl-6">' + ''.join(lista) + '</ul>')
            lista.clear()
        if paragrafo:
            partes.append('<p class="mb-3 leading-relaxed">' + ' '.join(paragrafo) + '</p>')
            paragrafo.clear()

    titulos = {'# ': ('h2', 'font-semibold mb-3 text-important text-xl'),
               '## ': ('h3', 'border-b border-base-200 font-semibold mb-3 mt-6 pb-1 text-important text-lg dark:border-base-800'),
               '### ': ('h4', 'font-semibold mb-2 mt-4 text-important')}
    for bruta in markdown.splitlines():
        linha = escape(bruta.rstrip())
        marcador = next((m for m in ('### ', '## ', '# ') if bruta.startswith(m)), None)
        if marcador:
            fechar()
            tag, classes = titulos[marcador]
            partes.append(f'<{tag} class="{classes}">{_linha(linha[len(marcador):], links)}</{tag}>')
        elif bruta.startswith('- '):
            if paragrafo:
                fechar()
            lista.append(f'<li>{_linha(linha[2:], links)}</li>')
        elif not bruta.strip():
            fechar()
        else:
            if lista:
                fechar()
            paragrafo.append(_linha(linha, links))
    fechar()
    return mark_safe('\n'.join(partes))


def diferencas(anterior, atual):
    """[(tipo, linha)] linha a linha: 'igual', 'removida' ou 'incluida' (para o diff entre versões)."""
    tipos = {' ': 'igual', '-': 'removida', '+': 'incluida'}
    return [(tipos[linha[0]], linha[2:]) for linha in difflib.ndiff(anterior.splitlines(), atual.splitlines())
            if linha[0] in tipos]
