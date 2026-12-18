"""Única porta do módulo para a LLM (planos/sintese.md, S3.2; sintese/docs/0007 e 0008).

Pede pelo perfil de cada etapa, usando o retrato da configuração gravado na execução
(openrouter/docs/0003). Antes de cada chamada: filtro de sigilo (falha fechada), minimização e orçamento
(por execução e por usuário no mês). Depois: resposta vazia ou cortada é falha de esquema; o JSON é
revalidado contra o dataclass (sintese.esquemas), com nova tentativa limitada que mostra o erro ao modelo.
"""

import json
import logging
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.db.models import Count, Q, Sum
from django.utils import timezone

from openrouter import cliente, servico
from openrouter.models import Geracao, Modelo, Perfil

from . import esquemas, fonte, ordem
from .comum import estimar_tokens
from .minimizacao import minimizar
from .models import Extracao, OrdemDoEvento

logger = logging.getLogger(__name__)

# Etapa → chave do perfil (sintese/docs/0008).
PERFIS = {
    'ordenar': 'sintese-ordenar',
    'mapear': 'sintese-mapear',
    'vincular': 'sintese-vincular',
    'consolidar': 'sintese-consolidar',
    'narrar': 'sintese-narrar',
}


class ErroLLM(Exception):
    """Falha numa chamada da síntese; a mensagem pode ser mostrada ao usuário."""


class ConfiguracaoInvalida(ErroLLM):
    """Perfil ausente, inativo, com modelo bloqueado, sem saída JSON, ou sem provedor que atenda (ZDR)."""


class EnvioBloqueado(ErroLLM):
    """Conteúdo acima do teto de sigilo da execução (sintese/docs/0007): não sai."""


class OrcamentoEsgotado(ErroLLM):
    """A chamada passaria do teto de custo da execução ou do usuário no mês (D4)."""


class ErroDeEsquema(ErroLLM):
    """A resposta não seguiu o esquema, mesmo depois das novas tentativas."""


class ErroTransitorio(ErroLLM):
    """Limite de requisições, erro do provedor ou da conexão: vale tentar de novo mais tarde (pela tarefa)."""


@dataclass
class Resultado:
    dados: object  # a instância do dataclass do esquema
    geracoes: list  # as Geracao desta chamada (uma por tentativa)
    retrato: dict = None  # o retrato do perfil que respondeu


# Opcionais: entram na execução só se existirem e puderem ser usados. O reforço do MAP tem as mesmas
# instruções do sintese-mapear e outro modelo; é tentado quando o principal não acerta o esquema.
REFORCO_DO_MAP = 'mapear_reforco'
PERFIS_OPCIONAIS = {REFORCO_DO_MAP: 'sintese-mapear-reforco'}
SEMENTE = {REFORCO_DO_MAP: 'mapear'}  # de que etapa vêm o prompt inicial, a descrição e os limites

PROMPTS_PADRAO = Path(__file__).resolve().parent / 'prompts_padrao'

# Provisório: limite de resposta e raciocínio por etapa (max_tokens, raciocínio). O raciocínio é um teto em tokens
# (reasoning.max_tokens) ou um nível de esforço (reasoning.effort: low, medium, high, xhigh, max). Os modelos Claude 5.5
# ignoram o teto e só obedecem ao esforço (sintese/docs/0054); o raciocínio conta dentro do max_tokens.
LIMITES_PADRAO = {
    'ordenar': (4_000, 1_000),
    'mapear': (32_000, 'high'),  # 2026-12-18: esforço alto; 32 000 para o raciocínio não cortar a resposta (0054)
    'vincular': (4_000, 1_000),
    'consolidar': (16_000, 4_000),
    'narrar': (16_000, 4_000),
}

# Temperatura por etapa (sintese/docs/0045): zero onde a tarefa é extração, classificação ou estado; uma margem mínima
# na redação. Modelo que não aceita o parâmetro (Claude Haiku 5.5) o ignora: o OpenRouter o descarta.
TEMPERATURA_PADRAO = {'ordenar': '0', 'mapear': '0', 'vincular': '0', 'consolidar': '0', 'narrar': '0.15'}
DESCRICOES = {
    'ordenar': 'Síntese: ordem dos documentos de cada evento',
    'mapear': 'Síntese: extração estruturada de cada peça',
    'vincular': 'Síntese: a que documento anterior a peça se refere',
    'consolidar': 'Síntese: estado do processo ao fim de cada fase',
    'narrar': 'Síntese: narrativa de cada fase, com citações',
}


