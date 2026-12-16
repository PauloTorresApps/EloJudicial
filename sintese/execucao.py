"""Execução do pipeline da síntese (planos/sintese.md): estados, transições e fan-in. Sem LLM (regra R1).

Toda execução passa por `verificar_execucao_permitida` antes de enfileirar qualquer tarefa. As tarefas
(sintese.tasks) chamam a LLM e devolvem aqui o resultado de cada unidade; o contador no banco decide quando a
etapa terminou (sintese/docs/0002).
"""

import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import F, Max
from django.utils import timezone

from . import (citados, estado, fases, fonte, indice, intimacoes, juncao, linha_do_tempo, montagem, ordem, recomposicao, unidades,
               verificacao, vigencia, vinculos)
from . import perspectiva as ponto_de_vista
from .models import (Alerta, DecisaoGate, DocumentoAnalisado, EstadoFase, Execucao, MapeamentoUnidade, NarrativaFase,
                     OrdemDoEvento, ResiduoVinculo, Sintese, TransicaoExecucao, UnidadeAnalise, VersaoSintese, Vinculo)
from .tabelas import natureza_bloqueante

logger = logging.getLogger(__name__)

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
    fases.montar_fases(execucao, dados.dados.classe_codigo)
    unidades.montar_unidades(execucao)
    texto = indice.montar_indice(dados, list(execucao.documentos.all()), execucao.teto_sigilo)
    partes = [{'nome': p.nome, 'polo': p.polo, 'polo_descricao': p.polo_descricao} for p in dados.dados.partes]
    Execucao.objects.filter(pk=execucao.pk).update(indice=texto, indice_sha256=indice.hash_do_indice(texto),
                                                   partes=partes)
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
                if not execucao.alertas.filter(regra=citados.REGRA).exists():  # sintese/docs/0040
                    Alerta.objects.bulk_create(citados.alertas(execucao))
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


# --- ordem dos documentos de cada evento: fan-in por contador (sintese/docs/0048) -------------------

def iniciar_ordenacao(execucao, autor=None, motivo='estimativa de custo aprovada'):
    """PREPARADA → ORDENANDO, com o contador = número de eventos com vários documentos com texto. Devolve os
    eventos a enfileirar, ou None se não há o que ordenar (nenhum evento assim, ou execução sem o perfil
    `sintese-ordenar`, como o replay de uma anterior à 0048): aí quem chama segue direto para o MAP.
    Chame dentro de uma transação e enfileire em on_commit."""
    with transaction.atomic():
        execucao = _travar(execucao.pk)
        if 'ordenar' not in (execucao.perfis or {}):
            return None
        eventos = sorted(ordem.eventos_a_ordenar(execucao))
        if not eventos:
            return None
        _transicionar(execucao, Estado.PREPARADA, Estado.ORDENANDO, motivo=motivo, autor=autor)
        Execucao.objects.filter(pk=execucao.pk).update(eventos_por_ordenar=len(eventos))
    return eventos


def registrar_ordem(execucao_id, evento, desfecho):
    """Grava a ordem do evento e decrementa o contador; o último reindexa (ordem.aplicar_ordens) e passa ao MAP.
    Devolve os ids das unidades a enfileirar quando foi o último, senão None. Idempotente: a segunda entrega do
    mesmo evento não conta de novo. Chame dentro de uma transação e enfileire em on_commit."""
    with transaction.atomic():
        execucao = _travar(execucao_id)
        if execucao.estado != Estado.ORDENANDO:
            return None
        _, criado = OrdemDoEvento.objects.get_or_create(
            execucao=execucao, evento=evento,
            defaults={'situacao': desfecho.situacao, 'documentos': desfecho.documentos,
                      'justificativa': desfecho.justificativa, 'chave': desfecho.chave,
                      'retrato_hash': desfecho.retrato_hash, 'geracao': desfecho.geracao,
                      'motivo': desfecho.motivo[:500]})
        if not criado:
            return None
        Execucao.objects.filter(pk=execucao.pk).update(eventos_por_ordenar=F('eventos_por_ordenar') - 1)
        execucao.refresh_from_db(fields=['eventos_por_ordenar'])
        if execucao.eventos_por_ordenar:
            return None
        return concluir_ordenacao(execucao)


