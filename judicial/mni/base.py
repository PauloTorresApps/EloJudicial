"""Classe base dos clientes MNI: transporte HTTP/SOAP e o roteiro de cada consulta.

Cada versão do MNI é uma subclasse própria (v300.ClienteMNI300, v222.ClienteMNI222) que
monta os envelopes e interpreta as respostas daquela versão. A base não conhece nenhum
elemento ou namespace do protocolo.

A senha do consultante nunca é registrada em log nem incluída em mensagens de erro.
"""

import logging
import urllib.error
from abc import ABC, abstractmethod

from .. import http
from ..limitador import TribunalOcupado
from .comum import (
    DOCUMENTOS, TODOS_OS_CONJUNTOS, ErroMNI, ResultadoAlteracao, ResultadoAvisos, ResultadoDocumentos, ResultadoProcesso,
    RespostaGrandeDemais,
)

logger = logging.getLogger('judicial.mni')

TIMEOUT = 60  # segundos
TAMANHO_MAXIMO = 20 * 1024 * 1024
TAMANHO_MAXIMO_DOCUMENTO = 100 * 1024 * 1024
# Avisos pendentes: o eproc devolve até 20.000 por resposta (LIMITE_RETORNO_AVISOS), ~2 KB cada com as
# informações detalhadas (~40 MB). O limite geral (20 MB) faria perder a resposta inteira.
TAMANHO_MAXIMO_AVISOS = 100 * 1024 * 1024


