"""Consolidação por fase (planos/sintese.md, S7): o delta do estado e a narrativa, pela LLM.

Para cada fase, em ordem:
1. perfil `sintese-consolidar`: recebe o índice, o estado ao fim da fase anterior, a vigência das decisões
   e o que o MAP extraiu das peças da fase (mais o resumo das peças anteriores ligadas a elas pelo grafo da
   S5); devolve só o delta (esquemas.DeltaFase), que sintese.estado confere e aplica;
2. perfil `sintese-narrar`: recebe a mesma fase e o delta aplicado (e a perspectiva escolhida pelo usuário,
   sintese/docs/0012); devolve a narrativa com as citações [doc:<id>], conferidas contra o índice (existem e
   não são posteriores à fase).

O texto bruto das peças não vai: só as extrações. Fase sem peça analisada não chama a LLM.
Devolve o resultado; quem grava e encadeia a próxima fase é execucao.registrar_fase.
"""

import json
import logging
from dataclasses import asdict, dataclass

from . import esquemas, estado, llm, perspectiva
from .montagem import sem_ids
from .comum import identificador
from .esquemas import DeltaFase, NarrativaDaFase
from .models import EstadoFase, NarrativaFase
from .tabelas import tpu_fases
from .vinculos import Pecas

logger = logging.getLogger(__name__)


class ConsolidacaoFalhou(Exception):
    """A fase não pôde ser consolidada; a mensagem explica o motivo ao usuário."""


@dataclass
class ResultadoFase:
    situacao: str  # EstadoFase.Situacao
    delta: dict
    estado: dict
    narrativa: str
    origem_narrativa: str  # NarrativaFase.Origem
    geracao_estado: object = None
    geracao_narrativa: object = None
    alerta: str = ''  # motivo da narrativa automática, quando houver


def nome_da_fase(fase):
    nome = tpu_fases()['fases'].get(fase.tipo, fase.tipo)
    ciclo = f' ({fase.ciclo}º ciclo)' if fase.ciclo > 1 else ''
    if fase.evento_inicial is None:
        return f'{nome}{ciclo}'
    return f'{nome}{ciclo}, eventos {fase.evento_inicial} a {fase.evento_final}'


# --- contexto -------------------------------------------------------------------------------------