def concluir_ordenacao(execucao):
    """Reindexa pela ordem avaliada e passa de ORDENANDO a MAPEANDO (a execução já travada). Uma ordem que falhou
    nunca derruba a execução: o evento fica na ordem do tribunal, com um aviso; um erro na reindexação deixa todos os
    eventos na ordem do tribunal, com um aviso, e a execução segue. Devolve os ids das unidades."""
    try:
        with transaction.atomic():  # ponto de salvamento: o erro desfaz só a reindexação
            ordem.aplicar_ordens(execucao)
    except Exception:
        logger.exception('execucao=%s: erro ao reindexar pela ordem dos eventos', execucao.pk)
        Alerta.objects.create(
            execucao=execucao, regra='ordem_do_evento_nao_avaliada', nivel=Alerta.Nivel.AVISO,
            mensagem='Erro interno ao aplicar a ordem avaliada: os documentos de todos os eventos ficaram na ordem do '
                     'tribunal, que pode não ser a dos atos.')
    execucao.refresh_from_db(fields=['indice'])
    return iniciar_mapeamento(execucao, motivo='documentos de cada evento ordenados', de=Estado.ORDENANDO)


# --- MAP: fan-in por contador ---------------------------------------------------------------------

def iniciar_mapeamento(execucao, autor=None, motivo='estimativa de custo aprovada', de=Estado.PREPARADA):
    """PREPARADA (ou ORDENANDO, depois da ordem dos eventos) → MAPEANDO, com o contador = número de unidades.
    Devolve os ids das unidades a enfileirar.

    Sem unidades, conclui na hora. Chame dentro de uma transação e enfileire em on_commit. `autor`: quem
    aprovou a estimativa de custo (D5: sempre confirmação do dono; vazio no replay, aprovado no terminal).
    """
    with transaction.atomic():
        execucao = _travar(execucao.pk)
        ids = list(UnidadeAnalise.objects.filter(execucao=execucao).order_by('pk').values_list('pk', flat=True))
        _transicionar(execucao, de, Estado.MAPEANDO, motivo=motivo, autor=autor)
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
    mapeamentos = list(MapeamentoUnidade.objects.filter(execucao=execucao).select_related('unidade__documento', 'extracao'))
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
    alertas.extend(_divergencias_entre_trechos(execucao, mapeamentos))
    Alerta.objects.bulk_create(alertas)
    if criticas:
        motivo = f'{criticas} peça(s) decisória(s) essencial(is) sem análise.'
    elif analisaveis and len(sem_analise) == len(analisaveis):
        motivo = 'Nenhuma peça foi analisada.'
    else:
        _transicionar(execucao, Estado.MAPEANDO, Estado.MAPEADA)
        return
    _transicionar(execucao, Estado.MAPEANDO, Estado.FALHOU, motivo=motivo)


def _divergencias_entre_trechos(execucao, mapeamentos):
    """O alerta resultado_divergente_entre_trechos dos documentos em faixas cujas análises discordam do resultado
    (sintese.juncao, sintese/docs/0013). `mapeamentos`: com a unidade, o documento e a extração carregados."""
    documentos = {m.unidade.documento_id: m.unidade.documento for m in mapeamentos}
    com_extracao = [m for m in mapeamentos if m.situacao in MapeamentoUnidade.COM_EXTRACAO]
    alertas = []
    for pk, faixas in sorted(juncao.faixas_dos_mapeamentos(com_extracao).items(),
                             key=lambda item: documentos[item[0]].chave_ordem):
        if len(faixas) > 1 and (divergencia := juncao.juntar(faixas)['divergencia']):
            d = documentos[pk]
            alertas.append(Alerta(execucao=execucao, regra='resultado_divergente_entre_trechos', nivel=Alerta.Nivel.AVISO,
                                  documentos=[d.id_documento],
                                  mensagem=f'Evento {d.numero_exibido} ({d.descricao or "tipo não informado"}): '
                                           f'{divergencia}'[:2000]))
    return alertas


# --- vinculação e vigência: fan-in do resíduo (S5) ------------------------------------------------

