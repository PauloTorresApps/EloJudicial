"""Recomposição na atualização da síntese (planos/sintese.md, S10.1; sintese/docs/0033). Sem LLM (regra R1).

Quando chegam documentos novos e o dono gera de novo, a nova execução reaproveita o que não mudou desde a última
síntese pronta do processo (a "base"), em vez de pagar de novo:

- o MAP já reaproveita as análises das peças pelo cache (sintese/docs/0006);
- a ligação pela IA (camada 4) de uma peça cujo texto, análise e candidatos são os mesmos da base
  (`residuos_reaproveitaveis`);
- o estado e a narrativa das fases do começo do processo até a primeira fase que mudou (`fases_reaproveitaveis`):
  uma fase só é reaproveitada se ela e todas as anteriores têm a mesma assinatura (eventos, documentos, análises e
  vínculos), porque o estado de cada fase é a base da seguinte.

O índice do processo, que vai em toda chamada, muda com os eventos novos; uma fase anterior a eles fica igual, porque
a redação só pode citar o que é da fase ou anterior a ela (sintese.estado.problemas).
"""

import hashlib
import json

from . import estado
from . import perspectiva as ponto_de_vista
from .esquemas import VERSAO_CONSOLIDACAO
from .models import EstadoFase, Execucao, MapeamentoUnidade, NarrativaFase, ResiduoVinculo
from .vinculos import Pecas

Estado = Execucao.Estado
PRONTAS = (Estado.CONSOLIDADA, Estado.CONFIRMADA)
# Os perfis cujo retrato tem de ser o mesmo para reaproveitar cada coisa.
PERFIS_DAS_FASES = ('consolidar', 'narrar')
PERFIS_DOS_RESIDUOS = ('vincular',)


def base(execucao):
    """A execução pronta (aguardando revisão ou confirmada) mais recente da mesma síntese e da mesma perspectiva, de
    onde reaproveitar; None se não houver. Rejeitadas não servem (o dono recusou o texto), nem as que são só a linha
    do tempo (nada a reaproveitar). O replay (sintese/docs/0032) não reaproveita: ele existe para refazer."""
    if execucao.replay_de_id:
        return None
    chave = ponto_de_vista.chave(execucao.perspectiva)
    for candidata in (Execucao.objects.filter(sintese_id=execucao.sintese_id, estado__in=PRONTAS, pk__lt=execucao.pk)
                      .exclude(sem_ia_desde_fase=1).order_by('-pk')):
        if ponto_de_vista.chave(candidata.perspectiva) == chave:
            return candidata
    return None


def documentos_excluidos(execucao, anterior):
    """Os documentos da `anterior` que não estão mais nos metadados do processo (o tribunal os excluiu)."""
    atuais = set(execucao.documentos.values_list('id_documento', flat=True))
    return [d for d in anterior.documentos.order_by('chave_ordem') if d.id_documento not in atuais]


def _mesmos_perfis(a, b, etapas):
    return all((a.perfis or {}).get(e) == (b.perfis or {}).get(e) for e in etapas)


