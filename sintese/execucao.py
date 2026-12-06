"""Execução do pipeline da síntese (planos/sintese.md): estados, transições e fan-in. Sem LLM (regra R1).

Toda execução passa por `verificar_execucao_permitida` antes de enfileirar qualquer tarefa. As tarefas
(sintese.tasks) chamam a LLM e devolvem aqui o resultado de cada unidade; o contador no banco decide quando a
etapa terminou (sintese/docs/0002).
"""

from django.conf import settings
from django.db import transaction
from django.db.models import F

from . import fonte, indice, ordem, unidades
from .models import Alerta, DocumentoAnalisado, Execucao, MapeamentoUnidade, TransicaoExecucao, UnidadeAnalise
from .tabelas import natureza_bloqueante

Estado = Execucao.Estado


class ExecucaoRecusada(Exception):
    """A síntese não pode ser iniciada agora; a mensagem explica o motivo ao usuário."""


def habilitado():
    return settings.SINTESE['HABILITADO']


def verificar_execucao_permitida():
    """Recusa a execução com o módulo desligado ou sem a fila de verdade (regra R15 do plano).

    Sem REDIS_FILA_URL (fora do Docker), o Celery roda as tarefas na própria requisição
    (CELERY_TASK_ALWAYS_EAGER): a tela ficaria minutos presa esperando a LLM.
    """
    if not habilitado():
        raise ExecucaoRecusada('A síntese de processos está desligada (SINTESE_HABILITADO).')
    if getattr(settings, 'CELERY_TASK_ALWAYS_EAGER', False) and not settings.SINTESE['PERMITIR_EAGER']:
        raise ExecucaoRecusada('A síntese precisa da fila de tarefas (REDIS_FILA_URL), que não está configurada: '
                               'sem ela, a tela ficaria presa esperando o modelo de IA.')


def preparar(execucao):
    """Retrato, alertas, índice e unidades da execução (S1.3–S2): só metadados e banco, sem LLM.

    O teto de sigilo da execução (execucao.teto_sigilo) é definido por quem a cria, a partir do perfil
    (sintese/docs/0007); sem perfil com ZDR + deny, é 0. Peça de natureza bloqueante (sentença, acórdão) que
    não virou unidade de análise (não ingerida, acima do teto, sem texto) leva a execução a FALHOU.
    """
    dados = fonte.ler(execucao.sintese.usuario, execucao.sintese.processo_id)
    ordem.montar_retrato(execucao, dados)
    unidades.montar_unidades(execucao)
    texto = indice.montar_indice(dados, list(execucao.documentos.all()), execucao.teto_sigilo)
    Execucao.objects.filter(pk=execucao.pk).update(indice=texto, indice_sha256=indice.hash_do_indice(texto))
    faltando = _bloqueantes_sem_unidade(execucao)
    with transaction.atomic():
        execucao = _travar(execucao.pk)
        if execucao.estado == Estado.PREPARANDO:
            if faltando:
                Alerta.objects.bulk_create(
                    Alerta(execucao=execucao, regra='peca_essencial_indisponivel', nivel=Alerta.Nivel.ERRO,
                           documentos=[d.id_documento], mensagem=_motivo_indisponivel(d)) for d in faltando)
                _transicionar(execucao, Estado.PREPARANDO, Estado.FALHOU,
                              motivo=f'{len(faltando)} peça(s) decisória(s) essencial(is) indisponível(is): '
                                     + '; '.join(_motivo_indisponivel(d) for d in faltando))
            else:
                _transicionar(execucao, Estado.PREPARANDO, Estado.PREPARADA)
    execucao.refresh_from_db()
    return execucao


def _bloqueantes_sem_unidade(execucao):
    return [d for d in execucao.documentos.order_by('chave_ordem')
            if natureza_bloqueante(d.natureza) and not d.unidades.exists()]


def _motivo_indisponivel(documento):
    Situacao = DocumentoAnalisado.Situacao
    por_situacao = {
        Situacao.BLOQUEADO: 'acima do teto de sigilo; a síntese exigiria enviar um documento sigiloso ao modelo de IA',
        Situacao.NAO_INGERIDO: 'não ingerida; ingira o documento e gere a síntese de novo',
    }
    motivo = por_situacao.get(documento.situacao, 'sem texto extraído')
    return f'Evento {documento.numero_exibido} ({documento.descricao or "tipo não informado"}): {motivo}'


# --- transições -----------------------------------------------------------------------------------

class TransicaoInvalida(Exception):
    pass