# --- perfis e teto de sigilo ----------------------------------------------------------------------

def criar_perfis(modelos):
    """Cria os perfis que faltam ({etapa: identificador do modelo}); {chave: criado?}. Não altera os existentes.

    Nascem com o prompt de prompts_padrao, ZDR e sem coleta de dados (sintese/docs/0007 e 0008). Os opcionais
    só são criados se o modelo deles for informado.
    """
    resultado = {}
    for etapa, chave in {**PERFIS, **PERFIS_OPCIONAIS}.items():
        if Perfil.objects.filter(chave=chave).exists():
            resultado[chave] = False
            continue
        identificador = modelos.get(etapa)
        if not identificador and etapa in PERFIS_OPCIONAIS:
            continue
        if not identificador:
            raise ConfiguracaoInvalida(f'Informe o modelo da etapa "{etapa}" para criar o perfil {chave}.')
        modelo = Modelo.objects.utilizaveis().filter(identificador=identificador).first()
        if modelo is None:
            raise ConfiguracaoInvalida(f'O modelo {identificador} não está liberado no catálogo (admin do OpenRouter).')
        semente = SEMENTE.get(etapa, etapa)
        max_tokens, raciocinio = LIMITES_PADRAO[semente]
        Perfil.objects.create(
            chave=chave, descricao=DESCRICOES[semente] + (' (reforço)' if semente != etapa else ''), modelo=modelo,
            prompt_sistema=(PROMPTS_PADRAO / f'{PERFIS[semente]}.md').read_text(encoding='utf-8').strip(),
            max_tokens=max_tokens, parametros_extras={'reasoning': _raciocinio(raciocinio)},
            temperatura=Decimal(TEMPERATURA_PADRAO[semente]),
            negar_coleta_dados=True, somente_zdr=True,
        )
        resultado[chave] = True
    return resultado


def _raciocinio(valor):
    """Objeto "reasoning" do perfil: nível de esforço (texto) ou teto em tokens (número)."""
    return {'effort': valor} if isinstance(valor, str) else {'max_tokens': valor}


def modo_de_saida(identificador):
    """'json_schema' (saída estruturada), 'json_object' (só JSON; esquema no prompt) ou '' (nenhum)."""
    suportados = set(Modelo.objects.filter(identificador=identificador)
                     .values_list('parametros_suportados', flat=True).first() or [])
    if 'structured_outputs' in suportados:
        return 'json_schema'
    return 'json_object' if 'response_format' in suportados else ''


def retratos_dos_perfis():
    """{etapa: retrato} dos quatro perfis, ou ConfiguracaoInvalida dizendo o que falta."""
    retratos = {}
    for etapa, chave in PERFIS.items():
        try:
            retrato = servico.retrato(chave)
        except servico.PerfilIndisponivel as exc:
            raise ConfiguracaoInvalida(f'{exc} Rode "manage.py criar_perfis_sintese" ou ajuste no admin.') from None
        if not modo_de_saida(retrato['modelo']):
            raise ConfiguracaoInvalida(f'O modelo {retrato["modelo"]} do perfil "{chave}" não aceita resposta em JSON.')
        retratos[etapa] = retrato
    for etapa, chave in PERFIS_OPCIONAIS.items():
        try:
            retrato = servico.retrato(chave)
        except servico.PerfilIndisponivel:
            continue
        if modo_de_saida(retrato['modelo']):
            retratos[etapa] = retrato
    return retratos


def apto_a_sigilo(retrato):
    """Perfil com provedores sem retenção (ZDR) e que não treinam com os dados (sintese/docs/0007)."""
    provider = retrato.get('provider') or {}
    return provider.get('zdr') is True and provider.get('data_collection') == 'deny'


def teto_de_sigilo(retratos):
    """O maior nível de sigilo que a execução pode enviar: o configurado, se todos os perfis forem aptos; senão 0."""
    if retratos and all(apto_a_sigilo(r) for r in retratos.values()):
        return settings.SINTESE['SIGILO_MAXIMO_PROVEDOR']
    return 0


def fixar_perfis(execucao):
    """Grava na execução o retrato dos perfis e o teto de sigilo que vale para ela (antes do retrato do processo)."""
    retratos = retratos_dos_perfis()
    execucao.perfis = retratos
    execucao.teto_sigilo = teto_de_sigilo(retratos)
    execucao.save(update_fields=['perfis', 'teto_sigilo'])
    return execucao


