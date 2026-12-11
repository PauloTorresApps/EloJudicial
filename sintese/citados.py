"""Documentos citados por peças lidas e não ingeridos (sintese/docs/0040). Determinístico, sem LLM (regra R1).

Uma peça que diz "conforme noticiado pelo Chefe da Cadeia Pública (evento 109)" se apoia nos documentos do evento
109. Se eles não foram ingeridos, a síntese não tem o fato, e a ligação da peça fica indeterminada. A preparação
procura essas citações no texto das peças lidas e registra o alerta `citacao_nao_ingerida`, com o documento que
cita primeiro e os não ingeridos depois. A tela da estimativa e a da síntese pronta oferecem ingeri-los (a
seleção sugerida da atualização, judicial/docs/0019); a ligação não repete, para essas peças, o aviso vago de
vínculo indeterminado.

Ficam de fora os documentos formais (ciência, intimação, mandado: sintese/dados/tipos_formais.toml) e os de áudio,
vídeo e imagem, que não dão texto para a síntese.
"""

import re
from dataclasses import dataclass

from . import mapeamento
from .models import Alerta, DocumentoAnalisado
from .tabelas import tipo_formal

REGRA = 'citacao_nao_ingerida'
CITACAO_DE_EVENTO = re.compile(r'\beventos?\s*(?:n[º°o.]*\s*)?(\d{1,5})\b', re.IGNORECASE)
SEM_TEXTO = ('audio/', 'video/', 'image/')


@dataclass
class Citacao:
    citante: DocumentoAnalisado
    eventos: dict  # {evento citado: [documentos não ingeridos]}

    @property
    def faltantes(self):
        return [d for docs in self.eventos.values() for d in docs]


def eventos_citados(texto):
    return {int(n) for n in CITACAO_DE_EVENTO.findall(texto or '')}


def texto_da_peca(documento):
    """O texto de todas as unidades da peça, na ordem ('' se mudou desde a preparação)."""
    partes = []
    for unidade in documento.unidades.order_by('ordem'):
        try:
            partes.append(mapeamento.texto_da_unidade(unidade))
        except mapeamento.TextoMudou:
            return ''
    return '\n'.join(partes)


def _aproveitavel(documento):
    return (documento.situacao == DocumentoAnalisado.Situacao.NAO_INGERIDO and not tipo_formal(documento.descricao)
            and not (documento.mimetype or '').lower().startswith(SEM_TEXTO))


def procurar(execucao):
    """[Citacao] das peças lidas que citam eventos anteriores com documentos aproveitáveis não ingeridos."""
    documentos = list(execucao.documentos.order_by('chave_ordem'))
    faltantes = {}
    for d in documentos:
        if d.evento is not None and _aproveitavel(d):
            faltantes.setdefault(d.evento, []).append(d)
    if not faltantes:
        return []
    achadas = []
    for d in documentos:
        if d.evento is None or d.situacao not in DocumentoAnalisado.COM_TEXTO or not d.unidades.exists():
            continue
        citados = {n: faltantes[n] for n in sorted(eventos_citados(texto_da_peca(d))) if n < d.evento and n in faltantes}
        if citados:
            achadas.append(Citacao(d, citados))
    return achadas


def _rotulos(documentos):
    return ', '.join(f'{d.numero_exibido} ({d.descricao or "tipo não informado"})' for d in documentos)


def alertas(execucao):
    """Os alertas `citacao_nao_ingerida` (não gravados): documentos = [o que cita, *os não ingeridos]."""
    saida = []
    for c in procurar(execucao):
        eventos = ', '.join(map(str, c.eventos))
        plural = len(c.eventos) > 1
        saida.append(Alerta(
            execucao=execucao, regra=REGRA, nivel=Alerta.Nivel.AVISO,
            documentos=[c.citante.id_documento, *(d.id_documento for d in c.faltantes)],
            mensagem=f'Evento {c.citante.numero_exibido} ({c.citante.descricao or "tipo não informado"}) cita '
                     f'{"os eventos" if plural else "o evento"} {eventos}, com documentos não ingeridos: '
                     f'{_rotulos(c.faltantes)}. Ingira-os para a síntese ter o que a peça cita.'))
    return saida


def ids_faltantes(execucao):
    """Os id_documento não ingeridos citados, pelos alertas gravados na preparação (sem repetir, na ordem)."""
    vistos = []
    for a in execucao.alertas.filter(regra=REGRA).order_by('pk'):
        for i in a.documentos[1:]:
            if i not in vistos:
                vistos.append(i)
    return vistos


def citantes(execucao):
    """Os id_documento das peças que citam documentos não ingeridos."""
    return {a.documentos[0] for a in execucao.alertas.filter(regra=REGRA)}
