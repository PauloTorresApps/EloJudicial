"""Partes do cliente MNI que não dependem da versão do protocolo.

Aqui ficam só os dados já interpretados (processo, avisos, documentos), as exceções,
as formatações e a leitura genérica de SOAP. Nada aqui conhece elementos ou
namespaces de uma versão do MNI: isso fica na classe de cada versão.
"""

import base64
import binascii
import email
import email.policy
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from urllib.parse import unquote
from xml.etree.ElementTree import Element, SubElement, tostring

from defusedxml import ElementTree
from django.utils import timezone

TIPOS_COMUNICACAO = {
    'CIT': 'Citação',
    'INT': 'Intimação',
    'IDP': 'Intimação de despacho',
    'IDC': 'Intimação de decisão',
    'IAD': 'Intimação de audiência',
    'IST': 'Intimação de sentença',
    'IAC': 'Intimação de acórdão',
    'NOT': 'Notificação',
    'VIS': 'Vista para manifestação',
    'URG': 'Urgente',
    'PTA': 'Pauta de julgamento/audiência',
}
POLOS = {
    'AT': 'Polo ativo', 'PA': 'Polo passivo', 'TC': 'Terceiro', 'FL': 'Fiscal da lei',
    'TJ': 'Testemunha do juízo', 'AD': 'Amicus curiae', 'VI': 'Vítima',
}
TIPOS_PESSOA = {
    'FIS': 'Pessoa Física', 'JUR': 'Pessoa Jurídica', 'AUT': 'Autoridade',
    'ORP': 'Órgão de representação', 'EDP': 'Ente despersonalizado',
    'fisica': 'Pessoa Física', 'juridica': 'Pessoa Jurídica', 'autoridade': 'Autoridade',
    'orgaorepresentacao': 'Órgão de representação',
}
TIPOS_REPRESENTANTE = {
    'A': 'Advogado(a)', 'E': 'Escritório de advocacia', 'M': 'Ministério Público',
    'D': 'Defensoria Pública', 'P': 'Advocacia pública',
}
# outroParametro do eproc já exibidos em campos próprios (não repetir em "Informações adicionais").
PARAMETROS_USADOS = {
    'desClasse', 'desAssunto', 'situacao', 'dataAutuacao', 'orgaoJulgador', 'prioridade',
    'assuntoPrincipal', 'rito',  # 'rito' é o código; 'ritoProcessual' traz a descrição
}
NOMES_PARAMETROS = {
    'ritoProcessual': 'Rito processual',
    'tipoInquerito': 'Tipo de inquérito',
    'antecipacaoTutela': 'Antecipação de tutela',
}
PRIORIDADES = {'IDOSO': 'Idoso', 'REU_PRESO': 'Réu preso', 'PERECIMENTO': 'Perecimento', 'MENOR': 'Menor de idade'}
# Mensagens do tribunal que indicam usuário/senha recusados.
FALHA_AUTENTICACAO = re.compile(r'autentica|senha|usu[aá]rio.*inv[aá]lid', re.IGNORECASE)
UNIDADES_PRAZO = {'HOR': ('hora', 'horas'), 'DIA': ('dia', 'dias'), 'MES': ('mês', 'meses'), 'ANO': ('ano', 'anos')}
NS_XOP = 'http://www.w3.org/2004/08/xop/include'
NS_SOAP = 'http://schemas.xmlsoap.org/soap/envelope/'


class ErroMNI(Exception):
    """Falha de comunicação com o serviço. A mensagem pode ser exibida ao usuário."""


class RespostaGrandeDemais(ErroMNI):
    """A resposta passou do tamanho máximo (ex.: tribunal enviou o conteúdo dos documentos).

    conteudo: o que chegou até o limite (incompleto), para quem precisar guardá-lo mesmo assim.
    """

    def __init__(self, mensagem='', conteudo=b''):
        super().__init__(mensagem)
        self.conteudo = conteudo


class NumeroInvalido(ValueError):
    pass


# --- formatações --------------------------------------------------------------------------

def normalizar_numero_processo(texto: str) -> str:
    """Aceita o número com ou sem máscara e devolve os 20 dígitos, validando o dígito verificador (CNJ)."""
    digitos = re.sub(r'\D', '', texto or '')
    if len(digitos) != 20:
        raise NumeroInvalido('O número do processo deve ter 20 dígitos (padrão CNJ: NNNNNNN-DD.AAAA.J.TR.OOOO).')
    sequencial, dv, resto = digitos[:7], digitos[7:9], digitos[9:]
    if int(dv) != 98 - int(sequencial + resto + '00') % 97:
        raise NumeroInvalido('Número de processo inválido: o dígito verificador não confere.')
    return digitos


def formatar_documento(doc: str) -> str:
    """CPF (11 dígitos) ou CNPJ (14 dígitos) com máscara; outros valores sem alteração."""
    d = re.sub(r'\D', '', doc or '')
    if len(d) == 11:
        return f'{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}'
    if len(d) == 14:
        return f'{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}'
    return doc or ''


