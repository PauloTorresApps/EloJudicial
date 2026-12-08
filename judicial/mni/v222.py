"""Cliente do MNI 2.2.2 (namespace http://www.cnj.jus.br/servico-intercomunicacao-2.2.2/).

Usado por PJe, Projudi, e-SAJ, eproc (srv=intercomunicacao2.2) e serviços próprios
(ex.: TJRJ). Diferenças em relação ao MNI 3.0 que moldam esta classe:

- A autenticação vai em idConsultante/senhaConsultante, direto na requisição.
- A resposta traz sucesso/mensagem soltos, sem recibo.
- Os dados do processo vêm quase todos em atributos (numero, classeProcessual, nomeOrgao...).
- Não existe consultarDocumentosProcesso: o conteúdo dos documentos é pedido ao próprio
  consultarProcesso, com um <documento> por identificador (maxOccurs="unbounded").
- Não existe consultarCompetencias: a competência fica só com o código.
- Datas no formato AAAAMMDDHHMMSS, sem fuso: são horários de Brasília.
"""

from xml.etree.ElementTree import SubElement, tostring

from .base import ClienteMNI
from .comum import (
    CABECALHO, DOCUMENTOS, MOVIMENTOS, TODOS_OS_CONJUNTOS, Assunto, Aviso, ConteudoDocumento, Documento,
    DocumentoIdentificacao, Endereco, Movimento, OrgaoJulgador, Parte, Pessoa, Polo, Processo, Representante,
    ResultadoAlteracao, ResultadoAvisos, ResultadoDocumentos, ResultadoProcesso, booleano, conteudo_binario,
    corpo_resposta, data_local, data_simples, envelope_soap, filho, filhos, nulo, numero, numero_unico, ordem_data,
    organizar_processo, qualificacao, separar_mtom, serializar, texto, textos,
)

NS_SERVICO = 'http://www.cnj.jus.br/servico-intercomunicacao-2.2.2/'
NS_TIPOS_SERVICO = 'http://www.cnj.jus.br/tipos-servico-intercomunicacao-2.2.2'


