"""Avaliação da síntese com casos sintéticos (planos/sintese.md, S11; sintese/docs/0034).

Um caso é um processo fictício escrito num arquivo TOML de sintese/avaliacao/sinteticos/ (formato no LEIA-ME de
lá): partes, eventos com os textos dos documentos e o gabarito do que a síntese deve trazer. O comando
avaliar_sintese grava o processo para o usuário próprio da avaliação (fonte.gravar_processo_sintetico), gera a
síntese com o modelo de verdade quando pedido e confere a execução contra o gabarito por este módulo, que só lê o
banco e não chama o modelo.

Os limiares (sintese/avaliacao/limiares.toml) são provisórios até o C4: o relatório de calibração mostra como os
casos ficaram diante deles, para apoiar a decisão humana, sem mudá-los.
"""

import re
import statistics
import tomllib
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from django.contrib.auth import get_user_model
from django.utils import timezone

from . import fonte, gabarito, olhadinha
from .models import Execucao, StatusDecisao, VersaoSintese

PASTA = Path(__file__).resolve().parent / 'avaliacao'
PASTA_SINTETICOS = PASTA / 'sinteticos'
LIMIARES = PASTA / 'limiares.toml'
USUARIO = 'avaliacao-sintese'
ORIGEM_FICTICIA = '9999'  # o código de origem (OOOO) dos números fictícios: nenhuma unidade o usa

Estado = Execucao.Estado
PRONTAS = (Estado.CONSOLIDADA, Estado.CONFIRMADA)
TERMINAIS = (*PRONTAS, Estado.FALHOU, Estado.REJEITADA, Estado.DESCARTADA)
ESTADOS_DO_GABARITO = {'consolidada': PRONTAS, 'falhou': (Estado.FALHOU,)}
QUALIFICACOES = {'FIS', 'JUR', 'AUT', 'ORP', 'EDP'}


class CasoInvalido(ValueError):
    """O arquivo do caso não segue o formato; a mensagem diz o arquivo e o campo."""


@dataclass(frozen=True)
class Caso:
    arquivo: str
    descricao: str
    numero: str  # só os dígitos
    classe: int
    classe_descricao: str
    perspectiva: str
    partes: tuple
    eventos: tuple
    gabarito: dict

    @property
    def numero_formatado(self):
        return fonte.formatar_numero_processo(self.numero)


# --- leitura dos casos -----------------------------------------------------------------------------------------

def digito_verificador(numero):
    """Os dois dígitos verificadores do número CNJ (Resolução CNJ 65/2008, módulo 97) de NNNNNNN AAAA J TR OOOO."""
    n, ano, j, tr, origem = numero
    return f'{98 - int(f"{n}{ano}{j}{tr}{origem}00") % 97:02d}'


def _numero(valor, arquivo):
    m = re.fullmatch(r'(\d{7})-(\d{2})\.(\d{4})\.(\d)\.(\d{2})\.(\d{4})', valor or '')
    if not m:
        raise CasoInvalido(f'{arquivo}: numero deve ser um número CNJ formatado (NNNNNNN-DD.AAAA.J.TR.OOOO).')
    n, dv, ano, j, tr, origem = m.groups()
    if origem != ORIGEM_FICTICIA:
        raise CasoInvalido(f'{arquivo}: o número de um caso sintético usa a origem {ORIGEM_FICTICIA} (fictícia).')
    if dv != digito_verificador((n, ano, j, tr, origem)):
        raise CasoInvalido(f'{arquivo}: dígito verificador errado em {valor}; o certo é '
                           f'{digito_verificador((n, ano, j, tr, origem))}.')
    return re.sub(r'\D', '', valor)


def sigla(descricao):
    """A sigla do rótulo, como o eproc faz (DENÚNCIA → DENUNCIA): letras sem acento, em maiúsculas."""
    sem_acento = unicodedata.normalize('NFKD', descricao.upper()).encode('ascii', 'ignore').decode()
    return re.sub(r'[^A-Z]', '', sem_acento)[:12] or 'DOC'


def _data(valor, arquivo, n):
    if isinstance(valor, datetime):
        return timezone.make_aware(valor) if timezone.is_naive(valor) else valor
    raise CasoInvalido(f'{arquivo}: evento {n} sem data e hora (ex.: data = 2024-03-05T14:00:00).')