def formatar_oab(inscricao: str) -> str:
    """TO0001234A -> OAB/TO 1234-A (padrão do tipoCadastroOAB)."""
    m = re.fullmatch(r'([A-Za-z]{2})0*(\d+)([A-Za-z])', inscricao or '')
    if not m:
        return inscricao or ''
    uf, numero, sufixo = m.groups()
    return f'OAB/{uf.upper()} {numero}' + ('' if sufixo.upper() == 'N' else f'-{sufixo.upper()}')


def formatar_numero_processo(n: str) -> str:
    """NNNNNNN-DD.AAAA.J.TR.OOOO (padrão CNJ)."""
    if len(n) == 20 and n.isdigit():
        return f'{n[:7]}-{n[7:9]}.{n[9:13]}.{n[13]}.{n[14:16]}.{n[16:]}'
    return n


def rotulo(nome):
    """tipoInquerito -> 'Tipo inquerito' (rótulo genérico para parâmetros desconhecidos)."""
    palavras = re.sub(r'(?<!^)(?=[A-Z])', ' ', nome).split()
    return ' '.join([palavras[0].capitalize(), *(p.lower() for p in palavras[1:])]) if palavras else nome


# --- dados interpretados --------------------------------------------------------------------

class DescricaoAviso:
    """Descrições de um aviso (usadas pelo resultado da consulta e pelo aviso guardado no banco).

    Requer os atributos: tipo_codigo, numero_processo, tipo_prazo, prazo, data_audiencia, situacao_audiencia,
    situacao_tribunal e parametros.
    """

    @property
    def tipo(self):
        return TIPOS_COMUNICACAO.get(self.tipo_codigo, self.tipo_codigo)

    @property
    def numero_processo_formatado(self):
        return formatar_numero_processo(self.numero_processo)

    @property
    def prazo_descricao(self):
        if self.tipo_prazo == 'SEMPRAZO':
            return 'Sem prazo'
        if self.tipo_prazo == 'DATA_CERTA':
            return ''  # "data certa" não informa nada ao usuário: a data que importa vem em outro campo (ex.: audiência)
        if self.tipo_prazo in UNIDADES_PRAZO and self.prazo is not None:
            singular, plural = UNIDADES_PRAZO[self.tipo_prazo]
            return f'{self.prazo} {singular if self.prazo == 1 else plural}'
        return '—'

    @property
    def numero_formatado(self):
        return formatar_numero_processo(self.numero_processo) if self.numero_processo else ''

    @property
    def prazo_aberto(self):
        """O eproc informa "Aberto" (outroParametro status) quando o prazo já começou a correr."""
        return (self.situacao_tribunal or '').strip().lower() == 'aberto'

    def _parametro(self, nome):
        return next((valor for chave, valor in self.parametros or () if chave == nome), '')

    @property
    def inicio_prazo(self):
        """Início do prazo calculado pelo tribunal (outroParametro inicioPrazo do eproc, prazo aberto)."""
        return data_local(self._parametro('inicioPrazo'))

    @property
    def data_final_prazo(self):
        """Fim do prazo calculado pelo tribunal (outroParametro finalPrazo do eproc, prazo aberto).

        Não é a disponibilização somada ao prazo: o prazo começa na ciência e o tribunal
        considera dias úteis, feriados e suspensões. Sem finalPrazo no aviso, None.
        """
        return data_local(self._parametro('finalPrazo'))

    @property
    def tipo_peticao(self):
        """Tipo da petição que gerou o aviso (outroParametro tipoPeticao do eproc), com o complemento, se houver.

        O eproc só o envia nas comunicações externas e nos pedidos de dilação de prazo (MniTiposRN); vazio nos demais.
        """
        return (self._parametro('tipoPeticao') or '').strip()

    @property
    def audiencia_descricao(self):
        """Ex.: "Audiência designada" (statusAudiencia do MNI 3.0); vazio se o aviso não traz audiência."""
        if not self.data_audiencia:
            return ''
        return f'Audiência {self.situacao_audiencia.lower()}' if self.situacao_audiencia else 'Audiência'


