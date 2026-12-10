"""Índice do processo (planos/sintese.md, S1.5): texto que vai no começo de toda chamada à LLM.

Estável byte a byte: o mesmo retrato dá o mesmo texto (sem horário de geração, datas no fuso do sistema,
ordem fixa), para o cache do provedor e o hash da execução. Respeita o sigilo (sintese/docs/0007):
documento bloqueado aparece só com o tipo; processo acima do teto, sem os nomes das partes nem os
complementos dos eventos (que podem trazê-los). Nomes de servidores e magistrados nos complementos
nunca entram (sintese/dados/indice.toml).
"""

import hashlib

from django.utils import timezone

from .models import DocumentoAnalisado
from .tabelas import complemento_omitido

Situacao = DocumentoAnalisado.Situacao

SITUACOES = {
    Situacao.PRONTO: 'texto disponível',
    Situacao.PARCIAL: 'texto parcial',
    Situacao.SEM_TEXTO: 'sem texto',
    Situacao.NAO_INGERIDO: 'não ingerido',
    Situacao.BLOQUEADO: 'sigiloso, não enviado',
}


def montar_indice(fonte, documentos, teto):
    """O texto do índice. `documentos`: os DocumentoAnalisado da execução."""
    processo_sigiloso = fonte.dados.nivel_sigilo is not None and fonte.dados.nivel_sigilo > teto
    linhas = [f'PROCESSO {fonte.dados.numero_formatado}']
    if fonte.dados.classe:
        linhas.append(f'Classe: {fonte.dados.classe}')
    if fonte.dados.orgao_julgador:
        linhas.append(f'Órgão julgador: {fonte.dados.orgao_julgador}')
    # Cada parte com o código do polo (planos/olhadinha.md, E1): o modelo se refere ao polo por ele. Processo acima
    # do teto: só os polos, sem os nomes.
    if processo_sigiloso:
        linhas.append('Partes: omitidas (processo sigiloso)')
        if polos := list(dict.fromkeys((p.polo, p.polo_descricao) for p in fonte.dados.partes)):
            linhas.append('Polos:')
            linhas.extend(f'- {codigo} · {descricao}' for codigo, descricao in polos)
    elif fonte.dados.partes:
        linhas.append('Partes:')
        linhas.extend(f'- {p.polo} · {p.polo_descricao}: {p.nome}' for p in fonte.dados.partes)

    por_evento = {}
    for d in sorted(documentos, key=lambda d: d.chave_ordem):
        por_evento.setdefault(d.evento, []).append(d)

    linhas.extend(['', 'EVENTOS (do mais antigo ao mais recente; citar documentos como [doc:<id>])'])
    for mv in fonte.movimentos:
        linhas.append(_evento(mv, processo_sigiloso, teto))
        linhas.extend(_documento(d) for d in por_evento.pop(mv.numero, []))
    for d in [d for docs in por_evento.values() for d in docs]:  # sem evento conhecido
        linhas.append(_documento(d))
    return '\n'.join(linhas) + '\n'


def hash_do_indice(texto):
    return hashlib.sha256(texto.encode('utf-8')).hexdigest()


def _data(valor):
    return timezone.localtime(valor).strftime('%d/%m/%Y %H:%M') if valor else 'sem data'


def _evento(mv, processo_sigiloso, teto):
    if mv.nivel_sigilo is not None and mv.nivel_sigilo > teto:
        return f'Evento {mv.numero} — {_data(mv.data_hora)} — evento sigiloso'
    texto = f'Evento {mv.numero} — {_data(mv.data_hora)} — {mv.descricao or "sem descrição"}'
    complementos = [c for c in mv.complementos if not complemento_omitido(c)]
    if complementos and not processo_sigiloso:
        texto += ' (' + '; '.join(complementos) + ')'
    return texto


def _documento(d):
    tipo = d.descricao or 'documento'
    if d.situacao == Situacao.BLOQUEADO:
        return f'  {d.numero_exibido} [doc:{d.id_documento}] {tipo} — {SITUACOES[d.situacao]}'
    nome = f'{d.rotulo} — {tipo}' if d.rotulo else tipo
    anexo = f', anexo de [doc:{d.id_principal}]' if d.id_principal else ''
    return f'  {d.numero_exibido} [doc:{d.id_documento}] {nome} ({SITUACOES[d.situacao]}{anexo})'
