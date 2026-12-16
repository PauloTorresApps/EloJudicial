"""Retrato do processo numa execução (planos/sintese.md, S1.3 e S1.4): um DocumentoAnalisado por documento,
na ordem do processo, um MovimentoAnalisado por evento e os alertas de numeração, integridade, sigilo e cobertura.

Determinístico (regra R1): a ordem dos eventos vem dos metadados do tribunal (judicial/docs/0007). Dentro de um
evento, a ordem dos documentos é avaliada depois pelo modelo de IA (sintese.ordenacao, sintese/docs/0048); daqui
saem o que vai a ele (eventos_a_ordenar, bloco_do_evento) e a reindexação com a resposta (aplicar_ordens).
"""

import hashlib
import re

from django.db import transaction
from django.db.models import F

from . import fonte as _fonte
from .fonte import formatar_numero_processo
from .comum import numero_exibido
from .esquemas import VERSAO_ORDEM_DO_EVENTO
from .models import Alerta, DocumentoAnalisado, Execucao, MovimentoAnalisado, OrdemDoEvento
from .tabelas import eventos_referidos, marcacao, natureza_do_documento
from .unidades import montar_texto

Situacao = DocumentoAnalisado.Situacao
Nivel = Alerta.Nivel

# Alertas de conferência da numeração (judicial.mni.comum.conferir_numeracao) e o seu nível.
NIVEIS_DA_NUMERACAO = {
    'lacuna_na_numeracao': Nivel.INFO,
    'numeracao_nao_oficial': Nivel.AVISO,
    'ordinal_ambiguo': Nivel.INFO,
}


def acima_do_teto(nivel_sigilo, teto):
    """O documento não pode ir ao provedor: nível acima do teto, ou ausente (falha fechada, sintese/docs/0007)."""
    return nivel_sigilo is None or nivel_sigilo > teto


def montar_retrato(execucao, fonte):
    """Grava o retrato e os alertas da execução a partir da Fonte (sintese/fonte.py). Idempotente por execução."""
    if execucao.documentos.exists():
        return
    teto = execucao.teto_sigilo
    usuario = execucao.sintese.usuario
    estatisticas = _fonte.estatisticas_das_paginas(
        usuario, [d.ocorrencia.arquivo_id for d in fonte.documentos if d.ocorrencia])
    documentos, alertas = [], []

    for posicao, d in enumerate(fonte.documentos, start=1):
        oc = d.ocorrencia
        natureza, nivel_natureza = natureza_do_documento(d.descricao)
        if acima_do_teto(d.nivel_sigilo, teto):
            situacao = Situacao.BLOQUEADO
        elif oc is None:
            situacao = Situacao.NAO_INGERIDO
        else:
            situacao = oc.situacao
        paginas, qualidade = estatisticas.get(oc.arquivo_id, (0, None)) if oc else (0, None)
        documentos.append(DocumentoAnalisado(
            execucao=execucao, id_documento=d.id_documento, id_principal=d.id_principal,
            id_movimento=d.id_movimento, arquivo_id=oc.arquivo_id if oc else None, sha256=oc.sha256 if oc else '',
            tipo_codigo=d.tipo_codigo, tipo_local=d.tipo_local, rotulo=d.rotulo, descricao=d.descricao,
            natureza=natureza, data_hora=d.data_hora, mimetype=d.mimetype, nivel_sigilo=d.nivel_sigilo,
            evento=d.evento, sequencia=d.sequencia, chave_ordem=posicao, situacao=situacao, paginas=paginas,
            qualidade_media=qualidade,
        ))
        alertas.extend(_alertas_do_documento(execucao, d, natureza, nivel_natureza))

    alertas.extend(_alertas_de_sigilo(execucao, fonte, teto))
    alertas.extend(Alerta(execucao=execucao, regra=regra, nivel=NIVEIS_DA_NUMERACAO.get(regra, Nivel.INFO),
                          mensagem=mensagem)
                   for regra, mensagem in fonte.alertas_numeracao)
    alertas.extend(_documentos_excluidos(execucao, fonte))
    if fonte.vinculados:
        lista = '; '.join(f'{formatar_numero_processo(n)} ({v or "vínculo não informado"})' for n, v in fonte.vinculados)
        alertas.append(Alerta(execucao=execucao, regra='autos_apartados', nivel=Nivel.INFO,
                              mensagem=f'{len(fonte.vinculados)} processo(s) vinculado(s), cujos documentos não '
                                       f'entram nesta síntese: {lista}.'))

    movimentos = [
        MovimentoAnalisado(
            execucao=execucao, numero=mv.numero, id_movimento=mv.id_movimento, data_hora=mv.data_hora,
            descricao=mv.descricao[:500], codigo_nacional=mv.codigo_nacional,
            codigo_pai_nacional=mv.codigo_pai_nacional, codigo_local=mv.codigo_local, nivel_sigilo=mv.nivel_sigilo,
            eventos_referidos=[n for n in eventos_referidos(mv.complementos) if n < mv.numero],
            marcado_para=marcado_para, local_marcado=local,
        )
        for mv in fonte.movimentos
        for marcado_para, local in [marcacao(mv.complementos)]
    ]

    with transaction.atomic():
        DocumentoAnalisado.objects.bulk_create(documentos)
        MovimentoAnalisado.objects.bulk_create(movimentos)
        Alerta.objects.bulk_create(alertas)