@dataclass
class Aviso(DescricaoAviso):
    id: str
    tipo_codigo: str
    numero_processo: str
    destinatario: str = ''
    orgao_julgador: str = ''
    data_disponibilizacao: datetime | None = None
    tipo_prazo: str = ''
    prazo: int | None = None
    # Detalhes (MNI 3.0 com informacoesDetalhadas=true, nos outroParametro do aviso e do processo):
    evento: int | None = None  # número do evento que gerou o aviso (identificadorMovimento)
    movimento: str = ''  # descrição do movimento (ex.: "Intimação Eletrônica - Expedida/Certificada")
    data_movimento: datetime | None = None
    situacao_tribunal: str = ''  # situação do aviso no tribunal (ex.: "Aguardando Abertura")
    rito: str = ''
    data_audiencia: datetime | None = None
    situacao_audiencia: str = ''  # ex.: DESIGNADA
    xml: str = ''  # elemento original do aviso, com todos os campos enviados pelo tribunal
    destinatario_documento: str = ''  # CPF/CNPJ (numeroDocumentoPrincipal)
    destinatario_qualificacao: str = ''  # FIS, JUR, AUT, ORP, EDP
    orgao_julgador_codigo: str = ''  # remetente (3.0) ou órgão julgador do processo
    orgao_julgador_instancia: str = ''
    orgao_julgador_localidade: str = ''  # codigoLocalidade (3.0) ou codigoMunicipioIBGE (2.2.2)
    codigo_movimento: int | None = None  # outroParametro codigoMovimento (código local)
    codigo_movimento_nacional: int | None = None  # outroParametro codigoCNJ
    parametros: list[tuple[str, str]] = field(default_factory=list)  # todos os outroParametro do aviso, com repetidos
    # Cabeçalho do processo que vem no aviso (3.0: só número, classe, órgão e parâmetros; 2.2.2: completo).
    # Usado para registrar o processo sem nova consulta (judicial/docs/0001, "Entrada pelos avisos").
    processo: 'Processo | None' = field(default=None, repr=False, compare=False)


@dataclass
class ResultadoAvisos:
    sucesso: bool
    mensagens: list[str] = field(default_factory=list)
    avisos: list[Aviso] = field(default_factory=list)


@dataclass
class Endereco:
    cep: str = ''
    logradouro: str = ''
    numero: str = ''
    complemento: str = ''
    bairro: str = ''
    cidade: str = ''
    uf: str = ''
    codigo_ibge: str = ''
    pais: str = ''


@dataclass
class DocumentoIdentificacao:
    """tipoDocumentoIdentificacao: CI, CNH, TE, PAS, CMF (CPF), OAB..."""
    tipo: str
    codigo: str
    emissor: str = ''
    nome: str = ''


@dataclass
class Pessoa:
    """tipoPessoa: a pessoa por trás de uma parte (ou relacionada a ela)."""
    nome: str
    qualificacao: str = ''  # FIS, JUR, AUT, ORP, EDP (o 2.2.2 é normalizado para estes códigos)
    documento_principal: str = ''
    justificativa_sem_documento: str = ''
    sexo: str = ''
    data_nascimento: date | None = None
    data_obito: date | None = None
    nome_genitor: str = ''
    nome_genitora: str = ''
    nacionalidade: str = ''
    cidade_natural: str = ''
    uf_natural: str = ''
    ibge_natural: str = ''
    escolaridade: int | None = None
    outros_nomes: list[str] = field(default_factory=list)
    documentos: list[DocumentoIdentificacao] = field(default_factory=list)
    enderecos: list[Endereco] = field(default_factory=list)
    relacionadas: list[tuple[str, 'Pessoa']] = field(default_factory=list)  # (modalidade P/AP/SP/T/C, pessoa)
    vinculada: 'Pessoa | None' = None  # pessoaVinculada: autoridade → ente que ela representa


@dataclass
class Representante:
    nome: str
    inscricao: str = ''
    tipo: str = ''
    documento: str = ''
    intimacao: bool | None = None  # preferencial para as intimações desta parte
    enderecos: list[Endereco] = field(default_factory=list)

    @property
    def tipo_descricao(self):
        return TIPOS_REPRESENTANTE.get(self.tipo, '')

    @property
    def inscricao_formatada(self):
        return formatar_oab(self.inscricao)

    @property
    def chave(self):
        """Identidade do representante dentro do processo: o mesmo advogado repetido em várias partes é um só."""
        if self.inscricao:
            return f'oab:{self.inscricao.upper()}'
        if self.documento:
            return f'doc:{re.sub(r"\D", "", self.documento) or self.documento}'
        return f'nome:{self.tipo}:{" ".join(self.nome.upper().split())}'[:100]


@dataclass
class Parte:
    nome: str
    documento: str = ''
    tipo_pessoa: str = ''
    representantes: list[Representante] = field(default_factory=list)
    pessoa: Pessoa | None = None
    interesse_publico: str = ''  # 'true' (3.0) ou a descrição do interesse (2.2.2), quando não há pessoa
    situacao: str = ''  # A, I, B, S (3.0)
    assistencia_judiciaria: bool | None = None
    intimacao_pendente: int | None = None
    relacionamento_processual: str = ''  # CP, RP, TF, AT, AS
    complementos: list[str] = field(default_factory=list)
    relacionadas: list['Parte'] = field(default_factory=list)  # pessoaProcessualRelacionada

    @property
    def documento_formatado(self):
        return formatar_documento(self.documento)

    @property
    def tipo_pessoa_descricao(self):
        return TIPOS_PESSOA.get(self.tipo_pessoa, '')

    @property
    def advogados(self):
        return [r.nome for r in self.representantes]