# --- orçamento ------------------------------------------------------------------------------------

def origem(execucao, etapa):
    return f'sintese:{execucao.pk}:{etapa}'


def gasto_da_execucao(execucao):
    return Geracao.objects.filter(origem__startswith=f'sintese:{execucao.pk}:').aggregate(
        total=Sum('custo'))['total'] or Decimal(0)


def uso_por_etapa(execucoes):
    """{etapa: resumo das gerações (n, falhas, custo, entrada, saída)} das execuções dadas (ids), pela origem
    "sintese:<execução>:<etapa>". Só contagens e somas, para sintese.estatisticas."""
    ids = {str(pk) for pk in execucoes}
    por_etapa = {}
    for linha in (Geracao.objects.filter(origem__startswith='sintese:').values('origem')
                  .annotate(n=Count('id'), falhas=Count('id', filter=Q(sucesso=False)), custo=Sum('custo'),
                            entrada=Sum('tokens_entrada'), saida=Sum('tokens_saida'))):
        _, execucao, etapa = (linha['origem'].split(':', 2) + [''])[:3]
        if execucao not in ids:
            continue
        soma = por_etapa.setdefault(etapa or '?', dict.fromkeys(('n', 'falhas', 'custo', 'entrada', 'saida'), 0))
        for chave in soma:
            soma[chave] += linha[chave] or 0
    return por_etapa


def gasto_do_mes(usuario, agora=None):
    agora = timezone.localtime(agora or timezone.now())
    inicio = agora.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return Geracao.objects.filter(usuario=usuario, origem__startswith='sintese:', criado_em__gte=inicio).aggregate(
        total=Sum('custo'))['total'] or Decimal(0)


def estimar_custo(retrato, tokens_entrada):
    """Estimativa para mais: a entrada estimada e o máximo de saída do perfil (ou o padrão do orçamento)."""
    modelo = Modelo.objects.filter(identificador=retrato['modelo']).first()
    saida = retrato.get('max_tokens') or settings.SINTESE['ORCAMENTO']['TOKENS_SAIDA_ESTIMADOS']
    preco_entrada = (modelo.preco_entrada if modelo else None) or Decimal(0)
    preco_saida = (modelo.preco_saida if modelo else None) or Decimal(0)
    return preco_entrada * tokens_entrada + preco_saida * saida


# Provisório (calibrar com Geracao.tokens_entrada): o que vai ao modelo, além do índice, por etapa.
TOKENS_POR_PECA_NO_CONTEXTO = 1_500  # extração de uma peça na consolidação e na narrativa
TOKENS_DO_RESIDUO = 4_000  # começo da peça e candidatos, na camada 4 da vinculação
TOKENS_FIXOS_DA_FASE = 2_000  # estado anterior, delta e cabeçalhos


@dataclass
class Estimativa:
    mapear: Decimal
    vincular: Decimal
    consolidar: Decimal
    unidades: int  # unidades que vão ao modelo
    no_cache: int  # unidades já analisadas antes (custo zero)
    fases: int
    ordenar: Decimal = Decimal(0)  # a ordem dos documentos de cada evento (sintese/docs/0048)
    eventos: int = 0  # eventos com vários documentos que vão ao modelo
    eventos_no_cache: int = 0  # eventos já ordenados antes (custo zero)

    @property
    def total(self):
        return self.ordenar + self.mapear + self.vincular + self.consolidar


