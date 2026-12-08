"""Fases do processo (planos/sintese.md, S6): pela TPU, determinísticas, sem LLM (regra R1).

Tabela em sintese/dados/tpu_fases.toml (validada no 🛑 C3); árvore da TPU em sintese/dados/tpu (gerada
por manage.py gerar_tpu). Um código da tabela vale para os seus descendentes: o código do movimento é
procurado do próprio para os ancestrais, e vale o mais próximo que estiver na tabela.

- A primeira fase vem da classe do processo (a mesma busca pelos ancestrais; fora das listas, postulação).
- Cada movimento que é marco de outra fase abre uma fase nova; marco da fase atual não abre nada. Marco de
  fase anterior abre um novo ciclo dela. Na fase recursal, o julgamento é o do recurso: não abre fase.
- Reabertura (reativação, desarquivamento) volta à fase inicial da classe.
- Movimento sem código da TPU (outros tribunais): a fase sai do tipo do documento juntado no evento.
"""

from django.db import transaction

from .models import Fase
from .tabelas import ancestrais, tpu_fases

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


def calcular(classe_codigo, movimentos, documentos):
    """[{tipo, ciclo, evento_inicial, evento_final, origem, codigo_tpu}] na ordem do processo."""
    inicial = fase_inicial(classe_codigo)
    movimentos = sorted(movimentos, key=lambda m: m.numero)
    descricoes = {}
    for d in documentos:
        descricoes.setdefault(d.evento, []).append(d.descricao)
    primeiro = movimentos[0].numero if movimentos else None
    fases = [dict(tipo=inicial, ciclo=1, evento_inicial=primeiro, origem=Origem.CLASSE, codigo_tpu=None)]
    for mv in movimentos:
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
        ciclo = 1 + sum(f['tipo'] == tipo for f in fases)
        fases.append(dict(tipo=tipo, ciclo=ciclo, evento_inicial=mv.numero, origem=origem, codigo_tpu=codigo))
    for anterior, seguinte in zip(fases, fases[1:]):
        anterior['evento_final'] = seguinte['evento_inicial'] - 1
    fases[-1]['evento_final'] = movimentos[-1].numero if movimentos else None
    return fases


def montar_fases(execucao, classe_codigo):
    """Grava as fases da execução a partir do retrato (MovimentoAnalisado e DocumentoAnalisado). Idempotente."""
    if execucao.fases.exists():
        return
    fases = calcular(classe_codigo, list(execucao.movimentos.all()), list(execucao.documentos.all()))
    with transaction.atomic():
        Fase.objects.bulk_create(Fase(execucao=execucao, ordem=i, **f) for i, f in enumerate(fases, start=1))


def fase_do_evento(fases, evento):
    """A fase (das `fases` da execução, em ordem) em que o evento cai."""
    return next((f for f in fases if f.contem(evento)), fases[-1] if fases else None)
