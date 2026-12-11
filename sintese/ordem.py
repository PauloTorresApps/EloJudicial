"""Retrato do processo numa execução (planos/sintese.md, S1.3 e S1.4): um DocumentoAnalisado por documento,
na ordem do processo, um MovimentoAnalisado por evento e os alertas de numeração, integridade, sigilo e cobertura.

Determinístico (regra R1): a ordem vem dos metadados do tribunal (judicial/docs/0007), nunca da LLM.
"""

from django.db import transaction

from . import fonte as _fonte
from .fonte import formatar_numero_processo
from .comum import numero_exibido
from .models import Alerta, DocumentoAnalisado, MovimentoAnalisado
from .tabelas import eventos_referidos, marcacao, natureza_do_documento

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
