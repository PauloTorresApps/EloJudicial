"""Ordem dos documentos de cada evento, avaliada pelo modelo de IA antes da indexação (sintese/docs/0048).

Num evento com vários documentos, a numeração do tribunal segue a ordem do envio dos arquivos, que pode não ser a dos
atos: na migração de autos físicos, por exemplo, o auto de prisão em flagrante vem depois da decisão que o homologa.
O perfil `sintese-ordenar` recebe o índice do processo e, de cada documento do evento, o texto (ou o começo e o fim)
e devolve a ordem dos atos, pela data e pelo conteúdo. A resposta é conferida: cada documento enviado aparece uma vez.

A mesma ordem já avaliada para o mesmo dono, o mesmo conteúdo e o mesmo retrato do perfil é reaproveitada sem nova
chamada. Devolve o desfecho; quem grava e move o contador é execucao.registrar_ordem, e quem reindexa é
ordem.aplicar_ordens.
"""

import logging
from dataclasses import dataclass, field

from . import esquemas, llm
from . import ordem as _ordem
from .comum import identificador
from .esquemas import OrdemNoEvento
from .models import OrdemDoEvento

logger = logging.getLogger(__name__)
Situacao = OrdemDoEvento.Situacao


@dataclass
class Desfecho:
    situacao: str
    chave: str
    retrato_hash: str = ''
    documentos: list = field(default_factory=list)  # [{documento, data_do_ato, motivo}]
    justificativa: str = ''
    geracao: object = None
    motivo: str = ''


def retrato_hash(execucao):
    retrato = (execucao.perfis or {}).get('ordenar')
    return llm.hash_do_retrato(retrato) if retrato else ''


def em_cache(usuario, chave, hash_do_retrato):
    """A ordem já avaliada para o mesmo dono, conteúdo e perfil (a mais recente), ou None."""
    return (OrdemDoEvento.objects.filter(execucao__sintese__usuario=usuario, chave=chave, retrato_hash=hash_do_retrato,
                                         situacao__in=OrdemDoEvento.COM_ORDEM)
            .order_by('-pk').first())


def validador(ids):
    esperados = sorted(ids)

    def validar(resposta, enviadas):
        recebidos = [identificador(d.documento) for d in resposta.documentos]
        if sorted(recebidos) == esperados:
            return
        faltando = sorted(set(ids) - set(recebidos))
        sobrando = sorted(set(recebidos) - set(ids))
        repetidos = sorted({i for i in recebidos if recebidos.count(i) > 1})
        erros = [f'{nome}: {", ".join(f"doc:{i}" for i in lista)}'
                 for nome, lista in (('faltam', faltando), ('não enviados', sobrando), ('repetidos', repetidos)) if lista]
        raise esquemas.SaidaInvalida('documentos: cada documento enviado aparece uma vez; ' + '; '.join(erros))
    return validar


def ordenar(execucao, evento):
    """O Desfecho da ordem dos documentos do evento. Erros transitórios (llm.ErroTransitorio) sobem para a tarefa."""
    documentos = _ordem.eventos_a_ordenar(execucao).get(evento, [])
    bloco = _ordem.bloco_do_evento(execucao, evento, documentos)
    chave, hash_do_retrato = _ordem.chave_do_bloco(bloco), retrato_hash(execucao)
    if len(documentos) < 2:
        return Desfecho(Situacao.FALHOU, chave, hash_do_retrato, motivo='O evento não tem mais de um documento com texto.')
    if anterior := em_cache(execucao.sintese.usuario, chave, hash_do_retrato):
        return Desfecho(Situacao.REAPROVEITADA, chave, hash_do_retrato, anterior.documentos, anterior.justificativa,
                        anterior.geracao)
    ids = [d.id_documento for d in documentos]
    conversa = [f'ÍNDICE DO PROCESSO\n\n{execucao.indice}', bloco]
    try:
        resultado = llm.chamar(execucao, 'ordenar', conversa, OrdemNoEvento, [d.nivel_sigilo for d in documentos],
                               validar=validador(ids))
    except llm.EnvioBloqueado as exc:
        return Desfecho(Situacao.BLOQUEADA, chave, hash_do_retrato, motivo=str(exc))
    except llm.ErroTransitorio:
        raise
    except llm.ErroLLM as exc:
        return Desfecho(Situacao.FALHOU, chave, hash_do_retrato, motivo=str(exc))
    resposta = resultado.dados
    lista = [{'documento': identificador(d.documento), 'data_do_ato': d.data_do_ato, 'motivo': d.motivo}
             for d in resposta.documentos]
    return Desfecho(Situacao.ORDENADA, chave, hash_do_retrato, lista, resposta.justificativa, resultado.geracoes[-1])