@dataclass
class Polo:
    codigo: str
    partes: list[Parte] = field(default_factory=list)
    descricao: str = ''  # nome dado pelo tribunal (ex.: AUTOR, INVESTIGADO)

    @property
    def nome(self):
        return self.descricao or POLOS.get(self.codigo, self.codigo or 'Outros')


@dataclass
class Documento:
    id: str
    descricao: str = ''  # ex.: DECISÃO/DESPACHO
    rotulo: str = ''  # nome curto do eproc (outroParametro "rotulo"), ex.: DECDESPA1
    data_hora: datetime | None = None
    id_movimento: str = ''
    nivel_sigilo: int | None = None
    mimetype: str = ''
    tamanho: int | None = None  # bytes
    vinculados: list['Documento'] = field(default_factory=list)
    tipo_local: str = ''  # código do tipo de documento na tabela do tribunal
    evento: int | None = None  # número do evento (o vinculado herda o do principal; o repetido fica com o da juntada)
    sequencia: int | None = None  # ordem no evento: o ordinal do rótulo no eproc, senão a data e hora (judicial/docs/0007)
    tipo_codigo: int | None = None  # codigoTipoDocumento (tabela nacional)
    encoding: str = ''
    hash: str = ''  # resumo do conteúdo calculado pelo tribunal (conteudo/hash, MNI 3.0)
    algoritmo_hash: str = ''
    parametros: list[tuple[str, str]] = field(default_factory=list)  # outroParametro além de rotulo e tamanho

    @property
    def nome(self):
        return self.rotulo or self.descricao or f'Documento {self.id}'

    @property
    def tamanho_formatado(self):
        if not self.tamanho:
            return ''
        return f'{self.tamanho / 1024:.0f} KB' if self.tamanho < 1024 * 1024 else f'{self.tamanho / 1024 / 1024:.1f} MB'


@dataclass
class Movimento:
    data_hora: datetime | None
    descricao: str
    complementos: list[str] = field(default_factory=list)
    numero: int = 0  # número do evento: o oficial (idMovimento) ou a posição por data (judicial/docs/0007)
    id: str = ''
    ids_documentos: list[str] = field(default_factory=list)
    documentos: list[Documento] = field(default_factory=list)
    nivel_sigilo: int | None = None
    codigo_nacional: int | None = None
    codigo_local: int | None = None
    codigo_pai_nacional: int | None = None
    sequencia_pelo_rotulo: bool = False  # a sequência dos documentos juntados nele veio do ordinal do rótulo
    rotulos_proprios: bool = False  # algum documento juntado neste evento (não só citado) tem rótulo

    @property
    def total_documentos(self):
        return len(self.documentos) or len(self.ids_documentos)


@dataclass
class Assunto:
    principal: bool = False
    codigo_nacional: int | None = None
    codigo_local: int | None = None
    codigo_pai_nacional: int | None = None
    codigo_local_pai: int | None = None
    descricao: str = ''

    @property
    def rotulo(self):
        return self.descricao or (f'Assunto {self.codigo_nacional}' if self.codigo_nacional is not None else 'Assunto')


@dataclass
class OrgaoJulgador:
    codigo: str
    nome: str = ''
    instancia: str = ''
    codigo_localidade: str = ''  # 3.0 (no eproc, o código IBGE do município)
    codigo_municipio_ibge: str = ''  # 2.2.2
    colegiado: 'OrgaoJulgador | None' = None


@dataclass
class Deslocamento:
    """historicoDeslocamento (MNI 3.0): unidade judiciária por onde o processo tramitou."""
    justica: int | None = None
    tribunal: str = ''
    unidade: str = ''
    recebido_em: datetime | None = None
    numero: str = ''
    numero_interno: str = ''
    classe: int | None = None


# Conjuntos de dados do processo, como os separa o consultarAlteracao (um hash para cada).
CABECALHO, MOVIMENTOS, DOCUMENTOS = 'cabecalho', 'movimentos', 'documentos'
TODOS_OS_CONJUNTOS = frozenset({CABECALHO, MOVIMENTOS, DOCUMENTOS})