def iniciar_vinculacao(execucao):
    """MAPEADA → VINCULANDO: grava os vínculos das camadas 1–3 (sintese.vinculos) e põe o contador no número
    de peças que vão à camada 4. Devolve {documento.pk: [id_documento dos candidatos]}; sem nenhuma, conclui
    na hora. Chame dentro de uma transação e enfileire em on_commit."""
    with transaction.atomic():
        execucao = _travar(execucao.pk)
        _transicionar(execucao, Estado.MAPEADA, Estado.VINCULANDO)
        pendentes = vinculos.vincular(execucao)
        pendentes = _reaproveitar_residuos(execucao, pendentes)
        pendentes = _sem_documento_citado(execucao, pendentes)
        Execucao.objects.filter(pk=execucao.pk).update(pecas_por_vincular=len(pendentes))
        if not pendentes:
            concluir_vinculacao(execucao)
    return pendentes


def _reaproveitar_residuos(execucao, pendentes):
    """Grava o desfecho da camada 4 das peças iguais às da última síntese pronta (atualização, S10.1,
    sintese/docs/0033) e devolve só as pendentes que ainda vão ao modelo."""
    anterior = recomposicao.base(execucao)
    if anterior is None:
        return pendentes
    reaproveitados = recomposicao.residuos_reaproveitaveis(execucao, anterior, pendentes)
    if not reaproveitados:
        return pendentes
    documentos = {d.id_documento: d for d in execucao.documentos.all()}
    for pk, r in reaproveitados.items():
        documento = next(d for d in documentos.values() if d.pk == pk)
        ResiduoVinculo.objects.create(execucao=execucao, documento=documento, situacao=r.situacao,
                                      candidatos=list(r.candidatos), motivo=r.motivo,
                                      documento_citado=r.documento_citado)
        for v in anterior.vinculos.filter(origem=r.documento, camada=Vinculo.Camada.RESIDUO).select_related('destino'):
            if destino := documentos.get(v.destino.id_documento):
                Vinculo.objects.create(execucao=execucao, origem=documento, destino=destino, relacao=v.relacao,
                                       resultado=v.resultado, camada=v.camada, confianca=v.confianca,
                                       evidencia=v.evidencia, trecho=v.trecho, geracao=v.geracao)
    return {pk: c for pk, c in pendentes.items() if pk not in reaproveitados}


def _sem_documento_citado(execucao, pendentes):
    """Peça que cita só eventos sem documento nos autos (ato excluído ou cancelado) é contexto do processo, sem ir ao
    modelo e sem alerta (sintese/docs/0039). Devolve as pendentes que ainda vão ao modelo."""
    from . import residuo
    restantes = {}
    for documento in execucao.documentos.filter(pk__in=pendentes):
        if eventos := residuo.eventos_sem_documento(execucao, documento):
            lista = ', '.join(map(str, eventos))
            ResiduoVinculo.objects.create(
                execucao=execucao, documento=documento, situacao=ResiduoVinculo.Situacao.CONTEXTO,
                candidatos=pendentes[documento.pk],
                motivo=f'Cita o evento {lista}, sem documento nos autos (excluído ou cancelado); resolvida pelas regras.')
        else:
            restantes[documento.pk] = pendentes[documento.pk]
    return restantes


def registrar_residuo(documento, situacao, candidatos, vinculo=None, motivo='', citado=''):
    """Grava o desfecho da camada 4 para a peça (e o vínculo, se achado; `citado`: o candidato não ingerido a que
    ela responde, sintese/docs/0046) e decrementa o contador; o último conclui. Idempotente: a segunda entrega da mesma peça não conta de novo. Devolve True se contou."""
    with transaction.atomic():
        execucao = _travar(documento.execucao_id)
        if execucao.estado != Estado.VINCULANDO:
            return False
        _, criado = ResiduoVinculo.objects.get_or_create(
            execucao=execucao, documento=documento,
            defaults={'situacao': situacao, 'candidatos': list(candidatos), 'motivo': motivo[:500],
                      'documento_citado': citado})
        if not criado:
            return False
        if vinculo is not None:
            vinculo.save()
        Execucao.objects.filter(pk=execucao.pk).update(pecas_por_vincular=F('pecas_por_vincular') - 1)
        execucao.refresh_from_db(fields=['pecas_por_vincular'])
        if execucao.pecas_por_vincular == 0:
            concluir_vinculacao(execucao)
    return True


