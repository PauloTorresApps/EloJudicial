"""Fases do processo (planos/sintese.md, S6): pela TPU, determinísticas, sem LLM (regra R1).

Tabela em sintese/dados/tpu_fases.toml (validada no 🛑 C3); árvore da TPU no módulo tpu, atualizada a
partir do SGT do CNJ pelo admin (sintese/docs/0055). Um código da tabela vale para os seus descendentes: o código do movimento é
procurado do próprio para os ancestrais, e vale o mais próximo que estiver na tabela.

- A primeira fase vem da classe do processo (a mesma busca pelos ancestrais; fora das listas, postulação).
- Cada movimento que é marco de outra fase abre uma fase nova; marco da fase atual não abre nada. Marco de
  fase anterior abre um novo ciclo dela. Na fase recursal, o julgamento é o do recurso: não abre fase.
- Reabertura (reativação, desarquivamento) volta à fase inicial da classe.
- Movimento sem código da TPU (outros tribunais): a fase sai do tipo do documento juntado no evento.
- Fase longa em trechos (sintese/docs/0037, tabela [trechos]): na fase de cumprimento, a progressão, a regressão,
  a unificação, o livramento, a extinção da pena... abrem um trecho novo da mesma fase (antes dos marcos de fase:
  a extinção, sob Julgamento na TPU, não abre ciclo de julgamento); e um trecho com eventos com peças demais é
  dividido por tamanho.
"""

from django.db import transaction

from .models import Fase
from .tabelas import ancestrais, tipo_formal, tpu_fases

Origem = Fase.Origem
REABERTURA = 'reabertura'
FASE_PADRAO = 'postulacao'


def fase_inicial(classe_codigo):
    listas = tpu_fases()['fase_inicial']
    for codigo in ancestrais('classes', classe_codigo):
        for fase, codigos in listas.items():
            if codigo in codigos:
                return fase
    return FASE_PADRAO


def _marcos():
    return {codigo: fase for fase, codigos in tpu_fases()['marcos'].items() for codigo in codigos}


def marco(movimento, descricoes_dos_documentos):
    """(fase, origem, código TPU) se o movimento abre uma fase; None se não abre."""
    if movimento.codigo_tpu:
        marcos = _marcos()
        for codigo in ancestrais('movimentos', movimento.codigo_tpu):
            if codigo in marcos:
                fase = marcos[codigo]
                return fase, Origem.REABERTURA if fase == REABERTURA else Origem.MOVIMENTO, movimento.codigo_tpu
        return None
    por_documento = {d.strip().upper(): fase for fase, descricoes in tpu_fases()['fallback_documento'].items()
                     for d in descricoes}
    for descricao in descricoes_dos_documentos:
        if fase := por_documento.get((descricao or '').strip().upper()):
            return fase, Origem.DOCUMENTO, None
    return None


def marco_de_trecho(fase, movimento):
    """O nome do marco se o movimento abre um trecho novo da `fase` (tabela [trechos]); None se não abre."""
    regra = tpu_fases().get('trechos', {}).get(fase)
    if not regra or not movimento.codigo_tpu:
        return None
    nomes = {m['codigo']: m['nome'] for m in regra['marcos']}
    return next((nomes[c] for c in ancestrais('movimentos', movimento.codigo_tpu) if c in nomes), None)