class ClienteMNI222(ClienteMNI):
    VERSAO = '2.2.2'
    NAMESPACE_WSDL = NS_SERVICO
    PREFIXO_ACAO = NS_SERVICO
    OPERACAO_DOCUMENTO = 'consultarProcesso'

    # --- envelopes ---------------------------------------------------------------------------

    @staticmethod
    def envelope_avisos_pendentes(login, senha, todos_prazos=False, tipos=()):
        # O tipoConsultarAvisosPendentes do 2.2.2 não tem outroParametro nem tiposAviso: os dois não se aplicam
        # (FILTRA_TIPOS_AVISO = False impede pedir só um tipo).
        env, _ = _requisicao('consultarAvisosPendentes', login, senha)
        return serializar(env)

    @staticmethod
    def envelope_consultar_processo(login, senha, numero, conjuntos=TODOS_OS_CONJUNTOS, chave=''):
        # O tipoConsultarProcesso do 2.2.2 não tem parametros: a chave não vai (ACEITA_CHAVE_PROCESSO = False).
        # A ordem dos elementos segue a <sequence> de tipoConsultarProcesso. No 2.2.2 as partes vêm no cabeçalho.
        return _envelope_processo(login, senha, numero, movimentos=MOVIMENTOS in conjuntos,
                                  cabecalho=CABECALHO in conjuntos, documentos=DOCUMENTOS in conjuntos)

    @staticmethod
    def envelope_consultar_alteracao(login, senha, numero):
        env, req = _requisicao('consultarAlteracao', login, senha)
        SubElement(req, f'{{{NS_TIPOS_SERVICO}}}numeroProcesso').text = numero
        return serializar(env)

    @staticmethod
    def envelope_consultar_documentos(login, senha, numero, ids_documentos, chave=''):
        # Vai pelo consultarProcesso, que no 2.2.2 não tem parametros: a chave não vai (ACEITA_CHAVE_PROCESSO = False).
        return _envelope_processo(login, senha, numero, movimentos=False, cabecalho=False,
                                  documentos=True, ids_documentos=ids_documentos)

    # --- interpretação -------------------------------------------------------------------------

    @staticmethod
    def interpretar_avisos_pendentes(conteudo):
        resposta = corpo_resposta(conteudo)
        sucesso, mensagens = _situacao(resposta)
        avisos = []
        for a in filhos(resposta, 'aviso'):
            processo = filho(a, 'processo')
            orgao = filho(processo, 'orgaoJulgador')
            pessoa = filho(filho(a, 'destinatario'), 'pessoa')
            avisos.append(Aviso(
                id=a.get('idAviso', ''),
                tipo_codigo=a.get('tipoComunicacao', ''),
                numero_processo=processo.get('numero', '') if processo is not None else '',
                destinatario=_nome_parte(filho(a, 'destinatario')),
                orgao_julgador=orgao.get('nomeOrgao', '') if orgao is not None else '',
                data_disponibilizacao=_data(texto(a, 'dataDisponibilizacao')),
                xml=tostring(a, encoding='unicode'),
                processo=_processo_do_aviso(processo),
                destinatario_documento=pessoa.get('numeroDocumentoPrincipal', '') if pessoa is not None else '',
                destinatario_qualificacao=qualificacao(pessoa.get('tipoPessoa', '')) if pessoa is not None else '',
                orgao_julgador_codigo=orgao.get('codigoOrgao', '') if orgao is not None else '',
                orgao_julgador_instancia=orgao.get('instancia', '') if orgao is not None else '',
                orgao_julgador_localidade=orgao.get('codigoMunicipioIBGE', '') if orgao is not None else '',
                parametros=[(o.get('nome', ''), o.get('valor', '')) for o in filhos(a, 'outroParametro') if o.get('nome')],
            ))
        avisos.sort(key=lambda av: ordem_data(av.data_disponibilizacao), reverse=True)
        return ResultadoAvisos(sucesso=sucesso, mensagens=mensagens, avisos=avisos)

    @staticmethod
    def interpretar_processo(conteudo):
        resposta = corpo_resposta(conteudo)
        sucesso, mensagens = _situacao(resposta)
        el = filho(resposta, 'processo')
        if el is None:
            return ResultadoProcesso(sucesso=sucesso, mensagens=mensagens)

        basicos = filho(el, 'dadosBasicos')
        processo = Processo(numero=basicos.get('numero', '') if basicos is not None else '')
        if basicos is not None:
            _cabecalho(processo, basicos)
            processo.xml_cabecalho = tostring(basicos, encoding='unicode')
        for m in filhos(el, 'movimento'):
            nacional, local = filho(m, 'movimentoNacional'), filho(m, 'movimentoLocal')
            complementos = textos(m, 'complemento') + textos(nacional, 'complemento')
            descricao = _descricao_movimento(m, complementos)
            processo.movimentos.append(Movimento(
                data_hora=_data(m.get('dataHora', '')),
                descricao=descricao,
                complementos=[c for c in complementos if c != descricao],
                id=m.get('identificadorMovimento', ''),
                ids_documentos=textos(m, 'idDocumentoVinculado'),
                nivel_sigilo=numero(m.get('nivelSigilo', ''), int),
                codigo_nacional=numero(nacional.get('codigoNacional', ''), int) if nacional is not None else None,
                codigo_local=numero(local.get('codigoMovimento', ''), int) if local is not None else None,
                codigo_pai_nacional=numero(local.get('codigoPaiNacional', ''), int) if local is not None else None,
            ))
        organizar_processo(processo, [_documento(d) for d in filhos(el, 'documento')])
        return ResultadoProcesso(sucesso=sucesso, mensagens=mensagens, processo=processo)

    @staticmethod
    def interpretar_alteracao(conteudo):
        """No 2.2.2 cada hash é uma string (SHA-1, pelo XSD), sem o elemento do algoritmo."""
        resposta = corpo_resposta(conteudo)
        sucesso, mensagens = _situacao(resposta)
        hashes = {conjunto: valor for conjunto, nome in (
            (CABECALHO, 'hashCabecalho'), (MOVIMENTOS, 'hashMovimentacoes'), (DOCUMENTOS, 'hashDocumentos'),
        ) if (valor := texto(resposta, nome))}
        return ResultadoAlteracao(sucesso=sucesso, mensagens=mensagens, hashes=hashes)

    @staticmethod
    def interpretar_documentos(conteudo, content_type=''):
        """Documentos com conteúdo dentro de processo > documento (inclusive os vinculados).

        O conteúdo pode vir em base64 no XML ou como anexo MTOM (xop:Include).
        """
        conteudo, anexos = separar_mtom(conteudo, content_type)
        resposta = corpo_resposta(conteudo)
        sucesso, mensagens = _situacao(resposta)
        documentos = []
        pendentes = filhos(filho(resposta, 'processo'), 'documento')
        for d in pendentes:  # busca em largura: a lista cresce com os vinculados durante o laço
            pendentes.extend(filhos(d, 'documentoVinculado'))
            dados = conteudo_binario(filho(d, 'conteudo'), anexos)
            if dados:
                documentos.append(ConteudoDocumento(
                    id=d.get('idDocumento', ''), mimetype=d.get('mimetype') or 'application/octet-stream', dados=dados,
                ))
        return ResultadoDocumentos(sucesso=sucesso, mensagens=mensagens, documentos=documentos)


