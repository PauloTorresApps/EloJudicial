"""Acompanhamento visual da execução: cada etapa e, nas que vão ao modelo de IA, cada peça ou fase (sintese/docs/0009).

O que está sendo processado agora não fica no banco: cada tarefa marca o item no cache enquanto trabalha
(`processando`), com prazo igual ao limite da tarefa, para a marca não sobrar se o worker cair. O resto vem
do banco: o desfecho gravado de cada unidade, resíduo da vinculação e fase.

Situações de um item: fila, processando, ok, alerta, erro e ignorado (não vai ao modelo: documento formal,
fase sem peças).
"""

from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass, field

from django.core.cache import cache
from django.template.defaultfilters import pluralize

from .models import Alerta, EstadoFase, Execucao, MapeamentoUnidade, NarrativaFase, ResiduoVinculo

Estado = Execucao.Estado

FILA, PROCESSANDO, OK, ALERTA, ERRO, IGNORADO = 'fila', 'processando', 'ok', 'alerta', 'erro', 'ignorado'
# Etapas: concluída, em curso, aguardando o usuário, pendente, falhou, interrompida (execução descartada).
CONCLUIDA, EM_CURSO, AGUARDANDO, PENDENTE, FALHOU, INTERROMPIDA = (
    'concluida', 'em_curso', 'aguardando', 'pendente', 'falhou', 'interrompida')

# Ícone (Material Symbols) e texto para leitores de tela de cada situação, de item ou de etapa.
APARENCIA = {
    FILA: ('radio_button_unchecked', 'na fila'),
    PENDENTE: ('radio_button_unchecked', 'pendente'),
    PROCESSANDO: ('progress_activity', 'em processamento'),
    EM_CURSO: ('progress_activity', 'em curso'),
    OK: ('check_circle', 'concluída'),
    CONCLUIDA: ('check_circle', 'concluída'),
    ALERTA: ('warning', 'concluída com alerta'),
    ERRO: ('error', 'com erro'),
    FALHOU: ('error', 'falhou'),
    IGNORADO: ('do_not_disturb_on', 'fora da análise'),
    AGUARDANDO: ('pending', 'aguardando você'),
    INTERROMPIDA: ('block', 'interrompida'),
}
GIRAM = (PROCESSANDO, EM_CURSO)


# --- marca do que está sendo processado -----------------------------------------------------------

def _chave(tipo, pk):
    return f'sintese:processando:{tipo}:{pk}'


@contextmanager
def processando(tipo, pk, prazo):
    """Marca o item (tipo 'unidade' ou 'documento') como em processamento enquanto o bloco roda."""
    cache.set(_chave(tipo, pk), True, prazo)
    try:
        yield
    finally:
        cache.delete(_chave(tipo, pk))


def _em_processamento(tipo, pks):
    marcados = cache.get_many([_chave(tipo, pk) for pk in pks])
    return {pk for pk in pks if _chave(tipo, pk) in marcados}


# --- estrutura exibida ----------------------------------------------------------------------------

class ComAparencia:
    """Ícone, texto acessível e giro (spinner) pela situação."""

    @property
    def icone(self):
        return APARENCIA[self.situacao][0]

    @property
    def rotulo(self):
        return APARENCIA[self.situacao][1]

    @property
    def gira(self):
        return self.situacao in GIRAM


@dataclass
class Item(ComAparencia):
    titulo: str
    detalhe: str = ''
    situacao: str = FILA
    observacoes: list = field(default_factory=list)


@dataclass
class Total(ComAparencia):
    situacao: str
    quantos: int


@dataclass
class Etapa(ComAparencia):
    chave: str
    nome: str
    situacao: str = PENDENTE
    itens: list = field(default_factory=list)
    resumo: str = ''  # ex.: "12 de 27 peças"; ou o que não cabe nos itens ("3 peças na fila")

    @property
    def aberta(self):
        """Aberta por padrão: a etapa em curso ou a que falhou."""
        return self.situacao in (EM_CURSO, FALHOU)

    @property
    def totais(self):
        """Quantos itens já resolvidos ou em processamento há em cada situação, para o cabeçalho da etapa."""
        total = defaultdict(int)
        for item in self.itens:
            total[item.situacao] += 1
        return [Total(s, total[s]) for s in (PROCESSANDO, OK, ALERTA, ERRO, IGNORADO) if total[s]]


ETAPAS = (
    ('preparar', 'Preparação'),
    ('mapear', 'Análise das peças'),
    ('vincular', 'Ligação entre as peças'),
    ('consolidar', 'Redação das fases'),
    ('revisar', 'Sua revisão'),
)