@dataclass
class Processo:
    numero: str
    classe: str = ''
    competencia: str = ''
    competencia_descricao: str = ''
    codigo_localidade: str = ''
    classe_descricao: str = ''
    situacao: str = ''
    prioridades_tribunal: list[str] = field(default_factory=list)
    orgao_julgador: str = ''
    data_ajuizamento: datetime | None = None  # a exibida: a autuação do eproc, quando houver
    valor_causa: float | None = None
    nivel_sigilo: int | None = None
    outros_numeros: list[str] = field(default_factory=list)
    prioridades: list[str] = field(default_factory=list)
    assuntos: list[str] = field(default_factory=list)  # rótulos exibidos (ver assunto_lista)
    polos: list[Polo] = field(default_factory=list)
    movimentos: list[Movimento] = field(default_factory=list)
    numeracao_oficial: bool = False  # eventos numerados pelo idMovimento do tribunal (judicial/docs/0007)
    parametros: list[tuple[str, str]] = field(default_factory=list)
    # Dados completos (gravados pela sincronização; ver judicial/docs/0001):
    assunto_lista: list[Assunto] = field(default_factory=list)
    orgao: OrgaoJulgador | None = None
    data_ajuizamento_mni: datetime | None = None  # dataAjuizamento, como veio
    data_autuacao: datetime | None = None  # outroParametro dataAutuacao (eproc)
    rito: str = ''
    intervencao_mp: bool | None = None
    processo_fisico: bool | None = None
    pedido_liminar_pendente: bool | None = None
    tamanho_bytes: int | None = None
    magistrados: list[str] = field(default_factory=list)
    vinculados: list[tuple[str, str]] = field(default_factory=list)  # (número, vínculo)
    deslocamentos: list[Deslocamento] = field(default_factory=list)
    parametros_simples: list[tuple[str, str]] = field(default_factory=list)  # do tipoCabecalhoProcessoSimples (3.0)
    documentos: list[Documento] = field(default_factory=list)  # lista recebida (os de cima; os vinculados dentro)
    xml_cabecalho: str = ''

    @property
    def polos_principais(self):
        """Polo ativo e passivo, exibidos lado a lado no alto das partes: o ativo sempre primeiro."""
        return sorted((p for p in self.polos if p.codigo in ('AT', 'PA')), key=lambda p: p.codigo != 'AT')

    @property
    def outros_polos(self):
        return [p for p in self.polos if p.codigo not in ('AT', 'PA')]

    @property
    def prioridades_descricao(self):
        if self.prioridades_tribunal:
            return self.prioridades_tribunal
        return [PRIORIDADES.get(p, p) for p in self.prioridades]

    @property
    def informacoes_adicionais(self):
        """Parâmetros extras do tribunal ainda não exibidos em outro lugar, com rótulos legíveis."""
        return [
            (NOMES_PARAMETROS.get(nome) or rotulo(nome), valor)
            for nome, valor in self.parametros
            if nome not in PARAMETROS_USADOS and not nome.startswith('desTipoParte')
        ]

    @property
    def numero_formatado(self):
        return formatar_numero_processo(self.numero)


@dataclass
class ResultadoProcesso:
    sucesso: bool
    mensagens: list[str] = field(default_factory=list)
    processo: Processo | None = None
    documentos_omitidos: bool = False  # resposta grande demais: consultado de novo sem documentos
    conjuntos: frozenset = TODOS_OS_CONJUNTOS  # conjuntos pedidos ao tribunal (só esses vêm completos)
    versao_mni: str = ''


@dataclass
class ResultadoAlteracao:
    """consultarAlteracao: um hash por conjunto de dados. Hash vazio = não informado."""
    sucesso: bool
    mensagens: list[str] = field(default_factory=list)
    hashes: dict[str, str] = field(default_factory=dict)  # {CABECALHO|MOVIMENTOS|DOCUMENTOS: hash}
    algoritmo: str = ''


@dataclass
class ComunicacaoProcessual:
    """Comunicação devolvida pelo consultarTeorComunicacao (tipoComunicacaoProcessual)."""
    id: str
    tipo_prazo: str = ''
    prazo: int | None = None
    data_referencia: datetime | None = None  # com prazo: a data final; sem prazo: a da comunicação
    data_prazo_calculado: datetime | None = None  # fim do prazo, quando o tribunal o abriu (ou já estava aberto)
    inicio_prazo: datetime | None = None  # parâmetro dataInicioPrazo do eproc
    teor: str = ''
    parametros: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class ResultadoTeor:
    sucesso: bool
    mensagens: list[str] = field(default_factory=list)
    comunicacoes: list[ComunicacaoProcessual] = field(default_factory=list)

    def comunicacao(self, id_aviso):
        """A comunicação do aviso pedido (a única, se o tribunal devolver outro id); None se não veio."""
        return next((c for c in self.comunicacoes if c.id == id_aviso),
                    self.comunicacoes[0] if len(self.comunicacoes) == 1 else None)


@dataclass
class ConteudoDocumento:
    id: str
    mimetype: str
    dados: bytes
    encoding: str = ''

    @property
    def mimetype_base(self):
        """'application/pdf; charset=x' -> 'application/pdf' (minúsculo; octet-stream se vazio)."""
        return self.mimetype.split(';')[0].strip().lower() or 'application/octet-stream'