def ler(caminho):
    """O caso do arquivo, validado; CasoInvalido se algo não segue o formato."""
    caminho = Path(caminho)
    arquivo = caminho.name
    try:
        dados = tomllib.loads(caminho.read_text(encoding='utf-8'))
    except tomllib.TOMLDecodeError as exc:
        raise CasoInvalido(f'{arquivo}: TOML inválido ({exc}).') from None
    numero = _numero(dados.get('numero'), arquivo)
    partes = []
    for p in dados.get('partes', []):
        if not p.get('polo') or not p.get('nome') or p.get('tipo', 'FIS') not in QUALIFICACOES:
            raise CasoInvalido(f'{arquivo}: parte sem polo ou nome, ou com tipo fora de {sorted(QUALIFICACOES)}.')
        partes.append((p['polo'], p['nome'], p.get('tipo', 'FIS')))
    eventos = []
    for n, ev in enumerate(dados.get('eventos', []), start=1):
        if not ev.get('descricao'):
            raise CasoInvalido(f'{arquivo}: evento {n} sem descricao.')
        docs = []
        for i, d in enumerate(ev.get('documentos', []), start=1):
            paginas = d.get('paginas') or ([d['texto']] if d.get('texto') else [])
            if not d.get('tipo') or not paginas:
                raise CasoInvalido(f'{arquivo}: documento {n}.{i} sem tipo ou sem texto.')
            docs.append(fonte.DocumentoSintetico(
                id_documento=f'sint{numero[:7]}e{n:03d}d{i}', descricao=d['tipo'], rotulo=f'{sigla(d["tipo"])}{i}',
                paginas=tuple(paginas), nivel_sigilo=d.get('sigilo', 0), ingerido=d.get('ingerido', True)))
        eventos.append(fonte.EventoSintetico(numero=n, data_hora=_data(ev.get('data'), arquivo, n),
                                             descricao=ev['descricao'], codigo_tpu=ev.get('tpu'),
                                             documentos=tuple(docs)))
    if not eventos or not partes:
        raise CasoInvalido(f'{arquivo}: o caso precisa de partes e eventos.')
    datas = [ev.data_hora for ev in eventos]
    if datas != sorted(datas):
        raise CasoInvalido(f'{arquivo}: os eventos devem estar em ordem de data (o número é a posição na lista).')
    gab = dados.get('gabarito', {})
    if gab.get('estado', 'consolidada') not in ESTADOS_DO_GABARITO:
        raise CasoInvalido(f'{arquivo}: gabarito.estado deve ser {" ou ".join(ESTADOS_DO_GABARITO)}.')
    return Caso(arquivo=arquivo, descricao=dados.get('descricao', ''), numero=numero, classe=int(dados['classe']),
                classe_descricao=dados.get('classe_descricao', ''), perspectiva=dados.get('perspectiva', 'neutra'),
                partes=tuple(partes), eventos=tuple(eventos), gabarito=gab)


def casos(caminhos=()):
    return [ler(c) for c in (caminhos or sorted(PASTA_SINTETICOS.glob('*.toml')))]


def limiares():
    return tomllib.loads(LIMIARES.read_text(encoding='utf-8'))


# --- o usuário e os processos da avaliação ---------------------------------------------------------------------

def usuario():
    """O usuário próprio da avaliação: não entra no sistema (sem senha, inativo) e não tem credencial do tribunal;
    o gasto da avaliação fica separado do de qualquer pessoa."""
    Usuario = get_user_model()
    u, criado = Usuario.objects.get_or_create(username=USUARIO, defaults={'is_active': False})
    if criado:
        u.set_unusable_password()
        u.save(update_fields=['password'])
    return u


def gravar(caso, dono):
    """Grava o processo do caso para o usuário da avaliação; devolve o id do processo."""
    return fonte.gravar_processo_sintetico(dono, caso.numero, caso.classe, caso.classe_descricao, caso.partes,
                                           caso.eventos)


def execucao_do_caso(caso, dono):
    """A execução mais recente do caso que não foi descartada (a avaliada)."""
    return (Execucao.objects.filter(sintese__usuario=dono, sintese__processo__numero=caso.numero)
            .exclude(estado=Estado.DESCARTADA).order_by('-pk').first())


# --- conferência ------------------------------------------------------------------------------------------------

@dataclass
class Resultado:
    caso: Caso
    execucao: Execucao | None = None
    falhas: list[str] = field(default_factory=list)
    conferidos: int = 0
    citacoes_inexistentes: int = 0
    abaixo_do_limiar: list[str] = field(default_factory=list)

    @property
    def avaliado(self):
        return self.execucao is not None and self.execucao.estado in TERMINAIS

    @property
    def acerto(self):
        return (self.conferidos - len(self.falhas)) / self.conferidos if self.conferidos else 1.0

    @property
    def ok(self):
        return self.avaliado and not self.falhas and not self.abaixo_do_limiar

    def conferir(self, condicao, falha):
        self.conferidos += 1
        if not condicao:
            self.falhas.append(falha)


def _opcoes(contem):
    return [contem] if isinstance(contem, str) else list(contem)


def _tem(texto, contem):
    return any(c.casefold() in texto.casefold() for c in _opcoes(contem))


