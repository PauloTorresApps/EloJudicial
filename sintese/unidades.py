"""Unidades de análise (planos/sintese.md, S2): em que pedaços cada documento vai à LLM.

Determinístico (regra R1). Só documentos com texto e dentro do teto de sigilo viram unidades:
- tipo formal (sintese/dados/tipos_formais.toml): uma unidade marcada `formal`, que não vai à LLM;
- documento que cabe em SINTESE['UNIDADES']['MAX_TOKENS']: uma unidade;
- maior: faixas de páginas, com SOBREPOSICAO_PAGINAS repetidas entre faixas seguidas.
Páginas sem texto aproveitável entram como sinal (paginas_sem_texto). Autos digitalizados (muitas páginas,
a maioria por OCR) são só detectados: alerta bloco_nao_segmentado.
"""

import hashlib

from django.conf import settings
from django.db import transaction

from . import fonte
from .comum import estimar_tokens
from .models import Alerta, DocumentoAnalisado, UnidadeAnalise
from .tabelas import tipo_formal


def montar_texto(paginas):
    """O texto de uma faixa de páginas, como vai à LLM: cada página precedida do seu número."""
    return '\n\n'.join(f'[página {p.numero}]\n{p.texto.strip()}' for p in paginas)


def faixas(paginas, max_tokens, sobreposicao):
    """Divide as páginas (em ordem) em faixas de até max_tokens; uma página maior que o limite fica sozinha."""
    resultado, atual, tokens = [], [], 0
    for p in paginas:
        custo = estimar_tokens(p.texto)
        if atual and tokens + custo > max_tokens:
            resultado.append(atual)
            atual = atual[-sobreposicao:] if 0 < sobreposicao < len(atual) else []
            tokens = sum(estimar_tokens(q.texto) for q in atual)
        atual.append(p)
        tokens += custo
    if atual:
        resultado.append(atual)
    return resultado


def montar_unidades(execucao):
    """Grava as unidades e os alertas de autos digitalizados da execução. Idempotente por execução."""
    if execucao.unidades.exists():
        return
    limites = settings.SINTESE['UNIDADES']
    usuario = execucao.sintese.usuario
    unidades, alertas = [], []
    for documento in execucao.documentos.filter(situacao__in=DocumentoAnalisado.COM_TEXTO):
        paginas = fonte.paginas(usuario, documento.arquivo_id) if documento.arquivo_id else []
        if not paginas:
            continue
        formal = tipo_formal(documento.descricao)
        grupos = [paginas] if formal else faixas(paginas, limites['MAX_TOKENS'], limites['SOBREPOSICAO_PAGINAS'])
        for ordem, grupo in enumerate(grupos, start=1):
            texto = montar_texto(grupo)
            qualidades = [p.qualidade for p in grupo if p.qualidade is not None]
            unidades.append(UnidadeAnalise(
                execucao=execucao, documento=documento, ordem=ordem, pagina_inicial=grupo[0].numero,
                pagina_final=grupo[-1].numero, formal=formal, tokens=estimar_tokens(texto),
                sha256=hashlib.sha256(texto.encode('utf-8')).hexdigest(),
                paginas_sem_texto=sum(1 for p in grupo if p.situacao in fonte.PAGINAS_SEM_TEXTO),
                qualidade_media=sum(qualidades) / len(qualidades) if qualidades else None,
            ))
        por_ocr = sum(1 for p in paginas if p.metodo != fonte.METODO_NATIVO)
        if len(paginas) >= limites['AUTOS_MIN_PAGINAS'] and por_ocr >= limites['AUTOS_FRACAO_OCR'] * len(paginas):
            alertas.append(Alerta(
                execucao=execucao, regra='bloco_nao_segmentado', nivel=Alerta.Nivel.AVISO,
                documentos=[documento.id_documento],
                mensagem=f'Evento {documento.numero_exibido}: {len(paginas)} páginas, {por_ocr} por OCR. Parece um '
                         'bloco de autos digitalizados (vários atos num só arquivo); a síntese o trata como um '
                         'documento só.'))
    with transaction.atomic():
        UnidadeAnalise.objects.bulk_create(unidades)
        Alerta.objects.bulk_create(alertas)