# Em que etapa a execução está, por estado (índice em ETAPAS); len(ETAPAS) = todas concluídas.
# Todo estado tem de estar aqui, menos FALHOU e DESCARTADA, que usam o estado anterior (teste em test_progresso).
POSICAO = {
    Estado.PREPARANDO: 0, Estado.PREPARADA: 1, Estado.ORDENANDO: 1, Estado.MAPEANDO: 1, Estado.MAPEADA: 2, Estado.VINCULANDO: 2,
    Estado.VINCULADA: 3, Estado.CONSOLIDANDO: 3, Estado.CONSOLIDADA: 4,
    Estado.CONFIRMADA: len(ETAPAS), Estado.REJEITADA: len(ETAPAS),
}
ESPERAM_O_USUARIO = (Estado.PREPARADA, Estado.CONSOLIDADA)  # aprovar o custo; revisar o texto


def _situacoes_das_etapas(execucao):
    estado = execucao.estado
    if estado in (Estado.FALHOU, Estado.DESCARTADA):
        anterior = execucao.transicoes.filter(para=estado).values_list('de', flat=True).first()
        posicao, atual = POSICAO.get(anterior, 0), (FALHOU if estado == Estado.FALHOU else INTERROMPIDA)
    else:
        posicao, atual = POSICAO[estado], (AGUARDANDO if estado in ESPERAM_O_USUARIO else EM_CURSO)
    return [CONCLUIDA if i < posicao else PENDENTE if i > posicao else atual for i in range(len(ETAPAS))]


# Alertas sobre o texto da própria peça, mostrados na análise. Os da ligação (vinculo_indeterminado) já vêm do
# desfecho de cada peça na etapa seguinte; peca_nao_analisada repetiria o erro; os da verificação final
# (narrativa, omissões) ficam na lista de alertas da página.
ALERTAS_DA_ANALISE = {'sigilo_nao_informado', 'integridade_divergente', 'bloco_nao_segmentado',
                      'resultado_divergente_entre_trechos'}


def _avisos_por_documento(execucao):
    """{id_documento: [mensagens]} dos alertas da análise (aviso ou erro) que citam o documento."""
    avisos = defaultdict(list)
    alertas = execucao.alertas.filter(regra__in=ALERTAS_DA_ANALISE, nivel__in=(Alerta.Nivel.AVISO, Alerta.Nivel.ERRO))
    for documentos, mensagem in alertas.values_list('documentos', 'mensagem'):
        for id_documento in documentos:
            avisos[id_documento].append(mensagem)
    return avisos


def _titulo(documento):
    return documento.descricao or documento.rotulo or 'Documento'


def _detalhe(documento, *extras):
    partes = [f'evento {documento.numero_exibido}']
    if documento.rotulo and documento.rotulo != documento.descricao:
        partes.append(documento.rotulo)
    return ' · '.join([*partes, *[e for e in extras if e]])


def _pecas_da_analise(execucao, em_curso):
    """Um item por documento com unidades; um documento grande vira várias unidades (faixas de páginas)."""
    unidades = list(execucao.unidades.select_related('documento', 'mapeamento'))
    agora = _em_processamento('unidade', [u.pk for u in unidades]) if em_curso else set()
    avisos = _avisos_por_documento(execucao)
    por_documento = defaultdict(list)
    for unidade in unidades:
        por_documento[unidade.documento].append(unidade)

    Mapeada = MapeamentoUnidade.Situacao
    itens = []
    for documento, partes in por_documento.items():  # na ordem do processo (ordering de UnidadeAnalise)
        prontos = [m for m in (getattr(u, 'mapeamento', None) for u in partes) if m is not None]
        falhas = [m for m in prontos if m.situacao == Mapeada.FALHOU]
        trechos = f'{len(prontos)} de {len(partes)} trechos' if len(partes) > 1 else ''
        item = Item(_titulo(documento), _detalhe(documento, trechos))
        if falhas:
            item.situacao = ERRO
            item.observacoes = list(dict.fromkeys(m.motivo for m in falhas if m.motivo))
        elif any(u.pk in agora for u in partes):
            item.situacao = PROCESSANDO
        elif len(prontos) < len(partes):
            item.situacao = FILA
        elif all(m.situacao == Mapeada.DISPENSADA for m in prontos):
            item.situacao = IGNORADO
            item.observacoes = ['Documento formal: só entra no índice, sem análise do modelo.']
        else:
            observacoes = list(avisos.get(documento.id_documento, ()))
            if any(m.situacao == Mapeada.BLOQUEADA for m in prontos):
                observacoes.insert(0, 'Bloqueado pelo teto de sigilo: o conteúdo não foi ao modelo.')
            if sem_texto := sum(u.paginas_sem_texto for u in partes):
                observacoes.append(f'{sem_texto} página{pluralize(sem_texto)} sem texto aproveitável.')
            item.situacao = ALERTA if observacoes else OK
            item.observacoes = observacoes
        itens.append(item)
    return itens


RESIDUO = {
    ResiduoVinculo.Situacao.VINCULADA: (OK, ''),
    ResiduoVinculo.Situacao.SEM_VINCULO: (OK, 'Não se refere a uma peça anterior.'),
    ResiduoVinculo.Situacao.CONTEXTO: (OK, 'Trata da situação do processo, sem responder a uma peça específica.'),
    ResiduoVinculo.Situacao.NAO_INGERIDA: (ALERTA, 'Responde a um documento não ingerido; ingira-o para conferir.'),
    ResiduoVinculo.Situacao.INDETERMINADA: (ALERTA, 'Responde a uma peça anterior, mas o modelo não conseguiu dizer qual.'),
    ResiduoVinculo.Situacao.BLOQUEADA: (ALERTA, 'Bloqueada pelo teto de sigilo.'),
    ResiduoVinculo.Situacao.FALHOU: (ERRO, ''),
}


