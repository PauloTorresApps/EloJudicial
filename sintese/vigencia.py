"""Vigência das decisões (planos/sintese.md, S5): varredura ordenada, sem LLM (regra R1).

Regra em sintese/dados/vigencia.toml (escolhida pelo responsável em 2026-12-07: só pelo recurso). Do
documento mais antigo ao mais recente, pelos vínculos da execução:
- recurso que recorre de uma decisão a deixa com recurso pendente;
- julgamento que aprecia o recurso a deixa como diz o resultado (reformada, parcialmente reformada, mantida).
Resultado indeterminado ou fora da tabela não muda nada. Revogação e reconsideração ficam para a S7.
"""

from django.db import transaction

from .models import StatusDecisao
from .tabelas import vigencia
from .vinculos import Pecas

Situacao = StatusDecisao.Situacao


def calcular(pecas, vinculos, ate=None):
    """{decisão: (situação, último recurso, julgamento que alterou)} para cada ato decisório.

    `ate`: só os documentos até esta posição (chave_ordem), para a vigência ao fim de uma fase (S7)."""
    regra = vigencia()
    recurso, julgamento = regra['recurso'], regra['julgamento']
    documentos = [d for d in pecas.documentos if ate is None or d.chave_ordem <= ate]
    estado = {d.pk: [Situacao.VIGENTE, None, None] for d in documentos if pecas.tipo(d) in regra['decisorios']}
    por_origem = {}
    for v in vinculos:
        por_origem.setdefault(v.origem_id, []).append(v)
    recorridas = {}  # recurso.pk → [decisões recorridas]

    for documento in documentos:
        tipo = pecas.tipo(documento)
        for v in sorted(por_origem.get(documento.pk, []), key=lambda v: v.destino.chave_ordem):
            if tipo in recurso['tipos'] and v.relacao in recurso['relacoes'] and v.destino_id in estado:
                recorridas.setdefault(documento.pk, []).append(v.destino_id)
                atual = estado[v.destino_id]
                if atual[0] in (Situacao.VIGENTE, Situacao.MANTIDA):
                    atual[0] = Situacao.RECURSO_PENDENTE
                atual[1] = documento
            if tipo in julgamento['tipos'] and v.relacao in julgamento['relacoes'] and v.destino_id in recorridas:
                nova = julgamento['resultados'].get(pecas.resultado(documento))
                if nova is None:
                    continue
                for decisao in recorridas[v.destino_id]:
                    estado[decisao] = [Situacao(nova), v.destino, documento]
    por_pk = {d.pk: d for d in documentos}
    return {por_pk[pk]: tuple(valores) for pk, valores in estado.items()}


def aplicar(execucao):
    """Grava a vigência de cada ato decisório da execução. Idempotente por execução."""
    if execucao.status_decisoes.exists():
        return
    vinculos = list(execucao.vinculos.select_related('destino'))
    status = [StatusDecisao(execucao=execucao, documento=decisao, situacao=situacao, recurso=recurso,
                            alterada_por=alterada_por)
              for decisao, (situacao, recurso, alterada_por) in calcular(Pecas(execucao), vinculos).items()]
    with transaction.atomic():
        StatusDecisao.objects.bulk_create(status)
