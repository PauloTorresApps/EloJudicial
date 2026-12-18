"""Classe base dos clientes MNI: transporte HTTP/SOAP e o roteiro de cada consulta.

Cada versão do MNI é uma subclasse própria (v300.ClienteMNI300, v222.ClienteMNI222) que
monta os envelopes e interpreta as respostas daquela versão. A base não conhece nenhum
elemento ou namespace do protocolo.

A senha do consultante nunca é registrada em log nem incluída em mensagens de erro.
"""

import logging
import http.client as http_client
import urllib.error
from abc import ABC, abstractmethod

from .. import http
from ..limitador import TribunalOcupado
from .comum import (
    DOCUMENTOS, TODOS_OS_CONJUNTOS, ErroMNI, ResultadoAlteracao, ResultadoAvisos, ResultadoDocumentos, ResultadoProcesso,
    ResultadoTeor, RespostaGrandeDemais,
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
    ACEITA_CHAVE_PROCESSO = False  # consultarProcesso e consultarDocumentosProcesso aceitam a chave (parametros)

    def __init__(self, ambiente, endereco):
        self.ambiente = ambiente
        self.endereco = endereco

    # --- montagem e interpretação: cada versão implementa as suas --------------------------

    @staticmethod
    @abstractmethod
    def envelope_avisos_pendentes(login, senha, tipos=()) -> bytes: ...

    @staticmethod
    @abstractmethod
    def interpretar_avisos_pendentes(conteudo) -> ResultadoAvisos: ...

    @staticmethod
    @abstractmethod
    def envelope_consultar_processo(login, senha, numero, conjuntos=TODOS_OS_CONJUNTOS, chave='') -> bytes: ...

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
    def envelope_consultar_documentos(login, senha, numero, ids_documentos, chave='') -> bytes: ...

    @staticmethod
    @abstractmethod
    def interpretar_documentos(conteudo, content_type='') -> ResultadoDocumentos: ...

    # Teor da comunicação (consultarTeorComunicacao): no eproc, dá ciência do aviso e abre o prazo.
    # Vazio: a versão não oferece a operação por este cliente.
    OPERACAO_TEOR = ''

    @staticmethod
    def envelope_consultar_teor(login, senha, id_aviso='', numero_processo='') -> bytes:
        raise NotImplementedError

    @staticmethod
    def interpretar_teor(conteudo) -> ResultadoTeor:
        raise NotImplementedError

    # --- consultas ---------------------------------------------------------------------------

    def consultar_teor_comunicacao(self, login, senha, id_aviso='', numero_processo='', ao_receber=None) -> ResultadoTeor:
        """ATENÇÃO: operação irreversível. No eproc, consultar o teor dá ciência da comunicação ao
        consultante, abre o prazo (se o usuário de serviço estiver configurado para isso) e desativa o
        aviso: a resposta, que traz o teor, não é entregue de novo. Por isso ao_receber(conteudo)
        recebe a resposta bruta antes de ela ser interpretada.

        Um dos dois: id_aviso (só aquele aviso) ou numero_processo (todos os avisos pendentes do
        consultante no processo).
        """
        if not self.OPERACAO_TEOR:
            raise ErroMNI(f'A abertura de prazo ainda não está disponível no MNI {self.VERSAO}.')
        if bool(id_aviso) == bool(numero_processo):
            raise ValueError('Informe o identificador do aviso ou o número do processo (só um dos dois).')
        corpo = self.envelope_consultar_teor(login, senha, id_aviso, numero_processo)
        try:
            # Pode trazer os documentos da comunicação: o limite é o dos documentos.
            conteudo, _ = self._enviar_bruto(self.OPERACAO_TEOR, corpo, limite=TAMANHO_MAXIMO_DOCUMENTO)
        except RespostaGrandeDemais as exc:
            if ao_receber is not None and exc.conteudo:  # mesmo cortada, é a única cópia
                ao_receber(exc.conteudo)
            raise
        if ao_receber is not None:
            ao_receber(conteudo)
        logger.info('%s (MNI %s): %s, %d bytes', self.OPERACAO_TEOR, self.VERSAO,
                    f'aviso {id_aviso}' if id_aviso else f'processo {numero_processo}', len(conteudo))
        return self.interpretar_teor(conteudo)

    def consultar_avisos_pendentes(self, login, senha, ao_receber=None, tipos=()) -> ResultadoAvisos:
        """Avisos pendentes no tribunal neste momento: cada aviso volta enquanto estiver pendente, com a
        situação atual (judicial/docs/0012). ao_receber(conteudo) recebe a resposta bruta ANTES de ela ser
        interpretada, para que fique guardada mesmo que a interpretação falhe.
        """
        if tipos and not self.FILTRA_TIPOS_AVISO:
            # Sem o filtro, o tribunal devolveria todos os avisos como se fossem só daqueles tipos.
            raise ValueError(f'O MNI {self.VERSAO} não filtra os avisos por tipo.')
        corpo = self.envelope_avisos_pendentes(login, senha, tipos)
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

    def consultar_processo(self, login, senha, numero, conjuntos=TODOS_OS_CONJUNTOS, chave='') -> ResultadoProcesso:
        """Só os conjuntos pedidos (cabeçalho, movimentos, documentos) vêm na resposta: veja resultado.conjuntos.

        chave: chave do processo, que libera o que só quem a tem pode ver (ex.: alguns documentos).
        """
        conjuntos = frozenset(conjuntos)
        if chave and not self.ACEITA_CHAVE_PROCESSO:
            raise ErroMNI(f'O MNI {self.VERSAO} não permite enviar a chave do processo.')
        corpo = self.envelope_consultar_processo(login, senha, numero, conjuntos, chave)
        try:
            conteudo = self._enviar(self.OPERACAO_PROCESSO, corpo)
        except RespostaGrandeDemais:
            if DOCUMENTOS not in conjuntos or len(conjuntos) == 1:
                raise
            # Processo muito grande com documentos: consulta de novo sem eles para não deixar o usuário sem resposta.
            logger.warning('consultarProcesso %s: resposta grande demais com documentos; repetindo sem documentos', numero)
            conjuntos = conjuntos - {DOCUMENTOS}
            corpo = self.envelope_consultar_processo(login, senha, numero, conjuntos, chave)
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

    def consultar_documento(self, login, senha, numero, id_documento, chave='') -> ResultadoDocumentos:
        """Conteúdo de um documento do processo."""
        return self.consultar_documentos(login, senha, numero, [id_documento], chave=chave)

    def consultar_documentos(self, login, senha, numero, ids_documentos, chave='') -> ResultadoDocumentos:
        """Conteúdo de vários documentos do processo numa única requisição (um id por elemento no envelope).

        chave: chave do processo; sem ela, o tribunal omite da resposta os documentos que só ela libera.
        """
        ids = list(ids_documentos)
        if not ids:
            raise ValueError('Informe ao menos um documento.')
        if chave and not self.ACEITA_CHAVE_PROCESSO:
            raise ErroMNI(f'O MNI {self.VERSAO} não permite enviar a chave do processo.')
        corpo = self.envelope_consultar_documentos(login, senha, numero, ids, chave)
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
        except (urllib.error.URLError, OSError, http_client.HTTPException) as exc:  # HTTPException: resposta cortada
            logger.warning('MNI %s: falha de conexão: %s', operacao, exc)
            raise ErroMNI('Não foi possível conectar ao tribunal. Tente novamente em instantes.') from exc
        if resposta.status >= 400 and not resposta.conteudo:  # com corpo, é um SOAP Fault: interpretado adiante
            logger.warning('MNI %s: HTTP %s sem corpo', operacao, resposta.status)
            raise ErroMNI(f'O tribunal respondeu com erro (HTTP {resposta.status}). Tente novamente mais tarde.')
        if len(resposta.conteudo) > limite:
            raise RespostaGrandeDemais('A resposta do tribunal excedeu o tamanho máximo permitido.',
                                       conteudo=resposta.conteudo[:limite])
        return resposta.conteudo, resposta.tipo