def _pecas_da_ligacao(execucao, em_curso):
    """As peças que foram ao modelo (as demais se ligaram pelas regras), e quantas estão na fila. As da fila
    não têm identidade até a tarefa começar: entram só na contagem."""
    itens = []
    agora = set()
    if em_curso:
        candidatos = list(execucao.documentos.exclude(pk__in=execucao.residuos.values('documento_id')))
        agora = _em_processamento('documento', [d.pk for d in candidatos])
        itens = [Item(_titulo(d), _detalhe(d), PROCESSANDO) for d in candidatos if d.pk in agora]
    for r in execucao.residuos.select_related('documento').order_by('documento__chave_ordem'):
        situacao, texto = RESIDUO[r.situacao]
        itens.append(Item(_titulo(r.documento), _detalhe(r.documento), situacao, [o for o in (texto, r.motivo) if o]))
    return itens, max(execucao.pecas_por_vincular - len(agora), 0)


def _fases(execucao, situacao_da_etapa):
    """As fases em ordem. Vão ao modelo uma de cada vez: a primeira sem estado é a da vez (o motivo de uma
    falha aparece abaixo do andamento, na página)."""
    from .fases import nome_da_fase

    automaticas = set(NarrativaFase.objects.filter(execucao=execucao, origem=NarrativaFase.Origem.AUTOMATICA)
                      .values_list('fase_id', flat=True))
    itens, da_vez = [], situacao_da_etapa in (EM_CURSO, FALHOU)
    for fase in execucao.fases.select_related('estado').order_by('ordem'):
        item = Item(nome_da_fase(fase))
        estado = getattr(fase, 'estado', None)
        if estado is not None:
            if estado.situacao == EstadoFase.Situacao.SEM_PECAS:
                item.situacao = IGNORADO
                item.observacoes = ['Sem peças analisadas nesta fase.']
            elif estado.situacao == EstadoFase.Situacao.SEM_IA:  # modo degradado (S10.4)
                escolhida = execucao.sem_ia_desde_fase == 1
                item.situacao = IGNORADO if escolhida else ALERTA
                item.observacoes = ['Só a linha do tempo, sem IA.' if escolhida
                                    else 'A redação pela IA falhou: só a linha do tempo, sem IA.']
            elif fase.pk in automaticas:
                item.situacao = ALERTA
                item.observacoes = ['Texto automático: o modelo não devolveu a narrativa.']
            else:
                item.situacao = OK
        elif da_vez:
            da_vez = False
            item.situacao = PROCESSANDO if situacao_da_etapa == EM_CURSO else ERRO
        itens.append(item)
    return itens


def etapas(execucao):
    """As etapas da execução, com os itens das que vão ao modelo de IA."""
    lista = [Etapa(chave, nome, situacao) for (chave, nome), situacao in zip(ETAPAS, _situacoes_das_etapas(execucao))]
    _, mapear, vincular, consolidar, _ = lista

    if execucao.sem_ia_desde_fase == 1:  # o dono escolheu só a linha do tempo (S10.4): nada foi ao modelo
        for etapa in (mapear, vincular):
            if etapa.situacao == CONCLUIDA:
                etapa.situacao, etapa.resumo = IGNORADO, 'não feita: só a linha do tempo, sem IA'
    elif mapear.situacao not in (PENDENTE, AGUARDANDO):
        mapear.itens = _pecas_da_analise(execucao, mapear.situacao == EM_CURSO)
        prontas = sum(1 for i in mapear.itens if i.situacao not in (FILA, PROCESSANDO))
        total = len(mapear.itens)
        mapear.resumo = f'{prontas} de {total} peça{pluralize(total)}'

    if vincular.situacao not in (PENDENTE, IGNORADO):
        vincular.itens, na_fila = _pecas_da_ligacao(execucao, vincular.situacao == EM_CURSO)
        if na_fila and vincular.situacao == EM_CURSO:
            vincular.resumo = f'{na_fila} peça{pluralize(na_fila)} na fila'
        elif not vincular.itens and vincular.situacao == CONCLUIDA:
            vincular.resumo = 'todas ligadas pelas regras, sem o modelo'
        else:
            total = len(vincular.itens)
            vincular.resumo = f'{total} peça{pluralize(total)} pelo modelo'

    if consolidar.situacao != PENDENTE:
        consolidar.itens = _fases(execucao, consolidar.situacao)
        prontas = sum(1 for i in consolidar.itens if i.situacao in (OK, ALERTA, IGNORADO))
        total = len(consolidar.itens)
        consolidar.resumo = f'{prontas} de {total} fase{pluralize(total)}'
    return lista
