"""Intimações pendentes do dono, copiadas para a execução na montagem (planos/olhadinha.md, E4), sem LLM.

A cópia (Execucao.intimacoes) guarda o que o tribunal informou, o polo da parte destinatária (ligado em
sintese.fonte, que nunca entrega o número do documento) e o documento do evento da intimação, para a citação.
Sem documento no evento, a linha diz "Não foi possível localizar" o documento (P3) e a intimação continua lá:
é dado do tribunal. Nunca a data final do prazo: para isso existe a abertura de prazo (judicial/docs/0003).
Nada daqui vai ao modelo de IA.
"""

from django.utils import timezone

from .tabelas import tipo_formal

NAO_LOCALIZADO = 'Não foi possível localizar'
MINISTERIO_PUBLICO = 'ministerio_publico'  # polo do MP que não é parte (fonte.MINISTERIO_PUBLICO; sintese/docs/0036)


def _documento_do_evento(execucao, evento):
    """O id_documento da peça do evento (o primeiro documento não formal; sem ele, o primeiro), ou None."""
    if evento is None:
        return None
    documentos = list(execucao.documentos.filter(evento=evento).order_by('chave_ordem'))
    peca = next((d for d in documentos if not tipo_formal(d.descricao)), documentos[0] if documentos else None)
    return peca.id_documento if peca else None


def copiar(execucao, intimacoes):
    """Grava na execução a cópia das intimações (fonte.Intimacoes). Idempotente: a primeira cópia fica."""
    if execucao.intimacoes is not None:
        return
    copia = [{
        'tipo': i.tipo, 'prazo': i.prazo,
        'disponibilizada_em': i.disponibilizada_em.isoformat() if i.disponibilizada_em else None,
        'evento': i.evento, 'urgente': i.urgente, 'prazo_aberto': i.prazo_aberto, 'destinatario': i.destinatario,
        'polo': i.polo, 'polo_descricao': i.polo_descricao, 'ligacao': i.ligacao,
        'documento': _documento_do_evento(execucao, i.evento),
    } for i in intimacoes.pendentes]
    type(execucao).objects.filter(pk=execucao.pk).update(intimacoes=copia,
                                                         intimacoes_consultadas_em=intimacoes.consultadas_em)
    execucao.intimacoes, execucao.intimacoes_consultadas_em = copia, intimacoes.consultadas_em


def _data(valor, com_hora=False):
    if isinstance(valor, str):
        valor = timezone.datetime.fromisoformat(valor)
    valor = timezone.localtime(valor) if timezone.is_aware(valor) else valor
    return valor.strftime('%d/%m/%Y %H:%M' if com_hora else '%d/%m/%Y')


def consultadas(execucao):
    """"Intimações consultadas em 10/12/2026 14:00" (ou que não houve consulta completa ao tribunal)."""
    if execucao.intimacoes_consultadas_em is None:
        return 'Intimações: nenhuma consulta completa aos avisos do tribunal foi encontrada.'
    return f'Intimações consultadas em {_data(execucao.intimacoes_consultadas_em, com_hora=True)}.'


def linha(intimacao):
    """A linha de uma intimação copiada, com a citação [doc:<id>] ou "Não foi possível localizar"."""
    partes = [intimacao['tipo'] or 'Comunicação']
    if intimacao['urgente']:
        partes[0] += ' (urgente)'
    if intimacao['prazo'] and intimacao['prazo'] != '—':
        partes.append(f'prazo de {intimacao["prazo"]}' if intimacao['prazo'][0].isdigit() else intimacao['prazo'].lower())
    if intimacao['prazo_aberto']:
        partes.append('prazo já aberto no tribunal')
    if intimacao['disponibilizada_em']:
        partes.append(f'disponibilizada em {_data(intimacao["disponibilizada_em"])}')
    if intimacao['evento']:
        partes.append(f'evento {intimacao["evento"]}')
    texto = ', '.join(partes)
    if intimacao['documento']:
        return f'{texto} [doc:{intimacao["documento"]}]'
    return f'{texto}. {NAO_LOCALIZADO} o documento do evento.'


def por_polo(execucao):
    """{código do polo: [intimações]}; na chave '', as sem ligação ("Intimações pendentes em seu nome"), e em
    MINISTERIO_PUBLICO, as do MP que não é parte."""
    grupos = {}
    for i in execucao.intimacoes or []:
        grupos.setdefault(i['polo'], []).append(i)
    return grupos
