"""Vigência das decisões e situação do processo (planos/sintese.md, S5; planos/olhadinha.md, E3), sem LLM
(regra R1).

Três fontes, nesta ordem de confiança (sintese/docs/0021; conteúdo em sintese/dados/vigencia.toml):
1. movimentos do tribunal, pelo código TPU exato: o efeito vale para a decisão do evento citado no
   "Refer. ao Evento" (ou para as decisões que a peça citada recorre); a tabela [processo] dá a situação do
   processo (em andamento, suspenso, extinto, transitado em julgado, arquivado);
2. efeitos sobre decisões anteriores que a consolidação leu nas peças (esquemas.Efeito), já conferidos por
   sintese.estado: a decisão existe, é anterior e a peça é do juízo;
3. recursos: recurso que recorre de uma decisão a deixa com recurso pendente; julgamento que aprecia o
   recurso a deixa como diz o resultado (reformada, parcialmente reformada, mantida).

As propostas sobre a mesma decisão no mesmo evento são comparadas: vale a da fonte mais confiável, e as
que dizem outra coisa (fora dos grupos de `equivalentes`) viram um Conflito, que a verificação grava como
vigencia_conflitante. Depois, as escolhidas são aplicadas em ordem, do evento mais antigo ao mais recente.
"""

from dataclasses import dataclass, field, replace

from django.db import transaction

from .comum import identificador
from .models import EstadoFase, StatusDecisao
from .tabelas import efeitos_dos_movimentos, regras_vinculo, vigencia
from .vinculos import Pecas

Situacao = StatusDecisao.Situacao
Origem = StatusDecisao.Origem
CONFIANCA = {Origem.MOVIMENTO: 3, Origem.CONSOLIDACAO: 2, Origem.RECURSO: 1}
NENHUM = 'nenhum'  # na tabela [decisao]: o tribunal diz que nada mudou
EM_ANDAMENTO = 'em_andamento'
TRANSITADO = 'transitado_em_julgado'
_DEPOIS_DOS_DOCUMENTOS = float('inf')  # o movimento conta depois das peças do próprio evento


@dataclass
class Vigencia:
    situacao: str = Situacao.VIGENTE
    recurso: object = None  # o último recurso (DocumentoAnalisado)
    alterada_por: object = None  # a peça que mudou a situação, se houver
    origem: str = ''  # StatusDecisao.Origem da última mudança
    evento: int | None = None  # o evento do ato que mudou a situação


@dataclass
class Proposta:
    decisao: int  # DocumentoAnalisado.pk
    situacao: str | None  # None: o tribunal diz que nada mudou
    origem: str
    evento: int | None
    posicao: tuple
    produtor: object = None
    recurso: object = None


@dataclass
class Conflito:
    decisao: object  # DocumentoAnalisado
    evento: int | None
    escolhida: Proposta
    descartadas: list = field(default_factory=list)


@dataclass
class Resultado:
    decisoes: dict  # DocumentoAnalisado → Vigencia
    processo: dict  # {'situacao', 'evento', 'transito'}
    conflitos: list

    def situacoes(self):
        """{id_documento: situação}, como vai no estado de cada fase."""
        return {d.id_documento: str(v.situacao) for d, v in self.decisoes.items()}


def _posicao(documento):
    return (documento.evento or 0, documento.chave_ordem)


def _equivalentes(a, b):
    return a == b or any(a in grupo and b in grupo for grupo in vigencia()['equivalentes'])


def situacao_do_processo(movimentos):
    """{'situacao', 'evento', 'transito'} pelos movimentos (em ordem) da tabela [processo]."""
    tabela = efeitos_dos_movimentos()['processo']
    resultado = {'situacao': EM_ANDAMENTO, 'evento': None, 'transito': None}
    for mv in movimentos:
        situacao = tabela.get(mv.codigo_tpu)
        if situacao is None:
            continue
        resultado['situacao'], resultado['evento'] = situacao, mv.numero
        if situacao == TRANSITADO:
            resultado['transito'] = mv.numero
    return resultado