def estimar_execucao(execucao):
    """Estimativa para mais do custo da execução preparada, pelos preços do catálogo (D5: mostrada sempre).

    MAP: cada unidade não formal que não está no cache. Vinculação: como se toda peça analisada fosse à
    camada 4. Consolidação e narrativa: duas chamadas por fase com peça analisada.
    """
    retratos = execucao.perfis or {}
    indice = estimar_tokens(execucao.indice)
    unidades = list(execucao.unidades.filter(formal=False).select_related('documento'))
    usuario = execucao.sintese.usuario
    hash_mapear = hash_do_retrato(retratos['mapear']) if 'mapear' in retratos else ''
    em_cache = set(Extracao.objects.filter(usuario=usuario, retrato_hash=hash_mapear,
                                           versao_esquema=esquemas.VERSAO_EXTRACAO_PECA,
                                           unidade_sha256__in=[u.sha256 for u in unidades])
                   .values_list('unidade_sha256', flat=True))
    a_mapear = [u for u in unidades if u.sha256 not in em_cache]
    mapear = sum((estimar_custo(retratos['mapear'], indice + u.tokens) for u in a_mapear), Decimal(0))
    pecas = {u.documento_id for u in unidades}
    vincular = estimar_custo(retratos['vincular'], indice + TOKENS_DO_RESIDUO) * len(pecas) if pecas else Decimal(0)
    documentos = {d.pk: d.evento for d in execucao.documentos.filter(pk__in=pecas)}
    fases = [f for f in execucao.fases.all() if any(f.contem(ev) for ev in documentos.values())]
    consolidar = Decimal(0)
    for f in fases:
        n = sum(1 for ev in documentos.values() if f.contem(ev))
        tokens = indice + TOKENS_FIXOS_DA_FASE + TOKENS_POR_PECA_NO_CONTEXTO * n
        consolidar += estimar_custo(retratos['consolidar'], tokens) + estimar_custo(retratos['narrar'], tokens)
    ordenar, eventos, eventos_no_cache = _estimar_ordem(execucao, indice)
    return Estimativa(mapear=mapear, vincular=vincular, consolidar=consolidar, unidades=len(a_mapear),
                      no_cache=len(unidades) - len(a_mapear), fases=len(fases), ordenar=ordenar, eventos=eventos,
                      eventos_no_cache=eventos_no_cache)


def _estimar_ordem(execucao, indice):
    """(custo, eventos a ordenar, eventos já no cache) da ordem dos documentos de cada evento (sintese/docs/0048).
    Execução sem o perfil (replay de uma anterior à 0048) não ordena: custo zero."""
    retrato = (execucao.perfis or {}).get('ordenar')
    if not retrato:
        return Decimal(0), 0, 0
    do_retrato, usuario = hash_do_retrato(retrato), execucao.sintese.usuario
    custo, eventos, no_cache = Decimal(0), 0, 0
    for evento, documentos in ordem.eventos_a_ordenar(execucao).items():
        bloco = ordem.bloco_do_evento(execucao, evento, documentos)
        if OrdemDoEvento.objects.filter(execucao__sintese__usuario=usuario, chave=ordem.chave_do_bloco(bloco),
                                        retrato_hash=do_retrato, situacao__in=OrdemDoEvento.COM_ORDEM).exists():
            no_cache += 1
            continue
        eventos += 1
        custo += estimar_custo(retrato, indice + estimar_tokens(bloco))
    return custo, eventos, no_cache


def verificar_orcamento(execucao, estimativa):
    tetos = settings.SINTESE['ORCAMENTO']
    if gasto_da_execucao(execucao) + estimativa > Decimal(tetos['POR_EXECUCAO_USD']):
        raise OrcamentoEsgotado(f'A síntese passaria do teto de US$ {tetos["POR_EXECUCAO_USD"]} por execução.')
    usuario = execucao.sintese.usuario
    if gasto_do_mes(usuario) + estimativa > Decimal(tetos['POR_USUARIO_MES_USD']):
        raise OrcamentoEsgotado(f'O teto mensal de US$ {tetos["POR_USUARIO_MES_USD"]} em sínteses foi atingido.')


# --- chamada --------------------------------------------------------------------------------------

def verificar_sigilo(execucao, retrato, niveis):
    """Falha fechada: nível ausente, acima do teto da execução, ou conteúdo sigiloso para perfil não apto."""
    for nivel in niveis:
        if nivel is None or nivel > execucao.teto_sigilo:
            raise EnvioBloqueado('Conteúdo acima do teto de sigilo desta execução: não enviado ao modelo.')
        if nivel > 0 and not apto_a_sigilo(retrato):
            raise EnvioBloqueado('Conteúdo sigiloso só vai a perfis com ZDR e sem coleta de dados.')


def _sensiveis(execucao):
    if not hasattr(execucao, '_sensiveis'):
        execucao._sensiveis = fonte.dados_sensiveis(execucao.sintese.usuario, execucao.sintese.processo_id)
    return execucao._sensiveis


def _instrucao_de_formato(esquema):
    """No modo json_object, o esquema vai numa mensagem do código (o prompt do perfil é só instrução)."""
    return {'role': 'system', 'content': 'Responda somente com um objeto JSON que siga este JSON Schema:\n'
                                         + json.dumps(esquemas.json_schema(esquema), ensure_ascii=False)}


