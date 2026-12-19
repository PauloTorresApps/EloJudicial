"""MAP: extração estruturada de cada unidade (planos/sintese.md, S4).

Para cada unidade: confere o texto (o SHA-256 gravado no S2), procura no cache do usuário (sintese/docs/0006),
e só então chama o perfil `sintese-mapear` com o índice do processo no começo e a peça depois. A resposta
passa pela validação semântica: referências a documentos que existem no índice e são anteriores à peça ou do
mesmo evento (os anexos que ela junta, sintese/docs/0019),
trechos copiados literalmente do texto enviado, na página indicada. Esgotadas as novas tentativas, escala
uma vez para o perfil opcional `sintese-mapear-reforco` (outro modelo, mesmas instruções), se ele existir.

Devolve o desfecho; quem grava o MapeamentoUnidade e move o contador é execucao.registrar_mapeamento.
"""

import dataclasses
import hashlib
import logging
import re
from dataclasses import dataclass

from django.db import IntegrityError, transaction

from . import esquemas, fonte, leitura_vazia, llm
from .comum import identificador
from .esquemas import VERSAO_EXTRACAO_PECA, VERSOES_COMPATIVEIS_DA_EXTRACAO, ExtracaoPeca
from .models import Extracao, MapeamentoUnidade
from .unidades import montar_texto

logger = logging.getLogger(__name__)
Situacao = MapeamentoUnidade.Situacao

_PAGINA = re.compile(r'^\[página (\d+)\]$', re.MULTILINE)
_ESPACOS = re.compile(r'\s+')
MAX_PROBLEMAS = 10  # na mensagem de volta ao modelo


@dataclass
class Desfecho:
    situacao: str
    extracao: Extracao | None = None
    motivo: str = ''


class TextoMudou(Exception):
    """O texto da unidade não é mais o que foi gravado no S2 (arquivo reprocessado no meio)."""


# --- mensagens ------------------------------------------------------------------------------------

def texto_da_unidade(unidade):
    """O texto como vai ao modelo, conferido com o SHA-256 gravado ao montar a unidade."""
    documento = unidade.documento
    paginas = [p for p in fonte.paginas(unidade.execucao.sintese.usuario, documento.arquivo_id)
               if unidade.pagina_inicial <= p.numero <= unidade.pagina_final] if documento.arquivo_id else []
    texto = montar_texto(paginas)
    if hashlib.sha256(texto.encode('utf-8')).hexdigest() != unidade.sha256:
        raise TextoMudou()
    return texto


def mensagens(unidade, texto):
    documento = unidade.documento
    total = documento.unidades.count()
    trecho = f'; trecho {unidade.ordem} de {total}' if total > 1 else ''
    cabecalho = (f'PEÇA EM ANÁLISE: evento {documento.numero_exibido} [doc:{documento.id_documento}] '
                 f'{documento.rotulo or "—"} — {documento.descricao or "tipo não informado"}; '
                 f'páginas {unidade.pagina_inicial} a {unidade.pagina_final}{trecho}.')
    return [f'ÍNDICE DO PROCESSO\n\n{unidade.execucao.indice}', f'{cabecalho}\n\n{texto}']


# --- validação semântica --------------------------------------------------------------------------

def normalizar(texto):
    return _ESPACOS.sub(' ', texto).strip().casefold()


# Numeração impressa no PDF ("Página 16 de 16", "página 3/10"), já normalizada: não é conteúdo da peça.
_NUMERACAO = re.compile(r'\bp[áa]gina \d+ ?(?:de|/) ?\d+\b')


def _sem_numeracao(texto_normalizado):
    return _ESPACOS.sub(' ', _NUMERACAO.sub(' ', texto_normalizado)).strip()


def _letras_e_numeros(texto):
    """Só as letras e os números, em minúsculas: o que sobra para comparar um trecho com a página (0020)."""
    return ''.join(c for c in _sem_numeracao(normalizar(texto)) if c.isalnum())