class ClienteMNI(ABC):
    """Cliente de um ambiente (serviço MNI de um tribunal)."""

    VERSAO = ''  # ex.: '3.0'
    FILTRA_TIPOS_AVISO = False  # a requisição de avisos aceita tiposAviso (MNI 3.0)
    NAMESPACE_WSDL = ''  # targetNamespace do WSDL que identifica a versão
    PREFIXO_ACAO = ''  # SOAPAction = PREFIXO_ACAO + nome da operação
    OPERACAO_AVISOS = 'consultarAvisosPendentes'
    OPERACAO_PROCESSO = 'consultarProcesso'
    OPERACAO_ALTERACAO = 'consultarAlteracao'
    OPERACAO_DOCUMENTO = ''  # operação usada para obter o conteúdo de um documento

    def __init__(self, ambiente, endereco):
        self.ambiente = ambiente
        self.endereco = endereco

    # --- montagem e interpretação: cada versão implementa as suas --------------------------

    @staticmethod
    @abstractmethod
    def envelope_avisos_pendentes(login, senha, todos_prazos=False, tipos=()) -> bytes: ...

    @staticmethod
    @abstractmethod
    def interpretar_avisos_pendentes(conteudo) -> ResultadoAvisos: ...

    @staticmethod
    @abstractmethod
    def envelope_consultar_processo(login, senha, numero, conjuntos=TODOS_OS_CONJUNTOS) -> bytes: ...

    @staticmethod
    @abstractmethod
    def envelope_consultar_alteracao(login, senha, numero) -> bytes: ...

    @staticmethod
    @abstractmethod
    def interpretar_alteracao(conteudo) -> ResultadoAlteracao: ...

    @staticmethod
    @abstractmethod
    def interpretar_processo(conteudo) -> ResultadoProcesso: ...

    @staticmethod
    @abstractmethod
    def envelope_consultar_documentos(login, senha, numero, ids_documentos) -> bytes: ...

    @staticmethod
    @abstractmethod
    def interpretar_documentos(conteudo, content_type='') -> ResultadoDocumentos: ...

    # --- consultas ---------------------------------------------------------------------------

    def consultar_avisos_pendentes(self, login, senha, ao_receber=None, todos_prazos=False, tipos=()) -> ResultadoAvisos:
        """ATENÇÃO: o tribunal entrega cada aviso pendente uma única vez — depois desta consulta
        ele não volta mais. Por isso ao_receber(conteudo) recebe a resposta bruta ANTES de ela
        ser interpretada, para que seja guardada mesmo que a interpretação falhe.
        """
        if tipos and not self.FILTRA_TIPOS_AVISO:
            # Sem o filtro, o tribunal devolveria todos os avisos como se fossem só daqueles tipos.
            raise ValueError(f'O MNI {self.VERSAO} não filtra os avisos por tipo.')
        corpo = self.envelope_avisos_pendentes(login, senha, todos_prazos, tipos)
        try:
            conteudo, _ = self._enviar_bruto(self.OPERACAO_AVISOS, corpo, limite=TAMANHO_MAXIMO_AVISOS)
        except RespostaGrandeDemais as exc:
            # Mesmo cortada no limite, a resposta pode ser a única cópia dos avisos: vai para ao_receber.
            if ao_receber is not None and exc.conteudo:
                ao_receber(exc.conteudo)
            raise
        if ao_receber is not None:
            ao_receber(conteudo)
        return self.interpretar_avisos_pendentes(conteudo)

    def consultar_processo(self, login, senha, numero, conjuntos=TODOS_OS_CONJUNTOS) -> ResultadoProcesso:
        """Só os conjuntos pedidos (cabeçalho, movimentos, documentos) vêm na resposta: veja resultado.conjuntos."""
        conjuntos = frozenset(conjuntos)
        corpo = self.envelope_consultar_processo(login, senha, numero, conjuntos)
        try:
            conteudo = self._enviar(self.OPERACAO_PROCESSO, corpo)
        except RespostaGrandeDemais:
            if DOCUMENTOS not in conjuntos or len(conjuntos) == 1:
                raise
            # Processo muito grande com documentos: consulta de novo sem eles para não deixar o usuário sem resposta.
            logger.warning('consultarProcesso %s: resposta grande demais com documentos; repetindo sem documentos', numero)
            conjuntos = conjuntos - {DOCUMENTOS}
            corpo = self.envelope_consultar_processo(login, senha, numero, conjuntos)
            resultado = self.interpretar_processo(self._enviar(self.OPERACAO_PROCESSO, corpo))
            resultado.documentos_omitidos = True
        else:
            resultado = self.interpretar_processo(conteudo)
        resultado.conjuntos, resultado.versao_mni = conjuntos, self.VERSAO
        return resultado

    def consultar_alteracao(self, login, senha, numero) -> ResultadoAlteracao:
        """Hashes do cabeçalho, das movimentações e dos documentos do processo (consultarAlteracao)."""
        corpo = self.envelope_consultar_alteracao(login, senha, numero)
        return self.interpretar_alteracao(self._enviar(self.OPERACAO_ALTERACAO, corpo))

    def consultar_documento(self, login, senha, numero, id_documento) -> ResultadoDocumentos:
        """Conteúdo de um documento do processo."""
        return self.consultar_documentos(login, senha, numero, [id_documento])

    def consultar_documentos(self, login, senha, numero, ids_documentos) -> ResultadoDocumentos:
        """Conteúdo de vários documentos do processo numa única requisição (um id por elemento no envelope)."""
        ids = list(ids_documentos)
        if not ids:
            raise ValueError('Informe ao menos um documento.')
        corpo = self.envelope_consultar_documentos(login, senha, numero, ids)
        conteudo, tipo = self._enviar_bruto(self.OPERACAO_DOCUMENTO, corpo, limite=TAMANHO_MAXIMO_DOCUMENTO)
        # Só metadados (nunca o conteúdo): ajuda a diagnosticar o formato usado pelo tribunal.
        logger.info('%s (MNI %s): %d documento(s) pedido(s), %d bytes, Content-Type %s',
                    self.OPERACAO_DOCUMENTO, self.VERSAO, len(ids), len(conteudo), tipo or '(vazio)')
        return self.interpretar_documentos(conteudo, tipo)

    def descrever_competencia(self, processo):
        """Preenche processo.competencia_descricao, se a versão oferecer a tabela de competências."""

    # --- transporte --------------------------------------------------------------------------

    def _enviar(self, operacao, corpo):
        return self._enviar_bruto(operacao, corpo)[0]

    def _enviar_bruto(self, operacao, corpo, limite=TAMANHO_MAXIMO):
        """Envia a requisição SOAP e devolve (corpo da resposta, Content-Type).

        Passa por judicial.http, que faz uma requisição por vez por tribunal, espaçadas.
        """
        cabecalhos = {'Content-Type': 'text/xml; charset=utf-8', 'SOAPAction': f'"{self.PREFIXO_ACAO}{operacao}"'}
        try:
            resposta = http.requisitar(self.endereco, dados=corpo, cabecalhos=cabecalhos, timeout=TIMEOUT, limite=limite)
        except TribunalOcupado as exc:
            raise ErroMNI(str(exc)) from exc
        except TimeoutError as exc:
            raise ErroMNI('O tribunal demorou demais para responder. Tente novamente em instantes.') from exc
        except (urllib.error.URLError, OSError) as exc:
            logger.warning('MNI %s: falha de conexão: %s', operacao, exc)
            raise ErroMNI('Não foi possível conectar ao tribunal. Tente novamente em instantes.') from exc
        if resposta.status >= 400 and not resposta.conteudo:  # com corpo, é um SOAP Fault: interpretado adiante
            logger.warning('MNI %s: HTTP %s sem corpo', operacao, resposta.status)
            raise ErroMNI(f'O tribunal respondeu com erro (HTTP {resposta.status}). Tente novamente mais tarde.')
        if len(resposta.conteudo) > limite:
            raise RespostaGrandeDemais('A resposta do tribunal excedeu o tamanho máximo permitido.',
                                       conteudo=resposta.conteudo[:limite])
        return resposta.conteudo, resposta.tipo