def _alvos(pecas, movimento, decisorios, por_origem, relacoes_de_recurso):
    """As decisões a que o movimento se refere: as do evento citado ou, se ele não tem decisão, as que a peça
    dele recorre ou impugna. Só decisões de eventos anteriores ao movimento."""
    max_saltos = regras_vinculo()['estrutural']['max_saltos']
    alvos = []
    for numero in movimento.eventos_referidos:
        if numero >= movimento.numero:
            continue
        for peca, _ in pecas.destinos(numero, max_saltos):
            diretos = [d.pk for d in pecas.por_evento.get(peca.evento, []) if d.pk in decisorios]
            indiretos = [v.destino_id for d in pecas.por_evento.get(peca.evento, []) for v in por_origem.get(d.pk, [])
                         if v.relacao in relacoes_de_recurso and v.destino_id in decisorios]
            alvos.extend(diretos or indiretos)
    return [pk for pk in dict.fromkeys(alvos) if (decisorios[pk].evento or 0) < movimento.numero]


def calcular(pecas, vinculos, efeitos=(), ate=None, ate_evento=None):
    """O Resultado com a vigência de cada ato decisório, a situação do processo e os conflitos.

    `efeitos`: os do estado da consolidação ({decisao, efeito, documentos, ...}). `ate`: só os documentos até
    esta posição (chave_ordem), para a vigência ao fim de uma fase (S7); `ate_evento`: só os movimentos até
    este evento (sem ele, até o evento do último documento considerado)."""
    regra = vigencia()
    documentos = [d for d in pecas.documentos if ate is None or d.chave_ordem <= ate]
    if ate_evento is None and ate is not None:
        ate_evento = max((d.evento for d in documentos if d.evento), default=0)
    movimentos = sorted((m for m in pecas.movimentos.values() if ate_evento is None or m.numero <= ate_evento),
                        key=lambda m: m.numero)
    decisorios = {d.pk: d for d in documentos if pecas.decisorio(d)}
    incluidos = {d.pk for d in documentos}
    por_origem = {}
    for v in vinculos:
        if v.origem_id in incluidos:
            por_origem.setdefault(v.origem_id, []).append(v)

    recurso, julgamento = regra['recurso'], regra['julgamento']
    pendencias, propostas, recorridas = [], [], {}
    for documento in documentos:
        tipo = pecas.tipo(documento)
        for v in sorted(por_origem.get(documento.pk, []), key=lambda v: v.destino.chave_ordem):
            if tipo in recurso['tipos'] and v.relacao in recurso['relacoes'] and v.destino_id in decisorios:
                recorridas.setdefault(documento.pk, []).append(v.destino_id)
                pendencias.append((_posicao(documento), documento, v.destino_id))
            if tipo in julgamento['tipos'] and v.relacao in julgamento['relacoes'] and v.destino_id in recorridas:
                nova = julgamento['resultados'].get(pecas.resultado_do_vinculo(v))  # o do recurso julgado (0049)
                if nova is None:
                    continue
                propostas.extend(Proposta(decisao, nova, Origem.RECURSO, documento.evento, _posicao(documento),
                                          produtor=documento, recurso=v.destino)
                                 for decisao in recorridas[v.destino_id])

    tabela = efeitos_dos_movimentos()['decisao']
    for mv in movimentos:
        efeito = tabela.get(mv.codigo_tpu)
        if efeito is None or not mv.eventos_referidos:
            continue
        situacao = None if efeito == NENHUM else regra['efeitos'][efeito]
        produtor = pecas.peca_do_evento(mv.numero)
        propostas.extend(Proposta(alvo, situacao, Origem.MOVIMENTO, mv.numero, (mv.numero, _DEPOIS_DOS_DOCUMENTOS),
                                  produtor=produtor)
                         for alvo in _alvos(pecas, mv, decisorios, por_origem, recurso['relacoes']))

    por_id = {d.id_documento: d for d in documentos}
    for e in efeitos:
        decisao = por_id.get(identificador(e['decisao']))
        produtores = [por_id[identificador(i)] for i in e['documentos'] if identificador(i) in por_id]
        if decisao is None or decisao.pk not in decisorios or not produtores:
            continue
        produtor = max(produtores, key=lambda d: d.chave_ordem)
        if decisao.chave_ordem < produtor.chave_ordem:
            propostas.append(Proposta(decisao.pk, regra['efeitos'][e['efeito']], Origem.CONSOLIDACAO, produtor.evento,
                                      _posicao(produtor), produtor=produtor))

    escolhidas, conflitos = _escolher(propostas, decisorios)
    estado = {pk: Vigencia() for pk in decisorios}
    linha = [(pos, 0, documento, decisao, None) for pos, documento, decisao in pendencias]
    linha += [(p.posicao, 1, None, p.decisao, p) for p in escolhidas]
    for _, _, documento, decisao, proposta in sorted(linha, key=lambda x: (x[0], x[1])):
        atual = estado[decisao]
        if proposta is None:  # recurso interposto
            if atual.situacao in (Situacao.VIGENTE, Situacao.MANTIDA):
                atual.situacao = Situacao.RECURSO_PENDENTE
            atual.recurso = documento
            continue
        atual.situacao, atual.alterada_por = Situacao(proposta.situacao), proposta.produtor
        atual.origem, atual.evento = proposta.origem, proposta.evento
        if proposta.recurso is not None:
            atual.recurso = proposta.recurso
    return Resultado({decisorios[pk]: v for pk, v in estado.items()}, situacao_do_processo(movimentos), conflitos)