def _alertas_do_documento(execucao, d, natureza, nivel_natureza):
    oc = d.ocorrencia
    if natureza and oc is None:
        yield Alerta(execucao=execucao, regra='decisao_nao_ingerida', nivel=nivel_natureza,
                     documentos=[d.id_documento],
                     mensagem=f'Evento {numero_exibido(d.evento, d.sequencia)}: {d.descricao.lower() or "ato decisório"} '
                              'não ingerido; a síntese não o considera.')
    if oc is None:
        return
    if (oc.evento, oc.sequencia) != (d.evento, d.sequencia):
        yield Alerta(execucao=execucao, regra='numeracao_mudou', nivel=Nivel.INFO, documentos=[d.id_documento],
                     mensagem=f'O arquivo foi gravado como evento {numero_exibido(oc.evento, oc.sequencia)}; '
                              f'a numeração atual é {numero_exibido(d.evento, d.sequencia)}.')
    if d.algoritmo_hash.upper().replace('-', '') == 'SHA256' and d.hash and d.hash.lower() != oc.sha256.lower():
        yield Alerta(execucao=execucao, regra='integridade_divergente', nivel=Nivel.ERRO, documentos=[d.id_documento],
                     mensagem=f'Evento {numero_exibido(d.evento, d.sequencia)}: o arquivo baixado não confere com o '
                              'hash informado pelo tribunal (corrompido ou trocado). Ingira de novo.')


def _alertas_de_sigilo(execucao, fonte, teto):
    bloqueados = [d for d in fonte.documentos if d.nivel_sigilo is not None and d.nivel_sigilo > teto]
    sem_nivel = [d for d in fonte.documentos if d.nivel_sigilo is None]
    if bloqueados:
        yield Alerta(execucao=execucao, regra='bloqueado_por_sigilo', nivel=Nivel.AVISO,
                     documentos=[d.id_documento for d in bloqueados],
                     mensagem=f'{len(bloqueados)} documento(s) com nível de sigilo acima de {teto} não serão '
                              'enviados ao modelo de IA: ' + _lista(bloqueados) + '.')
    if sem_nivel:
        yield Alerta(execucao=execucao, regra='sigilo_nao_informado', nivel=Nivel.AVISO,
                     documentos=[d.id_documento for d in sem_nivel],
                     mensagem=f'{len(sem_nivel)} documento(s) sem nível de sigilo informado pelo tribunal não serão '
                              'enviados ao modelo de IA: ' + _lista(sem_nivel) + '.')
    if fonte.dados.nivel_sigilo is not None and fonte.dados.nivel_sigilo > teto:
        yield Alerta(execucao=execucao, regra='bloqueado_por_sigilo', nivel=Nivel.AVISO,
                     mensagem=f'O processo tem nível de sigilo {fonte.dados.nivel_sigilo}: os nomes das partes não '
                              'serão enviados ao modelo de IA.')


def _documentos_excluidos(execucao, fonte):
    """Documentos da execução anterior que o tribunal não informa mais."""
    anterior = (execucao.sintese.execucoes.exclude(pk=execucao.pk).filter(pk__lt=execucao.pk)
                .filter(documentos__isnull=False).order_by('-pk').first())
    if anterior is None:
        return
    atuais = {d.id_documento for d in fonte.documentos}
    for d in anterior.documentos.exclude(id_documento__in=atuais):
        yield Alerta(execucao=execucao, regra='documento_excluido_pelo_tribunal', nivel=Nivel.AVISO,
                     documentos=[d.id_documento],
                     mensagem=f'O documento do evento {d.numero_exibido} da síntese anterior não consta mais no '
                              'processo (excluído pelo tribunal ou sigiloso para esta credencial).')