def concluir_vinculacao(execucao):
    """Alertas das peças que a camada 4 não ligou, e VINCULADA. A vinculação nunca derruba a execução: o que
    não foi ligado vira alerta. A peça que responde a um documento não ingerido, segundo a leitura da IA, e a
    referência do MAP a um documento não ingerido viram a sugestão de ingeri-lo (citacao_nao_ingerida, 0046). A vigência das decisões é gravada no fim da consolidação, com os efeitos lidos
    nas peças (concluir_consolidacao)."""
    Residuo = ResiduoVinculo.Situacao
    alertas = []
    com_citacao = citados.citantes(execucao)  # já têm o aviso preciso da preparação (sintese/docs/0040)
    for r in ResiduoVinculo.objects.filter(execucao=execucao).exclude(
            situacao__in=(Residuo.VINCULADA, Residuo.SEM_VINCULO, Residuo.CONTEXTO, Residuo.NAO_INGERIDA)).select_related('documento').order_by('documento__chave_ordem'):
        d = r.documento
        if r.situacao == Residuo.INDETERMINADA and d.id_documento in com_citacao:
            continue
        if r.situacao == Residuo.INDETERMINADA:
            nivel, texto = Alerta.Nivel.AVISO, ('ela responde a uma peça anterior, mas o modelo de IA não conseguiu dizer '
                                                'qual entre as mais próximas; confira a que ela se refere')
        else:
            nivel, texto = Alerta.Nivel.INFO, f'não foi possível procurar a peça a que ela se refere. {r.motivo}'.strip()
        alertas.append(Alerta(execucao=execucao, regra='vinculo_indeterminado', nivel=nivel,
                              documentos=[d.id_documento],
                              mensagem=f'Evento {d.numero_exibido} ({d.descricao or "tipo não informado"}): {texto}'))
    Alerta.objects.bulk_create([*alertas, *citados.alertas_da_ligacao(execucao)])
    _transicionar(execucao, Estado.VINCULANDO, Estado.VINCULADA)


# --- consolidação: fases em sequência (S7) --------------------------------------------------------

def iniciar_consolidacao(execucao):
    """VINCULADA → CONSOLIDANDO. Devolve a ordem da primeira fase a consolidar (None: montou na hora).
    Chame dentro de uma transação e enfileire em on_commit."""
    with transaction.atomic():
        execucao = _travar(execucao.pk)
        _transicionar(execucao, Estado.VINCULADA, Estado.CONSOLIDANDO)
        reaproveitadas = _reaproveitar_fases(execucao)
        primeira = execucao.fases.filter(ordem__gt=reaproveitadas).order_by('ordem').first()
        if primeira is None:
            concluir_consolidacao(execucao)
            return None
        return primeira.ordem


def _reaproveitar_fases(execucao):
    """Copia o estado e a narrativa das fases iguais às da última síntese pronta, do começo até a primeira que mudou
    (atualização, S10.1, sintese/docs/0033). Devolve a ordem da última fase copiada (0: nenhuma)."""
    anterior = recomposicao.base(execucao)
    pares = recomposicao.fases_reaproveitaveis(execucao, anterior) if anterior else []
    if not pares:
        return 0
    recomposicao.copiar_fases(execucao, pares)
    ultima = pares[-1][0].ordem
    total = execucao.fases.count()
    faixa = 'a fase 1' if ultima == 1 else f'as fases 1 a {ultima}'
    resto = 'todas as fases' if ultima == total else f'{faixa} de {total}'
    Alerta.objects.create(execucao=execucao, regra='fases_reaproveitadas', nivel=Alerta.Nivel.INFO,
                          mensagem=f'Atualização: {resto} reaproveitada(s) da execução #{anterior.pk}, sem nova '
                                   'chamada ao modelo de IA (nada mudou nelas).')
    return ultima


def estado_anterior(fase):
    """O estado ao fim da fase anterior (vazio na primeira)."""
    anterior = EstadoFase.objects.filter(execucao_id=fase.execucao_id, fase__ordem__lt=fase.ordem).order_by(
        '-fase__ordem').first()
    return anterior.estado if anterior else estado.vazio()