# --- auxiliares do MNI 2.2.2 ---------------------------------------------------------------------

def _requisicao(nome, login, senha):
    env, req = envelope_soap(f'{{{NS_SERVICO}}}{nome}')
    SubElement(req, f'{{{NS_TIPOS_SERVICO}}}idConsultante').text = login
    SubElement(req, f'{{{NS_TIPOS_SERVICO}}}senhaConsultante').text = senha
    return env, req


def _envelope_processo(login, senha, numero, *, movimentos, cabecalho, documentos, ids_documentos=()):
    env, req = _requisicao('consultarProcesso', login, senha)
    SubElement(req, f'{{{NS_TIPOS_SERVICO}}}numeroProcesso').text = numero
    for nome, valor in (('movimentos', movimentos), ('incluirCabecalho', cabecalho), ('incluirDocumentos', documentos)):
        SubElement(req, f'{{{NS_TIPOS_SERVICO}}}{nome}').text = 'true' if valor else 'false'
    for id_documento in ids_documentos:
        SubElement(req, f'{{{NS_TIPOS_SERVICO}}}documento').text = id_documento
    return serializar(env)


def _situacao(resposta):
    sucesso = texto(resposta, 'sucesso').lower() == 'true'
    mensagem = texto(resposta, 'mensagem')
    return sucesso, [mensagem] if mensagem else []


_data = data_local  # AAAAMMDDHHMMSS sem fuso é horário de Brasília


def _nome_parte(parte):
    if parte is None:
        return ''
    pessoa = filho(parte, 'pessoa')
    if pessoa is not None:
        return pessoa.get('nome', '')
    return texto(parte, 'interessePublico')


def _processo_do_aviso(el):
    """No 2.2.2 o aviso traz o tipoCabecalhoProcesso inteiro (atributos e polos)."""
    if el is None or not el.get('numero'):
        return None
    processo = Processo(numero=numero_unico(el.get('numero', '')))
    _cabecalho(processo, el)
    return processo


def _cabecalho(processo, basicos):
    processo.classe = basicos.get('classeProcessual', '')
    processo.competencia = basicos.get('competencia', '')
    processo.codigo_localidade = basicos.get('codigoLocalidade', '')
    processo.data_ajuizamento = processo.data_ajuizamento_mni = _data(basicos.get('dataAjuizamento', ''))
    processo.nivel_sigilo = numero(basicos.get('nivelSigilo', ''), int)
    processo.intervencao_mp = booleano(basicos.get('intervencaoMP', ''))
    processo.tamanho_bytes = numero(basicos.get('tamanhoProcesso', ''), int)
    orgao = filho(basicos, 'orgaoJulgador')
    if orgao is not None:
        processo.orgao = OrgaoJulgador(
            codigo=orgao.get('codigoOrgao', ''), nome=orgao.get('nomeOrgao', ''), instancia=orgao.get('instancia', ''),
            codigo_municipio_ibge=orgao.get('codigoMunicipioIBGE', ''),
        )
        processo.orgao_julgador = processo.orgao.nome
    processo.valor_causa = numero(texto(basicos, 'valorCausa'))
    processo.outros_numeros = textos(basicos, 'outrosnumeros')
    processo.prioridades = textos(basicos, 'prioridade')
    processo.magistrados = textos(basicos, 'magistradoAtuante')
    processo.parametros = [(o.get('nome', ''), o.get('valor', '')) for o in filhos(basicos, 'outroParametro') if o.get('nome')]
    processo.vinculados = [(numero_unico(v.get('numeroProcesso', '')), v.get('vinculo', ''))
                           for v in filhos(basicos, 'processoVinculado')]
    for a in filhos(basicos, 'assunto'):
        local = filho(a, 'assuntoLocal')
        processo.assunto_lista.append(Assunto(
            principal=booleano(a.get('principal', '')) is True,
            codigo_nacional=numero(texto(a, 'codigoNacional'), int),
            codigo_local=numero(local.get('codigoAssunto', ''), int) if local is not None else None,
            codigo_pai_nacional=numero(local.get('codigoPaiNacional', ''), int) if local is not None else None,
            descricao=local.get('descricao', '') if local is not None else '',
        ))
    processo.assuntos = [a.rotulo for a in processo.assunto_lista]
    for p in filhos(basicos, 'polo'):
        polo = Polo(codigo=p.get('polo', ''))
        polo.partes = [_parte(parte) for parte in filhos(p, 'parte')]
        processo.polos.append(polo)