def _lista(documentos):
    return ', '.join(numero_exibido(d.evento, d.sequencia) for d in documentos)


# --- ordem dos documentos de cada evento (sintese/docs/0048) --------------------------------------

# Provisório: quanto de cada documento vai ao modelo para ordenar o evento. O documento curto vai inteiro; o longo,
# o começo (cabeçalho, identificação do ato) e o fim (data e assinatura), onde a data do ato costuma estar.
CARACTERES_INTEGRAIS = 6_000
CARACTERES_DO_COMECO = 3_000
CARACTERES_DO_FIM = 2_000
OMISSAO = '\n[… trecho omitido …]\n'
DESLOCAMENTO = 1_000_000  # posição provisória na troca, para não colidir com a restrição de unicidade


def eventos_a_ordenar(execucao):
    """{evento: [documentos na ordem do tribunal]} dos eventos com dois ou mais documentos com texto (dentro do teto
    de sigilo: os acima dele são BLOQUEADO). Os sem texto, não ingeridos e bloqueados não entram e ficam onde estão."""
    por_evento = {}
    for d in execucao.documentos.filter(situacao__in=DocumentoAnalisado.COM_TEXTO, evento__isnull=False,
                                        arquivo__isnull=False).order_by('chave_ordem'):
        por_evento.setdefault(d.evento, []).append(d)
    return {evento: docs for evento, docs in por_evento.items() if len(docs) >= 2}


def _trecho(texto):
    if len(texto) <= CARACTERES_INTEGRAIS:
        return texto
    return texto[:CARACTERES_DO_COMECO].rstrip() + OMISSAO + texto[-CARACTERES_DO_FIM:].lstrip()


def bloco_do_evento(execucao, evento, documentos):
    """O que vai ao modelo, depois do índice: o evento e, de cada documento, o cabeçalho e o texto (inteiro ou o
    começo e o fim), na ordem do tribunal. Estável byte a byte: é a base da chave do cache."""
    usuario = execucao.sintese.usuario
    movimento = execucao.movimentos.filter(numero=evento).first()
    if movimento is not None and movimento.nivel_sigilo is not None and movimento.nivel_sigilo > execucao.teto_sigilo:
        descricao = 'evento sigiloso'  # como no índice (indice._evento): a descrição não vai ao provedor
    else:
        descricao = movimento.descricao if movimento and movimento.descricao else 'sem descrição'
    partes = [f'EVENTO {evento} — {descricao}. Documentos na ordem em que o tribunal os numerou:']
    for d in documentos:
        paginas = [p for p in _fonte.paginas(usuario, d.arquivo_id) if p.texto and p.texto.strip()]
        texto = _trecho(montar_texto(paginas)) if paginas else '(sem texto)'
        partes.append(f'=== DOCUMENTO [doc:{d.id_documento}] evento {d.numero_exibido} — {d.rotulo or "—"} — '
                      f'{d.descricao or "tipo não informado"}; {d.paginas} página(s)\n{texto}')
    return '\n\n'.join(partes)


def chave_do_bloco(bloco):
    """A chave do cache da ordem: o conteúdo enviado (sem o índice) e a versão do esquema."""
    return hashlib.sha256(f'{VERSAO_ORDEM_DO_EVENTO}\n{bloco}'.encode('utf-8')).hexdigest()


