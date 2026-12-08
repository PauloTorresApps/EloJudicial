"""Cliente do MNI (Modelo Nacional de Interoperabilidade - CNJ).

Cada versão do protocolo tem a sua classe, sem código compartilhado entre versões:

- v300.ClienteMNI300: MNI 3.0
- v222.ClienteMNI222: MNI 2.2.2

A versão de cada ambiente é reconhecida pelo WSDL (versoes.cliente). As funções abaixo
são a interface usada pelo restante do sistema e não dependem da versão.
"""

from .base import ClienteMNI
from .comum import (
    CABECALHO, DOCUMENTOS, MOVIMENTOS, TODOS_OS_CONJUNTOS, Assunto, Aviso, ConteudoDocumento, DescricaoAviso,
    Deslocamento, Documento, DocumentoIdentificacao, Endereco, ErroMNI, Movimento, NumeroInvalido, OrgaoJulgador,
    Parte, Pessoa, Polo, Processo, Representante, RespostaGrandeDemais, ResultadoAlteracao, ResultadoAvisos,
    ResultadoDocumentos, ResultadoProcesso, ResultadoTeor, falha_de_autenticacao, formatar_documento,
    formatar_numero_processo, formatar_oab, normalizar_numero_processo, organizar_processo,
)
from .v222 import ClienteMNI222
from .v300 import ClienteMNI300
from .versoes import cliente

URGENTE = 'URG'  # tipo de comunicação "Urgente"


def consultar_avisos_pendentes(ambiente, login, senha, ao_receber=None, todos_prazos=False) -> ResultadoAvisos:
    """O tribunal entrega cada aviso uma única vez: veja ClienteMNI.consultar_avisos_pendentes.

    todos_prazos (só MNI 3.0): inclui os avisos cujo prazo já começou a correr.
    """
    return cliente(ambiente).consultar_avisos_pendentes(login, senha, ao_receber=ao_receber, todos_prazos=todos_prazos)


def consultar_avisos_urgentes(ambiente, login, senha, ao_receber=None, todos_prazos=False) -> ResultadoAvisos | None:
    """Só os avisos urgentes (tiposAviso=URG), a única forma segura de reconhecê-los: no MNI 3.0 o
    tipoComunicacao da resposta vem do evento (ex.: IDC) e não do tipo real do aviso.

    None quando a versão do MNI do ambiente não tem o filtro (2.2.2).
    """
    c = cliente(ambiente)
    if not c.FILTRA_TIPOS_AVISO:
        return None
    return c.consultar_avisos_pendentes(login, senha, ao_receber=ao_receber, todos_prazos=todos_prazos,
                                        tipos=(URGENTE,))


def consultar_processo(ambiente, login, senha, numero, conjuntos=TODOS_OS_CONJUNTOS, chave='') -> ResultadoProcesso:
    """Só os conjuntos pedidos (CABECALHO, MOVIMENTOS, DOCUMENTOS) vêm na resposta.

    chave: chave do processo (só MNI 3.0), que libera o que só quem a tem pode ver.
    """
    return cliente(ambiente).consultar_processo(login, senha, numero, conjuntos, chave=chave)


def consultar_alteracao(ambiente, login, senha, numero) -> ResultadoAlteracao:
    """Hashes dos três conjuntos de dados do processo, para saber se algo mudou."""
    return cliente(ambiente).consultar_alteracao(login, senha, numero)


def consultar_documento(ambiente, login, senha, numero, id_documento, chave='') -> ResultadoDocumentos:
    return cliente(ambiente).consultar_documento(login, senha, numero, id_documento, chave=chave)


def consultar_documentos(ambiente, login, senha, numero, ids_documentos, chave='') -> ResultadoDocumentos:
    """Vários documentos numa única requisição ao tribunal (chave: chave do processo, só MNI 3.0)."""
    return cliente(ambiente).consultar_documentos(login, senha, numero, ids_documentos, chave=chave)


def consultar_teor_comunicacao(ambiente, login, senha, id_aviso='', numero_processo='', ao_receber=None) -> ResultadoTeor:
    """Irreversível: dá ciência do aviso (ou de todos os avisos do processo) e, no eproc, abre o prazo.
    Veja ClienteMNI.consultar_teor_comunicacao."""
    return cliente(ambiente).consultar_teor_comunicacao(login, senha, id_aviso, numero_processo, ao_receber=ao_receber)


def descrever_competencia(ambiente, processo):
    """Preenche processo.competencia_descricao quando a versão permite. Falhas não impedem a exibição."""
    try:
        servico = cliente(ambiente)
    except ErroMNI:
        return
    servico.descrever_competencia(processo)


__all__ = [
    'CABECALHO', 'DOCUMENTOS', 'MOVIMENTOS', 'TODOS_OS_CONJUNTOS', 'Assunto', 'Deslocamento', 'DocumentoIdentificacao',
    'Endereco', 'OrgaoJulgador', 'Pessoa', 'ResultadoAlteracao', 'consultar_alteracao', 'organizar_processo',
    'Aviso', 'ClienteMNI', 'ClienteMNI222', 'ClienteMNI300', 'ConteudoDocumento', 'DescricaoAviso', 'Documento',
    'ErroMNI', 'Movimento', 'NumeroInvalido', 'Parte', 'Polo', 'Processo', 'Representante', 'RespostaGrandeDemais',
    'ResultadoAvisos', 'ResultadoDocumentos', 'ResultadoProcesso', 'ResultadoTeor', 'cliente', 'consultar_avisos_pendentes',
    'consultar_teor_comunicacao',
    'consultar_documento', 'consultar_documentos', 'consultar_processo', 'descrever_competencia',
    'falha_de_autenticacao', 'formatar_documento', 'formatar_numero_processo', 'formatar_oab', 'normalizar_numero_processo',
]