class Contexto:
    """O que vai ao modelo sobre uma fase, e os níveis de sigilo dos documentos cujo conteúdo vai junto."""

    def __init__(self, execucao, fase, anterior):
        self.execucao, self.fase, self.anterior = execucao, fase, anterior
        self.pecas = Pecas(execucao)
        self.fases = list(execucao.fases.order_by('ordem'))
        self.documentos = estado.documentos_da_fase(self.pecas, self.fases, fase)
        self.analisados = [d for d in self.documentos if d.pk in self.pecas.extracoes]
        self.vinculos = list(execucao.vinculos.select_related('origem', 'destino'))
        # Até o fim da fase: os documentos até o último evento dela (o último da fase, ou o último antes dela, se
        # ela não tem documento) e os movimentos até o último evento (a situação do processo e a vigência pelos
        # movimentos mudam mesmo em fase sem peça).
        self.ate, self.ate_evento = estado.ate_o_fim_da_fase(self.pecas, fase)
        self.ids_da_fase = {d.id_documento for d in self.documentos}
        self.ids_ate_a_fase = {d.id_documento for d in self.pecas.documentos if d.chave_ordem <= self.ate}
        self.decisoes = estado.com_vigencia(anterior, self.pecas, self.vinculos, self.ate, self.ate_evento)['decisoes']
        self.niveis = [d.nivel_sigilo for d in self.analisados]
        # Para conferir o delta (estado.problemas): os polos do processo, gravados na preparação, e o tipo e a
        # posição de cada documento, para os efeitos sobre decisões anteriores.
        self.polos = frozenset(p['polo'] for p in execucao.partes)
        self.tipos = {d.id_documento: self.pecas.tipo(d) for d in self.pecas.documentos}
        self.ordem = {d.id_documento: d.chave_ordem for d in self.pecas.documentos}
        self.decisorios = {d.id_documento for d in self.pecas.documentos if self.pecas.decisorio(d)}

    def _peca(self, d):
        linhas = [f'[doc:{d.id_documento}] evento {d.numero_exibido} — {d.descricao or "tipo não informado"}']
        extracao = self.pecas.extracoes.get(d.pk)
        if not extracao:
            linhas.append(f'  (não analisada: {d.get_situacao_display().lower()})')
            return '\n'.join(linhas)
        linhas.append(f'  tipo: {extracao["tipo_de_ato"]}; autor: {extracao["autor"]}; '
                      f'resultado: {self.pecas.resultado(d) or "nao_se_aplica"}')
        if extracao['divergencia']:
            linhas.append('  atenção: o resultado é incerto, os trechos da peça divergem')
        linhas.extend(f'  resumo ({rotulo}): {texto}' if rotulo else f'  resumo: {texto}' for rotulo, texto in extracao['resumos'])
        linhas.extend(f'  {i["tipo"]}: {i["descricao"]}' + (f' (para: {i["destinatario"]})' if i['destinatario'] else '')
                      + (f' (prazo: {i["prazo_dias"]} dias)' if i['prazo_dias'] else '') for i in extracao['itens'])
        for v in self.vinculos:
            if v.origem_id == d.pk:
                linhas.append(f'  {v.relacao} [doc:{v.destino.id_documento}] (evento {v.destino.numero_exibido})')
        if situacao := self.decisoes.get(d.id_documento):
            linhas.append(f'  vigência: {situacao}')
        return '\n'.join(linhas)

    def ligadas_antes(self):
        """As peças anteriores à fase a que as peças da fase se ligam (contexto dirigido pelo grafo)."""
        vistas, linhas = set(), []
        for v in self.vinculos:
            destino = v.destino
            if (v.origem.id_documento in self.ids_da_fase and destino.id_documento not in self.ids_da_fase
                    and destino.pk not in vistas and destino.pk in self.pecas.extracoes):
                vistas.add(destino.pk)
                resumo = self.pecas.extracoes[destino.pk]['resumo']
                linhas.append(f'[doc:{destino.id_documento}] evento {destino.numero_exibido} — '
                              f'{destino.descricao or "tipo não informado"}: {resumo}')
                self.niveis.append(destino.nivel_sigilo)
        return linhas

    def bloco_da_fase(self):
        partes = [f'FASE {self.fase.ordem}: {nome_da_fase(self.fase)}', '', 'PEÇAS DA FASE (na ordem do processo):']
        partes.extend(self._peca(d) for d in self.documentos)
        if ligadas := self.ligadas_antes():
            partes.extend(['', 'PEÇAS ANTERIORES LIGADAS ÀS DESTA FASE:', *ligadas])
        return '\n'.join(partes)


def _json(dados):
    return json.dumps(dados, ensure_ascii=False, indent=1, sort_keys=True)


def _estado_para_o_modelo(dados):
    """O estado sem o histórico (o modelo só precisa da situação atual de cada item), com os efeitos já
    registrados sobre decisões, para não serem declarados de novo."""
    modelo = {'itens': {k: {c: v for c, v in item.items() if c != 'historico'} for k, item in dados['itens'].items()},
              'efeitos': [{c: v for c, v in e.items() if c != 'fase'} for e in dados.get('efeitos', [])],
              'decisoes': dados['decisoes']}
    if processo := dados.get('processo'):
        modelo['situacao_do_processo'] = processo['situacao']
    return modelo


# --- chamadas -------------------------------------------------------------------------------------

def _consolidar(contexto):
    bloco = contexto.bloco_da_fase()
    mensagens = [f'ÍNDICE DO PROCESSO\n\n{contexto.execucao.indice}',
                 'ESTADO AO FIM DA FASE ANTERIOR (JSON)\n' + _json(_estado_para_o_modelo(contexto.anterior)),
                 bloco]

    def validar(delta, _enviadas):
        erros = estado.problemas(delta, contexto.anterior, contexto.ids_da_fase, contexto.ids_ate_a_fase,
                                 polos=contexto.polos, tipos=contexto.tipos, ordem=contexto.ordem,
                                 decisorios=contexto.decisorios)
        if erros:
            raise esquemas.SaidaInvalida('; '.join(erros[:10]))

    resultado = llm.chamar(contexto.execucao, 'consolidar', mensagens, DeltaFase, contexto.niveis, validar=validar)
    return resultado.dados, resultado.geracoes[-1], bloco