def aplicar_ordens(execucao):
    """Reindexa a execução pelas ordens avaliadas (OrdemDoEvento): a posição no processo (chave_ordem) e as linhas
    do índice dos documentos de cada evento passam a seguir a ordem dos atos. Os documentos que não foram ao modelo
    ficam onde estavam; os ordenados trocam de lugar entre si. A numeração do tribunal (evento.sequência) não muda.
    O anexo fica logo depois do seu documento principal, qualquer que seja a data dele (sintese/docs/0051).

    É a única escrita sobre o retrato depois da preparação (sintese/docs/0048): acontece uma vez, antes do MAP, quando
    nenhuma etapa usou a posição ainda. Grava um alerta por evento reordenado e por evento que ficou na ordem do
    tribunal (ordem que falhou, ou índice em que as linhas do evento não foram achadas: posição e índice nunca
    divergem). Chame com a execução travada."""
    documentos = {d.id_documento: d for d in execucao.documentos.all()}
    alertas, grupos = [], {}
    for o in execucao.ordens.order_by('evento'):
        if o.situacao not in OrdemDoEvento.COM_ORDEM:
            alertas.append(_na_ordem_do_tribunal(execucao, o.evento, o.motivo))
            continue
        ordenados = anexos_depois_do_principal([documentos[i] for i in o.ids if i in documentos])
        atuais = sorted(ordenados, key=lambda d: d.chave_ordem)
        if [d.pk for d in ordenados] != [d.pk for d in atuais]:
            grupos[o.evento] = (ordenados, atuais)
    indice, aplicados = reordenar_indice(execucao.indice, {n: ordenados for n, (ordenados, _) in grupos.items()})
    novas = {}
    for evento, (ordenados, atuais) in grupos.items():
        if evento not in aplicados:
            alertas.append(_na_ordem_do_tribunal(
                execucao, evento, 'As linhas dos documentos não foram achadas no índice para a reindexação.'))
            continue
        for documento, posicao in zip(ordenados, [d.chave_ordem for d in atuais]):
            novas[documento.pk] = posicao
        alertas.append(Alerta(
            execucao=execucao, regra='ordem_do_evento', nivel=Alerta.Nivel.INFO,
            documentos=[d.id_documento for d in ordenados],
            mensagem=f'Evento {evento}: os documentos foram postos na ordem dos atos, pela data e pelo conteúdo, '
                     f'avaliada pelo modelo de IA: {_lista(ordenados)}. A numeração do tribunal não muda.'))
    with transaction.atomic():
        if novas:
            # O retrato é imutável pelo manager (comum.Imutavel); esta troca é a exceção da 0048.
            base = DocumentoAnalisado._base_manager.filter(execucao=execucao)
            base.filter(pk__in=novas).update(chave_ordem=F('chave_ordem') + DESLOCAMENTO)
            for pk, posicao in novas.items():
                base.filter(pk=pk).update(chave_ordem=posicao)
            Execucao.objects.filter(pk=execucao.pk).update(indice=indice)
        Alerta.objects.bulk_create(alertas)


def _na_ordem_do_tribunal(execucao, evento, motivo):
    return Alerta(execucao=execucao, regra='ordem_do_evento_nao_avaliada', nivel=Alerta.Nivel.AVISO,
                  mensagem=f'Evento {evento}: os documentos ficaram na ordem do tribunal, que pode não ser a dos atos. '
                           f'{motivo}'.strip()[:2000])


def anexos_depois_do_principal(ordenados):
    """A ordem avaliada com cada anexo logo depois do seu documento principal do mesmo grupo (sintese/docs/0051): o
    anexo foi juntado pela peça, mesmo que o ato dele seja mais antigo. Entre si, os anexos de uma peça e as peças
    seguem a ordem avaliada. Sem principal no grupo, o anexo fica onde o modelo o pôs."""
    presentes = {d.id_documento for d in ordenados}
    anexos = {}
    for d in ordenados:
        if d.id_principal in presentes and d.id_principal != d.id_documento:
            anexos.setdefault(d.id_principal, []).append(d)
    resultado = []

    def incluir(documento):
        resultado.append(documento)
        for anexo in anexos.get(documento.id_documento, []):
            incluir(anexo)

    for d in ordenados:
        if not (d.id_principal in presentes and d.id_principal != d.id_documento):
            incluir(d)
    return resultado if len(resultado) == len(ordenados) else ordenados  # ciclo de anexos: fica a avaliada


def reordenar_indice(texto, grupos):
    """(índice, eventos aplicados): o índice com as linhas dos documentos de cada grupo ({evento: documentos na ordem
    nova}) trocadas entre si, nos lugares que já ocupavam. A linha de um documento começa pelo seu [doc:<id>], único
    no índice (a que cita outro, "anexo de [doc:...]", o cita depois). O grupo cujas linhas não estão todas no
    índice não é trocado nem entra nos aplicados."""
    linhas = texto.split('\n')
    primeira = {i: m.group(1) for i, linha in enumerate(linhas) if (m := _MARCA.search(linha))}
    aplicados = set()
    for evento, ordenados in grupos.items():
        ids = [d.id_documento for d in ordenados]
        lugares = sorted(i for i, id_documento in primeira.items() if id_documento in ids)
        if len(lugares) != len(ids):
            continue  # índice diferente do esperado: não mexe
        por_id = {primeira[i]: linhas[i] for i in lugares}
        for i, id_documento in zip(lugares, ids):
            linhas[i] = por_id[id_documento]
        aplicados.add(evento)
    return '\n'.join(linhas), aplicados


_MARCA = re.compile(r'\[doc:([^\]]+)\]')