def registrar_fase(fase, resultado):
    """Grava o estado e a narrativa da fase; devolve a ordem da próxima fase, ou None se concluiu.
    Idempotente: se a fase já tem estado, não grava de novo (e devolve None)."""
    with transaction.atomic():
        execucao = _travar(fase.execucao_id)
        if execucao.estado != Estado.CONSOLIDANDO:
            return None
        _, criado = EstadoFase.objects.get_or_create(
            fase=fase, defaults={'execucao': execucao, 'situacao': resultado.situacao, 'delta': resultado.delta,
                                 'estado': resultado.estado, 'geracao': resultado.geracao_estado})
        if not criado:
            return None
        NarrativaFase.objects.create(execucao=execucao, fase=fase, texto=resultado.narrativa,
                                     origem=resultado.origem_narrativa, geracao=resultado.geracao_narrativa)
        if resultado.alerta:
            Alerta.objects.create(execucao=execucao, regra='narrativa_automatica', nivel=Alerta.Nivel.AVISO,
                                  mensagem=f'Fase {fase.ordem}: o modelo de IA não redigiu a narrativa; a síntese '
                                           f'traz só a lista das peças. {resultado.alerta}'[:2000])
        seguinte = execucao.fases.filter(ordem__gt=fase.ordem).order_by('ordem').first()
        if seguinte is None:
            concluir_consolidacao(execucao)
            return None
        return seguinte.ordem


def concluir_consolidacao(execucao):
    """Grava a vigência final das decisões (sintese.vigencia, com os efeitos do estado da última fase), verifica
    (alertas da S8 e escore), monta a versão 1 da síntese por template e passa a CONSOLIDADA (a execução já
    travada). A verificação vem antes, para os alertas dela entrarem no texto; as intimações são copiadas antes
    dela, porque a verificação confere o quadro da Olhadinha (planos/olhadinha.md, E8)."""
    vigencia.aplicar(execucao)
    usuario, processo_id = execucao.sintese.usuario, execucao.sintese.processo_id
    intimacoes.copiar(execucao, fonte.intimacoes(usuario, processo_id))  # planos/olhadinha.md, E4
    verificacao.verificar(execucao)
    dados = fonte.ler(usuario, processo_id).dados
    montagem.gerar_versao(execucao, dados)
    _transicionar(execucao, Estado.CONSOLIDANDO, Estado.CONSOLIDADA)


def falhar_consolidacao(execucao_id, motivo):
    with transaction.atomic():
        execucao = _travar(execucao_id)
        if execucao.estado == Estado.CONSOLIDANDO:
            _transicionar(execucao, Estado.CONSOLIDANDO, Estado.FALHOU, motivo=motivo)


# --- modo degradado: linha do tempo sem IA (S10.4, sintese/docs/0031) ------------------------------

def iniciar_linha_do_tempo(execucao, autor):
    """PREPARADA → CONSOLIDANDO sem passar pelo modelo de IA: o dono escolheu só a linha do tempo. Chame dentro de
    uma transação e enfileire sintese.tasks.montar_linha_do_tempo em on_commit."""
    with transaction.atomic():
        execucao = _travar(execucao.pk)
        _transicionar(execucao, Estado.PREPARADA, Estado.CONSOLIDANDO, motivo='só a linha do tempo, sem IA', autor=autor)
        Execucao.objects.filter(pk=execucao.pk).update(sem_ia_desde_fase=1)
        Alerta.objects.create(execucao=execucao, regra='modo_degradado', nivel=Alerta.Nivel.INFO,
                              mensagem='Você escolheu só a linha do tempo: a síntese foi montada sem IA, a partir dos '
                                       'eventos e documentos do processo, sem a leitura das peças.')