def chamar(execucao, etapa, mensagens, esquema, niveis_sigilo, *, validar=None, perfil=None):
    """Chama o modelo do perfil da etapa e devolve o Resultado validado contra `esquema` (um dataclass).

    `mensagens`: as do usuário, em ordem (texto; o prompt do perfil vem do retrato). `niveis_sigilo`: os
    níveis dos documentos cujo conteúdo vai nas mensagens. `validar(dados, enviadas)`: validação semântica
    sobre as mensagens como foram enviadas (já minimizadas); levanta esquemas.SaidaInvalida, que conta como
    resposta fora do esquema. `perfil`: usar o retrato de outra etapa (escalonamento), mantendo a origem.
    """
    retrato = (execucao.perfis or {}).get(perfil or etapa)
    if not retrato:
        raise ConfiguracaoInvalida(f'A execução não tem o perfil da etapa "{perfil or etapa}".')
    verificar_sigilo(execucao, retrato, niveis_sigilo)
    sensiveis = _sensiveis(execucao)
    enviadas = [minimizar(m, sensiveis) for m in mensagens]
    conversa = [{'role': 'user', 'content': m} for m in enviadas]
    modo = modo_de_saida(retrato['modelo'])
    if not modo:
        raise ConfiguracaoInvalida(f'O modelo {retrato["modelo"]} não aceita resposta em JSON.')
    if modo == 'json_object':
        conversa = [_instrucao_de_formato(esquema), *conversa]
    formato = esquemas.response_format(esquema, estrito=modo == 'json_schema')

    geracoes = []
    tentativas = 1 + settings.SINTESE['LLM']['NOVAS_TENTATIVAS_DE_ESQUEMA']
    for tentativa in range(1, tentativas + 1):
        entrada = sum(estimar_tokens(m['content']) for m in conversa) + estimar_tokens(retrato['prompt_sistema'])
        verificar_orcamento(execucao, estimar_custo(retrato, entrada))
        resposta = _completar(execucao, etapa, retrato, conversa, formato)
        geracoes.append(resposta.geracao)
        try:
            dados = _interpretar(resposta, esquema)
            if validar:
                validar(dados, enviadas)
            return Resultado(dados=dados, geracoes=geracoes, retrato=retrato)
        except esquemas.SaidaInvalida as exc:
            logger.info('execucao=%s etapa=%s: resposta fora do esquema na tentativa %d (%s)',
                        execucao.pk, etapa, tentativa, exc)
            if tentativa == tentativas:
                raise ErroDeEsquema(f'O modelo não respondeu no formato esperado ({exc}).') from None
            conversa = [*conversa, {'role': 'assistant', 'content': resposta.texto or ''},
                        {'role': 'user', 'content': f'A resposta não segue o esquema: {exc}. Responda de novo, '
                                                    'só com o JSON corrigido.'}]


def _completar(execucao, etapa, retrato, conversa, formato):
    try:
        return servico.completar(retrato, conversa, usuario=execucao.sintese.usuario,
                                 origem=origem(execucao, etapa), response_format=formato)
    except servico.PerfilIndisponivel as exc:
        raise ConfiguracaoInvalida(str(exc)) from None
    except cliente.ErroOpenRouter as exc:
        mensagem = str(exc).lower()
        status = _status(exc.status)
        if status == 404 or 'no endpoints' in mensagem or 'data policy' in mensagem:
            raise ConfiguracaoInvalida(f'Nenhum provedor do modelo {retrato["modelo"]} atende à política de dados '
                                       f'do perfil (ZDR, sem coleta). Escolha outro modelo. ({exc})') from None
        if status is None or status in (408, 429) or status >= 500:
            raise ErroTransitorio(str(exc)) from None
        raise ErroLLM(str(exc)) from None


def _status(valor):
    """O status HTTP do erro como inteiro (o corpo do erro às vezes o traz como texto); None se não houver."""
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _interpretar(resposta, esquema):
    motivo = resposta.geracao.motivo_fim
    if motivo == 'length':
        raise esquemas.SaidaInvalida('a resposta foi cortada pelo limite de tokens')
    texto = (resposta.texto or '').strip()
    if not texto:
        raise esquemas.SaidaInvalida('resposta vazia')
    if texto.startswith('```'):  # alguns modelos cercam o JSON com ```json ... ```
        texto = texto.strip('`').removeprefix('json').strip()
    try:
        dados = json.loads(texto)
    except ValueError:
        raise esquemas.SaidaInvalida('a resposta não é JSON válido') from None
    return esquemas.validar(esquema, dados)


def hash_do_retrato(retrato):
    return servico.hash_do_retrato(retrato)

