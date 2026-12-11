"""Conferência do quadro da Olhadinha contra o gabarito anotado (planos/olhadinha.md, E9; sintese/docs/0027).

Só lê o banco: o quadro é montado como na tela (sintese.olhadinha), sem chamar o modelo. Os casos reais ficam em
sintese/avaliacao/real/, fora do git; o formato está em sintese/avaliacao/exemplo.toml.
"""

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import olhadinha
from .models import Execucao, StatusDecisao

PASTA_REAL = Path(__file__).resolve().parent / 'avaliacao' / 'real'
NEUTRA = 'neutra'


@dataclass
class Resultado:
    arquivo: str
    caso: object
    descricao: str
    falhas: list[str] = field(default_factory=list)
    conferidos: int = 0

    @property
    def ok(self):
        return not self.falhas


def _digitos(numero):
    return re.sub(r'\D', '', numero)


def execucao_do_caso(dados):
    if dados.get('execucao'):
        return Execucao.objects.filter(pk=dados['execucao']).first()
    candidatas = (Execucao.objects.filter(sintese__processo__numero__in=[dados['processo'], _digitos(dados['processo'])],
                                          intimacoes__isnull=False).order_by('-pk'))
    return candidatas.first()


def secao(texto, numero):
    """O texto da pergunta `numero` do quadro (até a próxima ### )."""
    for bloco in re.split(r'^### ', texto, flags=re.M):
        if bloco.startswith(f'{numero}.'):
            return bloco
    return ''


def conferir(caminho):
    caminho = Path(caminho)
    dados = tomllib.loads(caminho.read_text(encoding='utf-8'))
    r = Resultado(caminho.name, dados.get('caso', '?'), dados.get('descricao', ''))
    e = execucao_do_caso(dados)
    if e is None:
        r.falhas.append(f'nenhuma execução com Olhadinha do processo {dados.get("processo")}')
        return r
    visoes = dados.get('visoes', [NEUTRA])
    quadros = {}
    for v in visoes:
        q = olhadinha.Quadro(e, None if v == NEUTRA else v)
        quadros[v] = q.markdown() if e.fases.exists() else ''
    final = q.final if visoes else {}

    if esperada := dados.get('situacao_do_processo'):
        r.conferidos += 1
        obtida = (final.get('processo') or {}).get('situacao', 'sem movimento')
        if obtida != esperada:
            r.falhas.append(f'situação do processo: esperada {esperada}, obtida {obtida}')

    status = {s.documento.numero_exibido: s.situacao
              for s in StatusDecisao.objects.filter(execucao=e).select_related('documento')}
    for documento, esperada in dados.get('decisoes', {}).items():
        r.conferidos += 1
        if status.get(documento) != esperada:
            r.falhas.append(f'decisão do evento {documento}: esperada {esperada}, obtida '
                            f'{status.get(documento, "sem vigência calculada")}')

    for chave, deve in (('esperado', True), ('proibido', False)):
        for regra in dados.get(chave, []):
            for v in [regra['visao']] if 'visao' in regra else visoes:
                r.conferidos += 1
                texto = secao(quadros.get(v, ''), regra['pergunta'])
                if (regra['contem'].casefold() in texto.casefold()) != deve:
                    r.falhas.append(f'pergunta {regra["pergunta"]}, visão {v}: '
                                    + ('falta' if deve else 'não devia ter') + f' "{regra["contem"]}"')
    return r


def casos():
    return sorted(PASTA_REAL.glob('*.toml'))