def _narrar(contexto, bloco, delta, novo):
    mensagens = [f'ÍNDICE DO PROCESSO\n\n{contexto.execucao.indice}', bloco,
                 'MUDANÇAS DO ESTADO NESTA FASE (JSON)\n' + _json(asdict(delta)),
                 'ESTADO AO FIM DA FASE (JSON)\n' + _json(_estado_para_o_modelo(novo))]
    if instrucao := perspectiva.instrucao(contexto.execucao.perspectiva):  # sintese/docs/0012
        mensagens.append(instrucao)

    def validar(narrativa, _enviadas):
        erros = []
        if not narrativa.paragrafos:
            erros.append('paragrafos: escreva ao menos um parágrafo')
        for i, paragrafo in enumerate(narrativa.paragrafos):
            citados = estado.citacoes(paragrafo)
            if not citados:
                erros.append(f'paragrafos[{i}]: cite as peças como [doc:<id>]')
            erros.extend(f'paragrafos[{i}]: [doc:{c}] não existe no índice ou é posterior à fase'
                         for c in citados if identificador(c) not in contexto.ids_ate_a_fase)
        if erros:
            raise esquemas.SaidaInvalida('; '.join(erros[:10]))

    resultado = llm.chamar(contexto.execucao, 'narrar', mensagens, NarrativaDaFase, contexto.niveis, validar=validar)
    return '\n\n'.join(p.strip() for p in resultado.dados.paragrafos), resultado.geracoes[-1]


def narrativa_automatica(contexto):
    """Texto sem LLM: a lista das peças da fase, com as citações."""
    if not contexto.documentos:
        return 'Nenhum documento juntado nesta fase.'
    linhas = [f'- Evento {d.numero_exibido}: {d.descricao or "documento"} [doc:{d.id_documento}]'
              for d in contexto.documentos]
    return 'Peças da fase (sem narrativa):\n\n' + '\n'.join(linhas)


def consolidar_fase(execucao, fase, anterior):
    """O ResultadoFase da fase. ConsolidacaoFalhou se o delta não sair (a execução falha: o estado das fases
    seguintes dependeria dele). Erros transitórios (llm.ErroTransitorio) sobem para a tarefa."""
    contexto = Contexto(execucao, fase, anterior)
    if not contexto.analisados:
        novo = estado.com_vigencia(anterior, contexto.pecas, contexto.vinculos, contexto.ate, contexto.ate_evento)
        return ResultadoFase(EstadoFase.Situacao.SEM_PECAS, {}, novo, narrativa_automatica(contexto),
                             NarrativaFase.Origem.AUTOMATICA)
    try:
        delta, geracao, bloco = _consolidar(contexto)
    except llm.ErroTransitorio:
        raise
    except llm.ErroLLM as exc:
        raise ConsolidacaoFalhou(sem_ids(f'Fase {fase.ordem} ({nome_da_fase(fase)}): {exc}', contexto.pecas.documentos)) from None
    novo = estado.com_vigencia(estado.aplicar(anterior, delta, fase.ordem), contexto.pecas, contexto.vinculos,
                               contexto.ate, contexto.ate_evento)
    resultado = ResultadoFase(EstadoFase.Situacao.CONSOLIDADA, asdict(delta), novo, '', NarrativaFase.Origem.LLM,
                              geracao_estado=geracao)
    try:
        resultado.narrativa, resultado.geracao_narrativa = _narrar(contexto, bloco, delta, novo)
    except llm.ErroTransitorio:
        raise
    except llm.ErroLLM as exc:
        logger.info('execucao=%s fase=%s: narrativa automática (%s)', execucao.pk, fase.ordem, type(exc).__name__)
        resultado.narrativa = narrativa_automatica(contexto)
        resultado.origem_narrativa = NarrativaFase.Origem.AUTOMATICA
        resultado.alerta = sem_ids(str(exc), contexto.pecas.documentos)
    return resultado