@dataclass
class ResultadoDocumentos:
    sucesso: bool
    mensagens: list[str] = field(default_factory=list)
    documentos: list[ConteudoDocumento] = field(default_factory=list)

    def por_id(self, ids_pedidos) -> dict[str, ConteudoDocumento]:
        """{id pedido: conteúdo}, só dos que vieram com conteúdo, associados pelo id.

        Pedido de um só documento: se o tribunal o devolver com outro id, vale o primeiro da
        resposta. Com vários, nunca (o primeiro poderia ser de outro arquivo).
        """
        recebidos = {d.id: d for d in reversed(self.documentos)}  # o primeiro de cada id prevalece
        if len(ids_pedidos) == 1 and ids_pedidos[0] not in recebidos and self.documentos:
            recebidos[ids_pedidos[0]] = self.documentos[0]
        return {i: recebidos[i] for i in ids_pedidos if i in recebidos and recebidos[i].dados}


def falha_de_autenticacao(resultado) -> bool:
    return not resultado.sucesso and any(FALHA_AUTENTICACAO.search(m) for m in resultado.mensagens)


def organizar_processo(processo: Processo, documentos: list[Documento]):
    """Associa os documentos aos eventos, numera os eventos e ordena os documentos dentro de cada um
    (judicial/docs/0007). Os eventos ficam do mais recente ao mais antigo.

    - Número do evento: o oficial, o idMovimento, quando ele numera os eventos (eproc: é o SeqEvento);
      senão, a posição do movimento ordenado por data (1 = mais antigo).
    - Evento de cada documento: com a numeração oficial, o do seu idMovimento (um documento pode ser
      citado também por outros eventos, até anteriores); senão, o primeiro evento em que aparece. Os
      vinculados herdam o do principal.
    - Sequência no evento: o ordinal do rótulo (eproc: sigla + SeqDocumento, ex.: ANEXO2), quando os
      rótulos do evento dão os números 1..N sem ambiguidade; senão, a data e hora em que foi anexado
      (no empate, a ordem da tabela).

    Cada documento vai para o seu evento pelo id do movimento indicado no documento ou
    pelos ids de documentos indicados no evento (o MNI admite as duas formas).
    """
    por_id = {d.id: d for d in documentos if d.id}
    por_movimento = {}
    for d in documentos:
        if d.id_movimento:
            por_movimento.setdefault(d.id_movimento, []).append(d)
    for mov in processo.movimentos:
        docs = list(por_movimento.get(mov.id, []))
        incluidos = {d.id for d in docs}
        for id_doc in mov.ids_documentos:
            if id_doc in por_id and id_doc not in incluidos:
                docs.append(por_id[id_doc])
                incluidos.add(id_doc)
        mov.documentos = docs
    processo.movimentos.sort(key=lambda mv: ordem_data(mv.data_hora))
    processo.numeracao_oficial = numeracao_oficial(processo.movimentos)
    if processo.numeracao_oficial:
        for mv in processo.movimentos:
            mv.numero = int(mv.id)
        processo.movimentos.sort(key=lambda mv: mv.numero)
    else:
        for i, mv in enumerate(processo.movimentos, start=1):
            mv.numero = i
    if processo.numeracao_oficial:
        numeros = {mv.numero for mv in processo.movimentos}
        for d in documentos:
            if d.id_movimento.isdigit() and int(d.id_movimento) in numeros:
                d.evento = int(d.id_movimento)
    por_evento = {}  # {evento: {id(documento): documento}}, na ordem da tabela
    for mv in processo.movimentos:
        pendentes = list(mv.documentos)
        for d in pendentes:  # a lista cresce com os vinculados durante o laço
            d.evento = d.evento or mv.numero  # em ordem crescente: o primeiro evento é o da juntada
            for v in d.vinculados:
                v.evento = v.evento or d.evento
            pendentes.extend(d.vinculados)
            por_evento.setdefault(d.evento, {})[id(d)] = d
    eventos = {mv.numero: mv for mv in processo.movimentos}
    for evento, docs in por_evento.items():
        docs = list(docs.values())
        ordinais = ordinais_dos_rotulos([d.rotulo for d in docs])
        if ordinais:
            for d, n in zip(docs, ordinais):
                d.sequencia = n
        else:
            # sorted é estável: no empate de data e hora, fica a ordem da tabela. Sem data, no fim.
            ordenados = sorted(docs, key=lambda d: (d.data_hora is None, ordem_data(d.data_hora)))
            for n, d in enumerate(ordenados, start=1):
                d.sequencia = n
        if evento in eventos:
            eventos[evento].sequencia_pelo_rotulo = bool(ordinais)
            eventos[evento].rotulos_proprios = any(d.rotulo for d in docs)
    processo.movimentos.sort(key=lambda mv: mv.numero, reverse=True)
    processo.documentos = documentos