class Paginas:
    """As páginas enviadas ao modelo, para conferir se um trecho é cópia literal.

    A comparação usa só letras e números (sintese/docs/0020): espaços, pontuação e o hífen da palavra partida
    na quebra de linha não contam, porque o texto extraído de PDF os traz trocados ("C hefia", "Art, 41") e o
    modelo os corrige ao citar. As palavras continuam tendo de ser as mesmas, na mesma ordem.

    Vale o trecho que está na página indicada ou que atravessa a virada dela para a seguinte (ou da anterior
    para ela): a frase que começa no fim de uma página e termina na outra, com a numeração impressa no meio,
    é literal assim mesmo. O trecho precisa tocar a página indicada.
    """

    def __init__(self, texto):
        partes = _PAGINA.split(texto)
        self.faixas = {}  # número: (início, fim) no texto contínuo
        continuo = []
        posicao = 0
        for i in range(1, len(partes) - 1, 2):
            numero = int(partes[i])
            limpo = _letras_e_numeros(partes[i + 1])
            self.faixas[numero] = (posicao, posicao + len(limpo))
            continuo.append(limpo)
            posicao += len(limpo)
        self.continuo = ''.join(continuo)

    def __contains__(self, numero):
        return numero in self.faixas

    def confere(self, trecho, numero):
        """O trecho é cópia literal (pelas letras e números) da página `numero` ou da virada dela."""
        alvo = _letras_e_numeros(trecho)
        if not alvo or numero not in self.faixas:
            return False
        inicio_pagina, fim_pagina = self.faixas[numero]
        inicio = self.continuo.find(alvo)
        while inicio != -1:
            if inicio < fim_pagina and inicio + len(alvo) > inicio_pagina:
                return True
            inicio = self.continuo.find(alvo, inicio + 1)
        return False

    def pagina_do_trecho(self, trecho, numero):
        """A página em que o trecho é cópia literal: a indicada, se for; senão, se o trecho aparece uma vez só no
        texto enviado, a página dele (o modelo copiou o texto certo e errou o número, sintese/docs/0050). None se não
        está em nenhuma ou se aparece mais de uma vez fora da indicada ("Intime-se.", "Cumpra-se."): não há como
        saber de qual o modelo o tirou (sintese/docs/0053). Na virada, a página mais próxima da indicada."""
        if self.confere(trecho, numero):
            return numero
        alvo = _letras_e_numeros(trecho)
        if not alvo:
            return None
        ocorrencias = []
        inicio = self.continuo.find(alvo)
        while inicio != -1:
            ocorrencias.append(inicio)
            if len(ocorrencias) > 1:
                return None
            inicio = self.continuo.find(alvo, inicio + 1)
        if not ocorrencias:
            return None
        comeco, fim = ocorrencias[0], ocorrencias[0] + len(alvo)
        tocadas = [n for n, (i, f) in self.faixas.items() if comeco < f and fim > i]
        return min(tocadas, key=lambda n: (abs(n - numero), n)) if tocadas else None


def corrigir_pagina(trecho, paginas):
    """Confere o trecho e, se ele é literal em outra página das enviadas, corrige o número da página nele (0050).
    Devolve False se o trecho não é cópia literal de nenhuma página."""
    pagina = paginas.pagina_do_trecho(trecho.texto, trecho.pagina)
    if pagina is None:
        return False
    if pagina != trecho.pagina:
        logger.info('trecho atribuído à página %s, encontrado na página %s: página corrigida', trecho.pagina, pagina)
        trecho.pagina = pagina
    return True


def paginas_do_texto(texto):
    """As páginas, pelos marcadores '[página N]' de montar_texto."""
    return Paginas(texto)


def problemas(extracao, unidade, paginas):
    """Os problemas da extração, com a posição de cada um e sem copiar o conteúdo (os logs não o trazem)."""
    erros = []
    anteriores = {id_doc: (ordem, evento) for id_doc, ordem, evento
                  in unidade.execucao.documentos.values_list('id_documento', 'chave_ordem', 'evento')}
    posicao, evento = unidade.documento.chave_ordem, unidade.documento.evento

    def conferir_trecho(trecho, caminho):
        if corrigir_pagina(trecho, paginas):  # literal em alguma página enviada; o número é corrigido (0050)
            return
        if trecho.pagina not in paginas:
            erros.append(f'{caminho}.pagina: a página {trecho.pagina} não está entre as enviadas '
                         f'({unidade.pagina_inicial} a {unidade.pagina_final})')
        else:
            erros.append(f'{caminho}.texto: não é cópia literal do texto da página {trecho.pagina}')

    for i, fato in enumerate(extracao.fatos):
        conferir_trecho(fato.trecho, f'fatos[{i}].trecho')
    for i, item in enumerate(extracao.itens):
        conferir_trecho(item.trecho, f'itens[{i}].trecho')
    for i, ref in enumerate(extracao.referencias):
        caminho = f'referencias[{i}]'
        destino = anteriores.get(identificador(ref.documento))
        if destino is None:
            erros.append(f'{caminho}.documento: não existe no índice')
        elif destino[0] == posicao or (destino[0] > posicao and (evento is None or destino[1] != evento)):
            # Posterior só se for do mesmo evento: os anexos que a peça junta (0019). A vinculação ignora os
            # posteriores; a referência fica na extração, que é o que a peça diz.
            erros.append(f'{caminho}.documento: não é anterior à peça em análise nem anexo dela (mesmo evento)')
        conferir_trecho(ref.trecho, f'{caminho}.trecho')
    return erros