def conferir(caso, e, tetos=None):
    """Confere a execução `e` do caso contra o gabarito e os limiares."""
    tetos = tetos if tetos is not None else limiares()
    r = Resultado(caso, e)
    if e is None:
        r.falhas.append('nenhuma execução do caso: rode avaliar_sintese --gerar')
        return r
    if e.estado not in TERMINAIS:
        r.falhas.append(f'a execução #{e.pk} ainda está em andamento ({e.get_estado_display()})')
        return r
    g = caso.gabarito
    esperado = g.get('estado', 'consolidada')
    r.conferir(e.estado in ESTADOS_DO_GABARITO[esperado],
               f'estado: esperado {esperado}, obtido {e.estado}')
    regras = set(e.alertas.values_list('regra', flat=True))
    r.citacoes_inexistentes = e.alertas.filter(regra='citacao_inexistente').count()
    for regra in g.get('alertas', []):
        r.conferir(regra in regras, f'falta o alerta {regra}')
    for regra in g.get('sem_alertas', []):
        r.conferir(regra not in regras, f'não devia ter o alerta {regra}')
    if 'fases' in g:
        obtidas = list(e.fases.order_by('ordem').values_list('tipo', flat=True))
        r.conferir(obtidas == g['fases'], f'fases: esperadas {g["fases"]}, obtidas {obtidas}')
    if e.estado in PRONTAS:
        _conferir_conteudo(r, e, g)
    elif g.get('decisoes') or g.get('esperado'):
        r.falhas.append('a síntese não ficou pronta: o conteúdo do gabarito não foi conferido')

    if r.citacoes_inexistentes > tetos.get('citacoes_inexistentes_max', 0):
        r.abaixo_do_limiar.append(f'{r.citacoes_inexistentes} citação(ões) inexistente(s)')
    if e.estado in PRONTAS and e.escore is not None and e.escore < tetos.get('escore_minimo', 0):
        r.abaixo_do_limiar.append(f'escore {e.escore} abaixo de {tetos["escore_minimo"]}')
    if r.acerto < tetos.get('acerto_minimo', 0):
        r.abaixo_do_limiar.append(f'acerto {r.acerto:.0%} abaixo de {tetos["acerto_minimo"]:.0%}')
    return r


def _conferir_conteudo(r, e, g):
    status = {s.documento.numero_exibido: s.situacao
              for s in StatusDecisao.objects.filter(execucao=e).select_related('documento')}
    for documento, esperada in g.get('decisoes', {}).items():
        r.conferir(status.get(documento) == esperada,
                   f'decisão do evento {documento}: esperada {esperada}, obtida {status.get(documento, "sem vigência")}')
    texto = VersaoSintese.objects.filter(execucao=e, numero=1).values_list('markdown', flat=True).first() or ''
    quadros = {}

    def onde(regra):
        if 'pergunta' not in regra:
            return texto, 'síntese'
        visao = regra.get('visao', gabarito.NEUTRA)
        if visao not in quadros:
            quadros[visao] = olhadinha.Quadro(e, None if visao == gabarito.NEUTRA else visao).markdown()
        return gabarito.secao(quadros[visao], regra['pergunta']), f'Olhadinha, pergunta {regra["pergunta"]}'

    for chave, deve in (('esperado', True), ('proibido', False)):
        for regra in g.get(chave, []):
            trecho, lugar = onde(regra)
            r.conferir(_tem(trecho, regra['contem']) == deve,
                       f'{lugar}: ' + ('falta' if deve else 'não devia ter') + ' ' + ' ou '.join(repr(c) for c in _opcoes(regra['contem'])))


# --- calibração --------------------------------------------------------------------------------------------------

def calibracao(resultados, tetos):
    """[(métrica, limiar, valores, quantos passam)] dos casos avaliados: só informa, não muda os limiares (C4)."""
    avaliados = [r for r in resultados if r.avaliado]
    prontos = [r for r in avaliados if r.execucao.estado in PRONTAS and r.execucao.escore is not None]
    linhas = []
    for nome, chave, valores, passa in (
        ('citações inexistentes', 'citacoes_inexistentes_max', [r.citacoes_inexistentes for r in avaliados],
         lambda v, t: v <= t),
        ('escore', 'escore_minimo', [r.execucao.escore for r in prontos], lambda v, t: v >= t),
        ('acerto do gabarito', 'acerto_minimo', [r.acerto for r in avaliados], lambda v, t: v >= t),
    ):
        limiar = tetos.get(chave)
        linhas.append({'metrica': nome, 'limiar': limiar, 'percentual': chave == 'acerto_minimo', 'valores': sorted(valores),
                       'mediana': statistics.median(valores) if valores else None,
                       'passam': sum(1 for v in valores if limiar is None or passa(v, limiar)), 'casos': len(valores)})
    return linhas