def numeracao_oficial(movimentos):
    """O idMovimento numera os eventos? (eproc: é o SeqEvento, 1, 2, 3...)

    Exige ids inteiros, distintos e a partir de 1, que não contradigam a ordem das datas, e com no
    máximo tantas lacunas quanto eventos (eventos excluídos pelo tribunal ou sigilosos para a
    credencial). Identificadores internos (por exemplo, ids grandes do banco do tribunal) não passam.
    """
    if not movimentos or not all(mv.id.isdigit() and mv.id[0] != '0' for mv in movimentos):
        return False
    ids = [int(mv.id) for mv in movimentos]
    if len(set(ids)) != len(ids) or max(ids) > 2 * len(ids):
        return False
    por_numero = sorted((n, mv.data_hora) for n, mv in zip(ids, movimentos))
    datas = [d for _, d in por_numero if d is not None]
    return all(ordem_data(a) <= ordem_data(b) for a, b in zip(datas, datas[1:]))


def ordinais_dos_rotulos(rotulos, limite=10_000):
    """Os ordinais dos documentos de um evento a partir dos rótulos do eproc (sigla + SeqDocumento).

    A sigla pode terminar em dígito (AUDIO_MP3 + 2 = AUDIO_MP32): o ordinal não é "os dígitos do fim",
    mas o corte que faz os N rótulos do evento darem exatamente os números 1..N. Devolve a lista na
    ordem dos rótulos, ou None se não houver um único corte assim (rótulo vazio, documento faltando,
    vinculados numerados à parte, ambiguidade).
    """
    n = len(rotulos)
    if not n:
        return None
    alvo = set(range(1, n + 1))
    candidatos = []
    for rotulo in rotulos:
        opcoes = [int(rotulo[-k:]) for k in range(1, len(rotulo))
                  if rotulo[-k:].isdigit() and rotulo[-k] != '0' and int(rotulo[-k:]) in alvo]
        if not opcoes:
            return None
        candidatos.append(opcoes)
    solucoes, passos = [], 0
    ordem = sorted(range(n), key=lambda i: len(candidatos[i]))  # os sem escolha primeiro

    def buscar(pos, usados, atual):
        nonlocal passos
        passos += 1
        if len(solucoes) > 1 or passos > limite:
            return
        if pos == n:
            solucoes.append(dict(atual))
            return
        i = ordem[pos]
        for v in candidatos[i]:
            if v not in usados:
                usados.add(v)
                atual[i] = v
                buscar(pos + 1, usados, atual)
                del atual[i]
                usados.discard(v)

    buscar(0, set(), {})
    if len(solucoes) != 1 or passos > limite:
        return None
    return [solucoes[0][i] for i in range(n)]


def conferir_numeracao(processo):
    """Alertas de conferência da numeração, depois de organizar_processo: [(regra, mensagem)].

    Sem nomes nem conteúdo de documentos: só números de evento.
    """
    alertas = []
    if processo.numeracao_oficial:
        numeros = sorted(mv.numero for mv in processo.movimentos)
        if faltando := sorted(set(range(1, numeros[-1] + 1)) - set(numeros)):
            alertas.append(('lacuna_na_numeracao', 'Eventos sem registro na numeração do tribunal (excluídos ou '
                            'sigilosos para esta credencial): ' + ', '.join(map(str, faltando)) + '.'))
    elif processo.movimentos and all(mv.id.isdigit() for mv in processo.movimentos):
        alertas.append(('numeracao_nao_oficial', 'Os identificadores dos eventos não seguem a ordem das datas: '
                        'a numeração exibida é a posição por data, não a do tribunal.'))
    for mv in sorted(processo.movimentos, key=lambda mv: mv.numero):
        if mv.rotulos_proprios and not mv.sequencia_pelo_rotulo:
            alertas.append(('ordinal_ambiguo', f'Evento {mv.numero}: a ordem dos documentos não pôde ser lida dos '
                            'rótulos; ficou a data e hora em que foram anexados.'))
    return alertas


# --- leitura de XML/SOAP (independente da versão) ---------------------------------------------

def local(tag):
    return tag.rsplit('}', 1)[-1]


def filho(el, nome):
    if el is None:
        return None
    for f in el:
        if local(f.tag) == nome:
            return f
    return None


def filhos(el, nome):
    return [f for f in el if local(f.tag) == nome] if el is not None else []


def texto(el, *caminho):
    for nome in caminho:
        if el is None:
            return ''
        el = filho(el, nome)
    return (el.text or '').strip() if el is not None else ''


def textos(el, nome):
    """Textos não vazios dos filhos com esse nome."""
    return [t for f in filhos(el, nome) if (t := (f.text or '').strip())]


def data(valor):
    if not valor:
        return None
    # Só dígitos (AAAAMMDDHHMMSS, MNI 2.2.2) nunca casa com os formatos ISO: vai direto ao seu.
    formatos = ('%Y%m%d%H%M%S',) if valor.isdigit() else ('%Y-%m-%dT%H:%M:%S%z', '%Y-%m-%dT%H:%M:%S')
    for formato in formatos:
        try:
            return datetime.strptime(valor.replace('Z', '+00:00'), formato)
        except ValueError:
            continue
    return None