def _parte(el) -> Parte:
    pessoa_el = filho(el, 'pessoa')
    pessoa = _pessoa(pessoa_el) if not nulo(pessoa_el) else None
    interesse = texto(el, 'interessePublico')
    return Parte(
        nome=(pessoa.nome if pessoa else interesse) or '—',
        documento=pessoa.documento_principal if pessoa else '',
        tipo_pessoa=pessoa.qualificacao if pessoa else '',
        representantes=[
            Representante(nome=a.get('nome', ''), inscricao=a.get('inscricao', ''), tipo=a.get('tipoRepresentante', ''),
                          documento=a.get('numeroDocumentoPrincipal', ''), intimacao=booleano(a.get('intimacao', '')),
                          enderecos=[_endereco(e) for e in filhos(a, 'endereco')])
            for a in filhos(el, 'advogado') if a.get('nome')
        ],
        pessoa=pessoa,
        interesse_publico='' if pessoa else interesse,
        assistencia_judiciaria=booleano(el.get('assistenciaJudiciaria', '')),
        intimacao_pendente=numero(el.get('intimacaoPendente', ''), int),
        relacionamento_processual=el.get('relacionamentoProcessual', ''),
        relacionadas=[_parte(r) for r in filhos(el, 'pessoaProcessualRelacionada')],
    )


def _pessoa(el) -> Pessoa:
    vinculada = filho(el, 'pessoaVinculada')
    return Pessoa(
        nome=el.get('nome', ''),
        qualificacao=qualificacao(el.get('tipoPessoa', '')),
        documento_principal=el.get('numeroDocumentoPrincipal', ''),
        sexo=el.get('sexo', ''),
        data_nascimento=data_simples(el.get('dataNascimento', '')),
        data_obito=data_simples(el.get('dataObito', '')),
        nome_genitor=el.get('nomeGenitor', ''),
        nome_genitora=el.get('nomeGenitora', ''),
        nacionalidade=el.get('nacionalidade', ''),
        cidade_natural=el.get('cidadeNatural', ''),
        uf_natural=el.get('estadoNatural', ''),
        outros_nomes=textos(el, 'outroNome'),
        documentos=[
            DocumentoIdentificacao(tipo=d.get('tipoDocumento', ''), codigo=d.get('codigoDocumento', ''),
                                   emissor=d.get('emissorDocumento', ''), nome=d.get('nome', ''))
            for d in filhos(el, 'documento') if d.get('codigoDocumento')
        ],
        enderecos=[_endereco(e) for e in filhos(el, 'endereco')],
        relacionadas=[
            (r.get('modalidadeRelacionamento', ''), _pessoa(filho(r, 'pessoa')))
            for r in filhos(el, 'pessoaRelacionada') if not nulo(filho(r, 'pessoa'))
        ],
        vinculada=_pessoa(vinculada) if not nulo(vinculada) else None,
    )


def _endereco(el) -> Endereco:
    return Endereco(
        cep=el.get('cep', ''), logradouro=texto(el, 'logradouro'), numero=texto(el, 'numero'),
        complemento=texto(el, 'complemento'), bairro=texto(el, 'bairro'), cidade=texto(el, 'cidade'),
        uf=texto(el, 'estado'), pais=texto(el, 'pais'),
    )


def _descricao_movimento(m, complementos):
    movimento_local = filho(m, 'movimentoLocal')
    if movimento_local is not None and movimento_local.get('descricao'):
        return movimento_local.get('descricao')
    if complementos:
        return complementos[0]
    nacional = filho(m, 'movimentoNacional')
    if nacional is not None:
        return f"Movimento {nacional.get('codigoNacional', '')}".strip()
    return 'Movimento'


def _documento(el) -> Documento:
    # O conteúdo (base64) é ignorado de propósito: só os dados do documento são usados.
    params = [(p.get('nome', ''), p.get('valor', '')) for p in filhos(el, 'outroParametro') if p.get('nome')]
    por_nome = dict(params)
    return Documento(
        id=el.get('idDocumento', ''),
        descricao=el.get('descricao', ''),
        rotulo=por_nome.get('rotulo', ''),
        data_hora=_data(el.get('dataHora', '')),
        id_movimento=el.get('movimento', ''),
        nivel_sigilo=numero(el.get('nivelSigilo', ''), int),
        mimetype=el.get('mimetype', ''),
        tamanho=numero(por_nome.get('tamanho', ''), int),
        vinculados=[_documento(v) for v in filhos(el, 'documentoVinculado')],
        tipo_local=el.get('tipoDocumentoLocal', ''),
        tipo_codigo=numero(el.get('tipoDocumento', ''), int),
        hash=el.get('hash', ''),
        parametros=[(n, v) for n, v in params if n not in ('rotulo', 'tamanho')],
    )