def calcular(classe_codigo, movimentos, documentos):
    """[{tipo, ciclo, evento_inicial, evento_final, origem, codigo_tpu}] na ordem do processo."""
    inicial = fase_inicial(classe_codigo)
    movimentos = sorted(movimentos, key=lambda m: m.numero)
    descricoes = {}
    for d in documentos:
        descricoes.setdefault(d.evento, []).append(d.descricao)
    primeiro = movimentos[0].numero if movimentos else None
    fases = [dict(tipo=inicial, ciclo=1, evento_inicial=primeiro, origem=Origem.CLASSE, codigo_tpu=None, trecho='')]
    for mv in movimentos:
        if nome := marco_de_trecho(fases[-1]['tipo'], mv):
            if mv.numero != fases[-1]['evento_inicial']:
                fases.append(dict(fases[-1], evento_inicial=mv.numero, origem=Origem.TRECHO, codigo_tpu=mv.codigo_tpu,
                                  trecho=f'desde a {nome}, evento {mv.numero}'))
            continue
        achado = marco(mv, descricoes.get(mv.numero, []))
        if achado is None:
            continue
        tipo, origem, codigo = achado
        if tipo == REABERTURA:
            tipo = inicial
        if mv.numero == fases[-1]['evento_inicial']:
            if len(fases) > 1:
                continue  # dois marcos no mesmo evento: vale o primeiro
            fases.pop()  # marco já no primeiro evento: a fase da classe não chega a existir
        atual = fases[-1]['tipo'] if fases else None
        if tipo == atual or (tipo == 'julgamento' and atual == 'recursal'):
            continue
        ciclo = 1 + len({f['ciclo'] for f in fases if f['tipo'] == tipo})
        fases.append(dict(tipo=tipo, ciclo=ciclo, evento_inicial=mv.numero, origem=origem, codigo_tpu=codigo, trecho=''))
    fases = _por_tamanho(fases, documentos)
    for anterior, seguinte in zip(fases, fases[1:]):
        anterior['evento_final'] = seguinte['evento_inicial'] - 1
    fases[-1]['evento_final'] = movimentos[-1].numero if movimentos else None
    return fases


def _por_tamanho(fases, documentos):
    """Divide em partes iguais o trecho de uma fase com [trechos] que tem mais de `max_eventos_com_pecas` eventos com
    peça (documento não formal); cada parte seguinte começa num evento com peça ("continuação")."""
    regras = tpu_fases().get('trechos', {})
    com_pecas = sorted({d.evento for d in documentos if d.evento and not tipo_formal(d.descricao)})
    saida = []
    for i, f in enumerate(fases):
        limite = regras.get(f['tipo'], {}).get('max_eventos_com_pecas')
        fim = fases[i + 1]['evento_inicial'] - 1 if i + 1 < len(fases) else None
        saida.append(f)
        if not limite or f['evento_inicial'] is None:
            continue
        eventos = [e for e in com_pecas if e >= f['evento_inicial'] and (fim is None or e <= fim)]
        partes = -(-len(eventos) // limite)  # em partes iguais: sem um último pedaço de um ou dois eventos
        tamanho = -(-len(eventos) // partes) if partes else 0
        for inicio in eventos[tamanho::tamanho] if partes > 1 else ():
            saida.append(dict(f, evento_inicial=inicio, origem=Origem.TAMANHO, codigo_tpu=None, trecho='continuação'))
    return saida


def montar_fases(execucao, classe_codigo):
    """Grava as fases da execução a partir do retrato (MovimentoAnalisado e DocumentoAnalisado). Idempotente."""
    if execucao.fases.exists():
        return
    fases = calcular(classe_codigo, list(execucao.movimentos.all()), list(execucao.documentos.all()))
    with transaction.atomic():
        Fase.objects.bulk_create(Fase(execucao=execucao, ordem=i, **f) for i, f in enumerate(fases, start=1))


def nome_da_fase(fase):
    nome = tpu_fases()['fases'].get(fase.tipo, fase.tipo)
    ciclo = f' ({fase.ciclo}º ciclo)' if fase.ciclo > 1 else ''
    ciclo += f' ({fase.trecho})' if fase.trecho else ''  # trecho de fase longa (sintese/docs/0037)
    if fase.evento_inicial is None:
        return f'{nome}{ciclo}'
    return f'{nome}{ciclo}, eventos {fase.evento_inicial} a {fase.evento_final}'


def fase_do_evento(fases, evento):
    """A fase (das `fases` da execução, em ordem) em que o evento cai."""
    return next((f for f in fases if f.contem(evento)), fases[-1] if fases else None)