def data_local(valor):
    """Como data(), mas a data sem fuso (ex.: AAAAMMDDHHMMSS) é horário de Brasília (fuso do projeto)."""
    convertida = data(valor)
    if convertida is not None and timezone.is_naive(convertida):
        convertida = timezone.make_aware(convertida, timezone.get_default_timezone())
    return convertida


def ordem_data(valor):
    """Chave de ordenação que aceita datas vazias (vão para o fim) e com/sem fuso horário."""
    return valor.timestamp() if valor is not None else float('-inf')


def numero(valor, tipo=float):
    try:
        return tipo(valor) if valor else None
    except ValueError:
        return None


def booleano(valor):
    """'true'/'1' → True, 'false'/'0' → False, vazio ou outro valor → None (não informado)."""
    valor = (valor or '').strip().lower()
    return True if valor in ('true', '1') else False if valor in ('false', '0') else None


def data_simples(valor):
    """Data sem hora: AAAA-MM-DD (3.0) ou AAAAMMDD (2.2.2)."""
    for formato in ('%Y-%m-%d', '%Y%m%d'):
        try:
            return datetime.strptime((valor or '').strip()[:10], formato).date()
        except ValueError:
            continue
    return None


NS_XSI = 'http://www.w3.org/2001/XMLSchema-instance'


def nulo(el):
    """Elemento ausente ou xsi:nil="true" (o eproc manda <pessoaRelacionada xsi:nil="true"/>)."""
    return el is None or el.get(f'{{{NS_XSI}}}nil', '').lower() == 'true'


def numero_unico(valor):
    """Número de processo com os zeros à esquerda que o eproc às vezes perde (18 → 20 dígitos)."""
    digitos = re.sub(r'\D', '', valor or '')
    return digitos.zfill(20) if digitos and len(digitos) < 20 else digitos or (valor or '')


# Tipo de pessoa do MNI 2.2.2 nos códigos do 3.0.
QUALIFICACOES = {'fisica': 'FIS', 'juridica': 'JUR', 'autoridade': 'AUT', 'orgaorepresentacao': 'ORP'}


def qualificacao(valor):
    valor = (valor or '').strip()
    return QUALIFICACOES.get(valor.lower(), valor.upper())


def envelope_soap(requisicao):
    """Envelope SOAP 1.1 vazio com o elemento de requisição (nome qualificado) no Body: (envelope, requisição)."""
    env = Element(f'{{{NS_SOAP}}}Envelope')
    req = SubElement(SubElement(env, f'{{{NS_SOAP}}}Body'), requisicao)
    return env, req


def serializar(env) -> bytes:
    return tostring(env, encoding='utf-8', xml_declaration=True)


def corpo_resposta(conteudo):
    """Primeiro elemento do Body do envelope SOAP; SOAP Fault vira ErroMNI."""
    try:
        raiz = ElementTree.fromstring(conteudo)
    except Exception as exc:
        raise ErroMNI('O tribunal enviou uma resposta inválida.') from exc
    corpo = filho(raiz, 'Body')
    if corpo is None or not len(corpo):
        raise ErroMNI('O tribunal enviou uma resposta inválida.')
    resposta = corpo[0]
    if local(resposta.tag) == 'Fault':
        detalhe = texto(resposta, 'faultstring') or 'erro não especificado'
        raise ErroMNI(f'O tribunal recusou a consulta: {detalhe}')
    return resposta


def separar_mtom(conteudo, content_type):
    """Resposta MTOM/XOP (multipart/related): devolve (XML raiz, {content-id: bytes}).

    Sem multipart, devolve o próprio conteúdo e nenhum anexo.
    """
    if 'multipart/related' not in (content_type or '').lower():
        return conteudo, {}
    mensagem = email.message_from_bytes(
        f'Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n'.encode() + conteudo,
        policy=email.policy.compat32,
    )
    partes = [p for p in mensagem.walk() if not p.is_multipart()]
    if not partes:
        raise ErroMNI('O tribunal enviou uma resposta inválida.')
    anexos = {}
    for parte in partes[1:]:
        cid = (parte.get('Content-ID') or '').strip().strip('<>')
        anexos[cid] = parte.get_payload(decode=True) or b''
    return partes[0].get_payload(decode=True) or b'', anexos


def conteudo_binario(el, anexos) -> bytes:
    """Bytes de um elemento base64Binary: texto em base64 ou referência MTOM (xop:Include)."""
    if el is None:
        return b''
    include = next((f for f in el if f.tag == f'{{{NS_XOP}}}Include'), None)
    if include is not None:
        cid = unquote(include.get('href', '').removeprefix('cid:'))
        if cid not in anexos:
            raise ErroMNI('O tribunal enviou o documento em um formato inesperado.')
        return anexos[cid]
    if not (el.text or '').strip():
        return b''
    try:
        return base64.b64decode(''.join(el.text.split()), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ErroMNI('O conteúdo do documento recebido do tribunal está corrompido.') from exc