def _hash(dados):
    return hashlib.sha256(json.dumps(dados, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


class Retrato:
    """O que importa de uma execução para comparar com outra: documentos, análises, vínculos e fases."""

    def __init__(self, execucao):
        self.execucao = execucao
        self.pecas = Pecas(execucao)
        self.fases = list(execucao.fases.order_by('ordem'))
        self.extracoes = {}  # documento.pk → ids das extrações das faixas (iguais = mesmo texto, perfil e esquema)
        for pk, extracao in (MapeamentoUnidade.objects.filter(execucao=execucao)
                             .values_list('unidade__documento_id', 'extracao_id')):
            self.extracoes.setdefault(pk, []).append(extracao)
        self.vinculos = list(execucao.vinculos.select_related('origem', 'destino'))

    def documento(self, d):
        return [d.id_documento, d.id_principal, d.evento, d.sequencia, d.situacao, d.sha256, d.natureza,
                d.nivel_sigilo, d.descricao, d.tipo_codigo, sorted(e or 0 for e in self.extracoes.get(d.pk, []))]

    def assinatura(self, fase):
        documentos = estado.documentos_da_fase(self.pecas, self.fases, fase)
        ids = {d.pk for d in documentos}
        movimentos = [[m.numero, m.codigo_nacional, m.codigo_pai_nacional, m.codigo_local, m.descricao, m.nivel_sigilo,
                       m.eventos_referidos, m.data_hora] for n, m in sorted(self.pecas.movimentos.items())
                      if fase.contem(n)]
        vinculos = sorted([v.origem.id_documento, v.destino.id_documento, v.relacao, v.camada]
                          for v in self.vinculos if v.origem_id in ids)
        return _hash([fase.tipo, fase.ciclo, fase.trecho, fase.evento_inicial, fase.evento_final, fase.origem, fase.codigo_tpu,
                      movimentos, [self.documento(d) for d in documentos], vinculos])


def _reaproveitavel(estado_da_fase, narrativa):
    """A fase da base serve: sem peças (estado repetido) ou redigida pela IA (não a lista automática, que marca uma
    falha, nem a linha do tempo do modo degradado), na versão atual da consolidação."""
    if estado_da_fase.estado.get('versao') != VERSAO_CONSOLIDACAO:
        return False
    if estado_da_fase.situacao == EstadoFase.Situacao.SEM_PECAS:
        return True
    return (estado_da_fase.situacao == EstadoFase.Situacao.CONSOLIDADA and narrativa is not None
            and narrativa.origem == NarrativaFase.Origem.LLM)


def fases_reaproveitaveis(execucao, anterior):
    """[(fase da execução, fase da `anterior`)] do começo do processo até a última fase igual nas duas; [] se os perfis
    da redação, as partes ou o teto de sigilo mudaram."""
    if (not _mesmos_perfis(execucao, anterior, PERFIS_DAS_FASES) or execucao.partes != anterior.partes
            or execucao.teto_sigilo != anterior.teto_sigilo):
        return []
    nova, velha = Retrato(execucao), Retrato(anterior)
    estados = {e.fase_id: e for e in EstadoFase.objects.filter(execucao=anterior)}
    narrativas = {}
    for n in NarrativaFase.objects.filter(execucao=anterior).order_by('versao'):
        narrativas[n.fase_id] = n  # a versão mais nova
    pares = []
    for fase, fase_anterior in zip(nova.fases, velha.fases):
        e = estados.get(fase_anterior.pk)
        if (e is None or not _reaproveitavel(e, narrativas.get(fase_anterior.pk))
                or nova.assinatura(fase) != velha.assinatura(fase_anterior)
                or not _mesma_vigencia(nova, fase, e)):
            break
        pares.append((fase, fase_anterior, e, narrativas.get(fase_anterior.pk)))
    return pares


def _mesma_vigencia(retrato, fase, estado_da_base):
    """As regras de vigência de hoje dão, para a fase da base, a mesma vigência que ficou gravada nela? Se as regras
    mudaram (sintese/docs/0035: termo de audiência que decide passa a ter vigência), a fase é redigida de novo."""
    ate, ate_evento = estado.ate_o_fim_da_fase(retrato.pecas, fase)
    refeita = estado.com_vigencia(estado_da_base.estado, retrato.pecas, retrato.vinculos, ate, ate_evento)
    return refeita['decisoes'] == estado_da_base.estado.get('decisoes', {})


def copiar_fases(execucao, pares):
    """Grava, na execução, o estado e a narrativa das fases reaproveitadas (com a geração da base, para a trilha; o
    custo continua contado só na base, pela origem da geração)."""
    for fase, _, e, narrativa in pares:
        EstadoFase.objects.create(execucao=execucao, fase=fase, situacao=e.situacao, delta=e.delta, estado=e.estado,
                                  geracao=e.geracao)
        NarrativaFase.objects.create(execucao=execucao, fase=fase, texto=narrativa.texto, origem=narrativa.origem,
                                     geracao=narrativa.geracao)


def residuos_reaproveitaveis(execucao, anterior, pendentes):
    """{documento.pk: ResiduoVinculo da `anterior`} das peças pendentes da camada 4 cujo desfecho na base vale de novo:
    a mesma peça (texto e análise), os mesmos candidatos na mesma ordem (com as mesmas análises) e o mesmo perfil.
    Desfechos de falha ou bloqueio não são reaproveitados (a nova execução tenta de novo)."""
    if not pendentes or not _mesmos_perfis(execucao, anterior, PERFIS_DOS_RESIDUOS):
        return {}
    nova, velha = Retrato(execucao), Retrato(anterior)
    da_base = {r.documento.id_documento: r for r in ResiduoVinculo.objects.filter(execucao=anterior).select_related('documento')
               .exclude(situacao__in=(ResiduoVinculo.Situacao.FALHOU, ResiduoVinculo.Situacao.BLOQUEADA))}
    reaproveitados = {}
    for pk, candidatos in pendentes.items():
        documento = next(d for d in nova.pecas.documentos if d.pk == pk)
        r = da_base.get(documento.id_documento)
        if r is None or list(r.candidatos) != list(candidatos):
            continue
        ids = [documento.id_documento, *candidatos]
        if all(i in nova.pecas.por_id and i in velha.pecas.por_id
               and nova.documento(nova.pecas.por_id[i]) == velha.documento(velha.pecas.por_id[i]) for i in ids):
            reaproveitados[pk] = r
    return reaproveitados