def validador(unidade):
    pediu_de_novo = []  # a leitura vazia é pedida de novo uma vez; se o modelo insistir, fica com a ressalva (0056)

    def validar(extracao, enviadas):
        erros = problemas(extracao, unidade, paginas_do_texto(enviadas[-1]))
        if erros:
            resto = f' (e mais {len(erros) - MAX_PROBLEMAS})' if len(erros) > MAX_PROBLEMAS else ''
            raise esquemas.SaidaInvalida('; '.join(erros[:MAX_PROBLEMAS]) + resto)
        if faltando := leitura_vazia.faltas_da_unidade(extracao, unidade):
            if not pediu_de_novo:
                pediu_de_novo.append(True)
                raise esquemas.SaidaInvalida(leitura_vazia.pedido(faltando, unidade))
            extracao.incertezas.append(leitura_vazia.ressalva(faltando))
    return validar


# --- cache e chamada ------------------------------------------------------------------------------

def em_cache(usuario, unidades, retrato_hash):
    """{sha256 da unidade: Extracao} reaproveitáveis: a da versão atual ou, sem ela, a de uma versão compatível que
    passa na conferência da leitura vazia (sintese/docs/0056)."""
    por_sha = {u.sha256: u for u in unidades}
    achadas = {}
    versoes = (VERSAO_EXTRACAO_PECA, *VERSOES_COMPATIVEIS_DA_EXTRACAO)
    for extracao in (Extracao.objects.filter(usuario=usuario, retrato_hash=retrato_hash, versao_esquema__in=versoes,
                                             unidade_sha256__in=list(por_sha))
                     .order_by('unidade_sha256', '-versao_esquema')):
        if extracao.unidade_sha256 in achadas:
            continue
        if (extracao.versao_esquema == VERSAO_EXTRACAO_PECA
                or leitura_vazia.aproveitavel(extracao.resultado, por_sha[extracao.unidade_sha256])):
            achadas[extracao.unidade_sha256] = extracao
    return achadas


def _no_cache(usuario, unidade, retrato):
    return em_cache(usuario, [unidade], llm.hash_do_retrato(retrato)).get(unidade.sha256)


def _perfis_de_tentativa(execucao):
    """['mapear'] e, se a execução tiver o perfil de reforço com outra configuração, 'mapear_reforco'."""
    retratos = execucao.perfis or {}
    reforco = retratos.get(llm.REFORCO_DO_MAP)
    if reforco and 'mapear' in retratos and llm.hash_do_retrato(reforco) != llm.hash_do_retrato(retratos['mapear']):
        return ['mapear', llm.REFORCO_DO_MAP]
    return ['mapear']


def _gravar(usuario, unidade, resultado):
    geracao = resultado.geracoes[-1]
    dados = dict(usuario=usuario, unidade_sha256=unidade.sha256, retrato_hash=llm.hash_do_retrato(resultado.retrato),
                 versao_esquema=VERSAO_EXTRACAO_PECA)
    try:
        with transaction.atomic():
            return Extracao.objects.create(**dados, resultado=dataclasses.asdict(resultado.dados), geracao=geracao,
                                           modelo_usado=geracao.modelo_usado if geracao else '')
    except IntegrityError:  # outra execução do mesmo usuário gravou a mesma análise antes
        return Extracao.objects.get(**dados)


def mapear(unidade):
    """O Desfecho do MAP da unidade. Erros transitórios (llm.ErroTransitorio) sobem para a tarefa tentar de novo."""
    execucao = unidade.execucao
    usuario = execucao.sintese.usuario
    documento = unidade.documento
    if unidade.formal:
        return Desfecho(Situacao.DISPENSADA)
    perfis = _perfis_de_tentativa(execucao)
    for perfil in perfis:
        if retrato := (execucao.perfis or {}).get(perfil):
            if extracao := _no_cache(usuario, unidade, retrato):
                return Desfecho(Situacao.REAPROVEITADA, extracao)
    try:
        texto = texto_da_unidade(unidade)
    except TextoMudou:
        return Desfecho(Situacao.FALHOU, motivo='O texto do documento mudou depois da preparação; gere a síntese de novo.')
    for perfil in perfis:
        try:
            resultado = llm.chamar(execucao, 'mapear', mensagens(unidade, texto), ExtracaoPeca,
                                   [documento.nivel_sigilo], validar=validador(unidade), perfil=perfil)
        except llm.ErroDeEsquema as exc:
            logger.info('execucao=%s unidade=%s: perfil %s sem resposta válida', execucao.pk, unidade.pk, perfil)
            motivo = str(exc)
            continue
        except llm.EnvioBloqueado as exc:
            return Desfecho(Situacao.BLOQUEADA, motivo=str(exc))
        except (llm.ConfiguracaoInvalida, llm.OrcamentoEsgotado) as exc:
            return Desfecho(Situacao.FALHOU, motivo=str(exc))
        except llm.ErroTransitorio:
            raise
        except llm.ErroLLM as exc:
            return Desfecho(Situacao.FALHOU, motivo=str(exc))
        return Desfecho(Situacao.EXTRAIDA, _gravar(usuario, unidade, resultado))
    return Desfecho(Situacao.FALHOU, motivo=motivo[:500])