def _escolher(propostas, decisorios):
    """As propostas que valem (uma por decisão e evento) e os conflitos entre as fontes."""
    grupos = {}
    for p in propostas:
        grupos.setdefault((p.decisao, p.evento if p.evento is not None else -p.posicao[1]), []).append(p)
    escolhidas, conflitos = [], []
    for (decisao, _), grupo in grupos.items():
        validas = [p for p in grupo if p.situacao is not None]
        if nenhum := [p for p in grupo if p.situacao is None]:
            # O tribunal diz que nada mudou: o efeito lido pela consolidação cai; o julgamento do recurso fica.
            if lidas := [p for p in validas if p.origem == Origem.CONSOLIDACAO]:
                conflitos.append(Conflito(decisorios[decisao], nenhum[0].evento, nenhum[0], lidas))
            validas = [p for p in validas if p.origem != Origem.CONSOLIDACAO]
        if not validas:
            continue
        melhor = max(validas, key=lambda p: (CONFIANCA[p.origem], p.posicao))
        genericas = vigencia().get('genericas', ())
        if melhor.situacao in genericas and (precisas := [p for p in validas if p.situacao not in genericas
                                                          and _equivalentes(p.situacao, melhor.situacao)]):
            # sintese/docs/0035: fica a fonte mais confiável, com a situação mais precisa
            melhor = replace(melhor, situacao=max(precisas, key=lambda p: (CONFIANCA[p.origem], p.posicao)).situacao)
        if divergentes := [p for p in validas if not _equivalentes(p.situacao, melhor.situacao)]:
            conflitos.append(Conflito(decisorios[decisao], melhor.evento, melhor, divergentes))
        escolhidas.append(melhor)
    return escolhidas, conflitos


def efeitos_finais(execucao):
    """Os efeitos sobre decisões registrados no estado da última fase consolidada."""
    ultimo = EstadoFase.objects.filter(execucao=execucao).order_by('-fase__ordem').first()
    return ultimo.estado.get('efeitos', []) if ultimo else []


def aplicar(execucao):
    """Grava a vigência final de cada ato decisório da execução (no fim da consolidação, com os efeitos lidos
    nas peças). Idempotente por execução."""
    if execucao.status_decisoes.exists():
        return
    vinculos = list(execucao.vinculos.select_related('destino'))
    resultado = calcular(Pecas(execucao), vinculos, efeitos_finais(execucao))
    status = [StatusDecisao(execucao=execucao, documento=decisao, situacao=v.situacao, recurso=v.recurso,
                            alterada_por=v.alterada_por, origem=v.origem, evento=v.evento)
              for decisao, v in resultado.decisoes.items()]
    with transaction.atomic():
        StatusDecisao.objects.bulk_create(status)