def degradar(execucao_id, ordem, motivo):
    """A redação da fase `ordem` falhou (IA indisponível, orçamento, resposta inválida, tempo): dali em diante, a
    síntese traz a linha do tempo, sem IA. Devolve True se degradou; quem chama enfileira montar_linha_do_tempo em
    on_commit. Execução já degradada ou fora da redação: nada muda."""
    with transaction.atomic():
        execucao = _travar(execucao_id)
        if execucao.estado != Estado.CONSOLIDANDO or execucao.sem_ia_desde_fase is not None:
            return False
        Execucao.objects.filter(pk=execucao.pk).update(sem_ia_desde_fase=ordem)
        Alerta.objects.create(
            execucao=execucao, regra='modo_degradado', nivel=Alerta.Nivel.ERRO,
            mensagem=f'{motivo.rstrip(".")}. A partir da fase {ordem}, a síntese traz só a linha do tempo, montada sem '
                     'IA, e a situação atual não lista pedidos, determinações nem obrigações.'[:2000])
    return True


def concluir_sem_ia(execucao_id):
    """Monta a linha do tempo das fases que faltam (estado só com a vigência pelos movimentos e pelos recursos) e
    conclui como a consolidação: verificação, montagem e CONSOLIDADA. Idempotente."""
    with transaction.atomic():
        execucao = _travar(execucao_id)
        if execucao.estado != Estado.CONSOLIDANDO or execucao.sem_ia_desde_fase is None:
            return
        if not execucao.vinculos.exists():
            vinculos.vincular(execucao)  # só a linha do tempo: as ligações pelas regras, para a vigência pelos recursos
        pecas = vinculos.Pecas(execucao)
        lista_de_vinculos = list(execucao.vinculos.select_related('destino'))
        prontas = set(EstadoFase.objects.filter(execucao=execucao).values_list('fase_id', flat=True))
        anterior = None
        for fase in execucao.fases.order_by('ordem'):
            if fase.pk in prontas:
                continue
            anterior = estado_anterior(fase) if anterior is None else anterior
            ate, ate_evento = estado.ate_o_fim_da_fase(pecas, fase)
            novo = estado.com_vigencia(anterior, pecas, lista_de_vinculos, ate, ate_evento)
            EstadoFase.objects.create(execucao=execucao, fase=fase, situacao=EstadoFase.Situacao.SEM_IA, estado=novo)
            NarrativaFase.objects.create(execucao=execucao, fase=fase, origem=NarrativaFase.Origem.LINHA_DO_TEMPO,
                                         texto=linha_do_tempo.texto(pecas, fase, execucao.teto_sigilo))
            anterior = novo
        concluir_consolidacao(execucao)


# --- execução pelo usuário e confirmação (S9) -----------------------------------------------------

EM_ANDAMENTO = (Estado.PREPARANDO, Estado.PREPARADA, Estado.ORDENANDO, Estado.MAPEANDO, Estado.MAPEADA,
                Estado.VINCULANDO, Estado.VINCULADA, Estado.CONSOLIDANDO)
FINAIS = (Estado.CONFIRMADA, Estado.REJEITADA, Estado.DESCARTADA, Estado.FALHOU)


class Conflito(Exception):
    """Outra decisão ou versão entrou depois que a tela foi aberta (controle otimista)."""


class DecisaoInvalida(Exception):
    """A decisão não cabe no estado da execução ou falta um dado; a mensagem vai ao usuário."""


def sem_andamento():
    """Cada passo do pipeline grava algo antes disso (é maior que a tarefa mais longa, SINTESE['LIMITES']): sem
    nenhum registro novo nesse tempo, a execução parou (worker reiniciado, tarefa perdida, versão antiga)."""
    return timedelta(seconds=settings.SINTESE['LIMITES']['SEM_ANDAMENTO_S'])


def ultimo_andamento(execucao):
    datas = [execucao.criada_em]
    for consulta, campo in ((execucao.transicoes, 'em'), (execucao.ordens, 'criado_em'),
                            (execucao.mapeamentos, 'criado_em'),
                            (execucao.residuos, 'criado_em'), (execucao.estados, 'criado_em')):
        if data := consulta.aggregate(m=Max(campo))['m']:
            datas.append(data)
    return max(datas)