def _transicionar(execucao, de, para, motivo='', autor=None):
    """Muda o estado da execução já travada (select_for_update). A TransicaoExecucao única por destino barra a
    segunda tentativa, mesmo que o estado lido esteja velho."""
    if execucao.estado != de:
        raise TransicaoInvalida(f'Execução #{execucao.pk} está em {execucao.estado}, não em {de}.')
    TransicaoExecucao.objects.create(execucao=execucao, de=de, para=para, motivo=motivo[:500], autor=autor)
    Execucao.objects.filter(pk=execucao.pk).update(estado=para)
    execucao.estado = para


def _travar(execucao_id):
    return Execucao.objects.select_for_update().select_related('sintese').get(pk=execucao_id)


# --- MAP: fan-in por contador ---------------------------------------------------------------------

def iniciar_mapeamento(execucao):
    """PREPARADA → MAPEANDO, com o contador = número de unidades. Devolve os ids das unidades a enfileirar.

    Sem unidades, conclui na hora. Chame dentro de uma transação e enfileire em on_commit.
    """
    with transaction.atomic():
        execucao = _travar(execucao.pk)
        ids = list(UnidadeAnalise.objects.filter(execucao=execucao).order_by('pk').values_list('pk', flat=True))
        _transicionar(execucao, Estado.PREPARADA, Estado.MAPEANDO)
        Execucao.objects.filter(pk=execucao.pk).update(unidades_restantes=len(ids))
        if not ids:
            concluir_mapeamento(execucao)
    return ids


def registrar_mapeamento(unidade, situacao, extracao=None, motivo=''):
    """Grava o desfecho da unidade e decrementa o contador; o último conclui o MAP. Idempotente: a segunda
    entrega da mesma unidade não conta de novo. Devolve True se contou."""
    with transaction.atomic():
        execucao = _travar(unidade.execucao_id)
        if execucao.estado != Estado.MAPEANDO:
            return False
        _, criado = MapeamentoUnidade.objects.get_or_create(
            unidade=unidade, defaults={'execucao': execucao, 'situacao': situacao, 'extracao': extracao,
                                       'motivo': motivo[:500]})
        if not criado:
            return False
        Execucao.objects.filter(pk=execucao.pk).update(unidades_restantes=F('unidades_restantes') - 1)
        execucao.refresh_from_db(fields=['unidades_restantes'])
        if execucao.unidades_restantes == 0:
            concluir_mapeamento(execucao)
    return True


def concluir_mapeamento(execucao):
    """Política de falha parcial por natureza do ato (validada no 🛑 C3).

    Peça de natureza bloqueante (sintese/dados/naturezas_bloqueantes.toml: sentença, acórdão) não analisada
    derruba a execução: a síntese sem ela seria enganosa. As demais viram alerta e a execução segue. Se
    nenhuma peça analisável foi analisada, também falha.
    """
    mapeamentos = list(MapeamentoUnidade.objects.filter(execucao=execucao).select_related('unidade__documento'))
    sem_analise = [m for m in mapeamentos if m.situacao in (MapeamentoUnidade.Situacao.FALHOU,
                                                             MapeamentoUnidade.Situacao.BLOQUEADA)]
    analisaveis = [m for m in mapeamentos if m.situacao != MapeamentoUnidade.Situacao.DISPENSADA]
    alertas, criticas = [], 0
    por_documento = {}
    for m in sem_analise:
        por_documento.setdefault(m.unidade.documento, []).append(m)
    for documento, lista in por_documento.items():
        critica = natureza_bloqueante(documento.natureza)
        criticas += critica
        trechos = '' if documento.unidades.count() == 1 else f' ({len(lista)} de {documento.unidades.count()} trechos)'
        alertas.append(Alerta(
            execucao=execucao, regra='peca_nao_analisada',
            nivel=Alerta.Nivel.ERRO if critica else Alerta.Nivel.AVISO, documentos=[documento.id_documento],
            mensagem=f'Evento {documento.numero_exibido} ({documento.descricao or "tipo não informado"}): '
                     f'a peça não foi analisada{trechos}. {lista[0].motivo}'.strip()))
    Alerta.objects.bulk_create(alertas)
    if criticas:
        motivo = f'{criticas} peça(s) decisória(s) essencial(is) sem análise.'
    elif analisaveis and len(sem_analise) == len(analisaveis):
        motivo = 'Nenhuma peça foi analisada.'
    else:
        _transicionar(execucao, Estado.MAPEANDO, Estado.MAPEADA)
        return
    _transicionar(execucao, Estado.MAPEANDO, Estado.FALHOU, motivo=motivo)