def interromper_se_parada(execucao, agora=None):
    """Execução em andamento sem nenhum registro novo há sem_andamento() vira FALHOU. PREPARADA não: espera o
    dono. Devolve True se interrompeu."""
    if execucao.estado not in EM_ANDAMENTO or execucao.estado == Estado.PREPARADA:
        return False
    limite = sem_andamento()
    if (agora or timezone.now()) - ultimo_andamento(execucao) < limite:
        return False
    with transaction.atomic():
        e = _travar(execucao.pk)
        if e.estado not in EM_ANDAMENTO or e.estado == Estado.PREPARADA:
            return False
        _transicionar(e, e.estado, Estado.FALHOU,
                      motivo=f'Interrompida: nenhum andamento por mais de {int(limite.total_seconds()) // 60} minutos.')
    execucao.estado = Estado.FALHOU
    return True


def ingestao_mudou(execucao):
    """Se os documentos ingeridos mudaram depois da preparação (um acrescentado, reingerido ou desmarcado na
    última ingestão): o retrato, os alertas e a estimativa da execução PREPARADA ficaram velhos
    (sintese/docs/0010 e 0018)."""
    atuais = fonte.arquivos_ingeridos(execucao.sintese.usuario, execucao.sintese.processo_id)
    do_retrato = dict(execucao.documentos.exclude(arquivo_id=None).values_list('id_documento', 'arquivo_id'))
    return atuais != do_retrato


def nova_execucao(usuario, processo_id, perspectiva=None):
    """(execução, criada): a execução em andamento da síntese do processo, se houver; senão uma nova, em
    PREPARANDO, com a `perspectiva` escolhida ({} ou None: visão neutra). Quem cria fixa os perfis e enfileira
    a preparação (sintese.tasks.gerar).

    A execução PREPARADA (ainda sem custo) é descartada e dá lugar a uma nova quando seus documentos foram
    ingeridos depois da preparação (sintese/docs/0010) ou quando o usuário escolheu outra perspectiva
    (sintese/docs/0012). Em andamento com outra perspectiva, ela é devolvida: quem chama confere."""
    perspectiva = perspectiva or {}
    verificar_execucao_permitida()
    fonte.processo_do_usuario(usuario, processo_id)  # NaoEncontrado se não for do usuário
    sintese, _ = Sintese.objects.get_or_create(usuario=usuario, processo_id=processo_id)
    with transaction.atomic():
        Sintese.objects.select_for_update().get(pk=sintese.pk)
        for atual in sintese.execucoes.filter(estado__in=EM_ANDAMENTO).order_by('-pk'):
            if atual.estado == Estado.PREPARADA and ingestao_mudou(atual):
                _transicionar(_travar(atual.pk), Estado.PREPARADA, Estado.DESCARTADA,
                              motivo='documentos ingeridos depois da preparação; preparada de novo')
                continue
            if atual.estado == Estado.PREPARADA and ponto_de_vista.chave(atual.perspectiva) != ponto_de_vista.chave(perspectiva):
                _transicionar(_travar(atual.pk), Estado.PREPARADA, Estado.DESCARTADA,
                              motivo='outra perspectiva escolhida; preparada de novo')
                continue
            if not interromper_se_parada(atual):
                return atual, False
        return Execucao.objects.create(sintese=sintese, perspectiva=perspectiva), True


def nova_reexecucao(original):
    """Nova execução da mesma síntese e perspectiva, com o retrato dos perfis e o teto de sigilo gravados na
    `original`, não os perfis de hoje (replay, S10.3; sintese/docs/0032). Fica em PREPARANDO; quem chama prepara.
    ExecucaoRecusada se a original não tem o retrato ou se há outra execução da síntese em andamento."""
    verificar_execucao_permitida()
    if not original.perfis:
        raise ExecucaoRecusada(f'A execução #{original.pk} não tem o retrato dos perfis.')
    with transaction.atomic():
        Sintese.objects.select_for_update().get(pk=original.sintese_id)
        for atual in original.sintese.execucoes.filter(estado__in=EM_ANDAMENTO).order_by('-pk'):
            if not interromper_se_parada(atual):
                raise ExecucaoRecusada(f'A execução #{atual.pk} desta síntese está em andamento ({atual.get_estado_display()}): '
                                       'conclua-a ou descarte-a antes do replay.')
        return Execucao.objects.create(sintese=original.sintese, perspectiva=original.perspectiva,
                                       perfis=original.perfis, teto_sigilo=original.teto_sigilo, replay_de=original)


def descartar_preparada(execucao, motivo):
    """PREPARADA → DESCARTADA pelo sistema (ex.: replay cuja estimativa não foi aprovada)."""
    with transaction.atomic():
        _transicionar(_travar(execucao.pk), Estado.PREPARADA, Estado.DESCARTADA, motivo=motivo)


def versao_atual(execucao):
    return execucao.versoes.order_by('-numero').first()


def _contagem_de_alertas(execucao):
    contagem = {}
    for nivel in execucao.alertas.values_list('nivel', flat=True):
        contagem[nivel] = contagem.get(nivel, 0) + 1
    return contagem


def decidir(execucao_id, usuario, decisao, versao_numero=None, texto='', comentario=''):
    """Grava a decisão do dono. Confirmar, editar e rejeitar valem só para a síntese aguardando revisão e para a
    versão que o usuário viu (Conflito se outra entrou); descartar vale para qualquer execução não encerrada.
    Editar cria uma nova versão e a síntese continua aguardando a confirmação."""
    Decisao = DecisaoGate.Decisao
    with transaction.atomic():
        execucao = _travar(execucao_id)
        if execucao.sintese.usuario_id != usuario.pk:
            raise DecisaoInvalida('Esta síntese não é sua.')
        atual = versao_atual(execucao)
        registro = dict(execucao=execucao, decisao=decisao, usuario=usuario, versao_avaliada=atual,
                        versao_resultante=atual, escore=execucao.escore, versao_escore=execucao.versao_escore,
                        alertas=_contagem_de_alertas(execucao), comentario=comentario.strip())
        if decisao == Decisao.DESCARTAR:
            if execucao.estado in FINAIS and execucao.estado != Estado.FALHOU:
                raise DecisaoInvalida('Esta execução já está encerrada.')
            DecisaoGate.objects.create(**registro)
            _transicionar(execucao, execucao.estado, Estado.DESCARTADA, motivo='descartada pelo usuário', autor=usuario)
            return None
        if execucao.estado != Estado.CONSOLIDADA:
            raise DecisaoInvalida('A síntese não está aguardando revisão.')
        if atual is None or versao_numero != atual.numero:
            raise Conflito('A síntese mudou desde que você abriu a tela (outra versão foi gravada). Confira a versão atual.')
        if decisao == Decisao.CONFIRMAR:
            DecisaoGate.objects.create(**registro)
            _transicionar(execucao, Estado.CONSOLIDADA, Estado.CONFIRMADA, motivo='confirmada pelo usuário', autor=usuario)
            return atual
        if decisao == Decisao.REJEITAR:
            if not registro['comentario']:
                raise DecisaoInvalida('Diga por que a síntese foi rejeitada.')
            DecisaoGate.objects.create(**registro)
            _transicionar(execucao, Estado.CONSOLIDADA, Estado.REJEITADA, motivo='rejeitada pelo usuário', autor=usuario)
            return atual
        if decisao == Decisao.EDITAR:
            texto = texto.replace('\r\n', '\n').strip() + '\n'
            if not texto.strip() or texto == atual.markdown:
                raise DecisaoInvalida('O texto não mudou.')
            nova = VersaoSintese.objects.create(
                execucao=execucao, numero=atual.numero + 1, markdown=texto, origem=VersaoSintese.Origem.EDITADA,
                versao_base=atual, ultimo_documento=atual.ultimo_documento, sigilo_maximo=atual.sigilo_maximo)
            DecisaoGate.objects.create(**{**registro, 'versao_resultante': nova})
            return nova
        raise DecisaoInvalida('Decisão desconhecida.')


def sintese_confirmada(usuario, processo):
    """Porta única para usos futuros: a versão confirmada mais recente da síntese do processo, ou None."""
    decisao = (DecisaoGate.objects.filter(execucao__sintese__usuario=usuario, execucao__sintese__processo=processo,
                                          execucao__estado=Estado.CONFIRMADA, decisao=DecisaoGate.Decisao.CONFIRMAR)
               .select_related('versao_resultante').order_by('-em', '-pk').first())
    return decisao.versao_resultante if decisao else None
