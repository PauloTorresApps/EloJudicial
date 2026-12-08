"""Cliente do MNI 3.0 (namespace http://www.cnj.jus.br/mni/v300/).

Operações: consultarAvisosPendentes, consultarProcesso, consultarDocumentosProcesso,
consultarTeorComunicacao e consultarCompetencias. Usado pelo eproc e pelo PJe da Justiça do Trabalho.
"""

import logging
from xml.etree.ElementTree import SubElement, tostring

from django.core.cache import cache

from .base import ClienteMNI
from .comum import (
    CABECALHO, DOCUMENTOS, MOVIMENTOS, TODOS_OS_CONJUNTOS, Assunto, Aviso, ComunicacaoProcessual, ConteudoDocumento,
    Deslocamento, Documento, DocumentoIdentificacao, Endereco, ErroMNI, Movimento, OrgaoJulgador, Parte, Pessoa, Polo,
    Processo, Representante, ResultadoAlteracao, ResultadoAvisos, ResultadoDocumentos, ResultadoProcesso, ResultadoTeor,
    booleano, conteudo_binario, corpo_resposta, data, data_local, data_simples, envelope_soap, filho, filhos, nulo,
    numero, numero_unico, ordem_data, organizar_processo, qualificacao, separar_mtom, serializar, texto, textos,
)

logger = logging.getLogger('judicial.mni')

NS_MNI = 'http://www.cnj.jus.br/mni/v300/'
NS_SERVICO = 'http://www.cnj.jus.br/mni/v300/tipos-servico-intercomunicacao'
NS_TIPOS = 'http://www.cnj.jus.br/mni/v300/intercomunicacao'
CACHE_TABELAS = 24 * 60 * 60  # tabelas de apoio (ex.: competências) mudam raramente


class ClienteMNI300(ClienteMNI):
    VERSAO = '3.0'
    FILTRA_TIPOS_AVISO = True
    NAMESPACE_WSDL = NS_MNI
    PREFIXO_ACAO = NS_MNI
    OPERACAO_DOCUMENTO = 'consultarDocumentosProcesso'
    OPERACAO_TEOR = 'consultarTeorComunicacao'
    ACEITA_CHAVE_PROCESSO = True

    # --- envelopes ---------------------------------------------------------------------------

    @staticmethod
    def envelope_avisos_pendentes(login, senha, todos_prazos=False, tipos=()):
        env, req = _requisicao('requisicaoConsultarAvisosPendentes', login, senha)
        # tiposAviso filtra pelo tipo real do aviso (o tipoComunicacao da resposta pode ser outro).
        # Na <sequence> do XSD, vem antes de outroParametro.
        for tipo in tipos:
            SubElement(req, f'{{{NS_SERVICO}}}tiposAviso').text = tipo
        # Pede o movimento que gerou cada aviso, a situação dele e a audiência (outroParametro na resposta).
        SubElement(req, f'{{{NS_SERVICO}}}outroParametro', {'nome': 'informacoesDetalhadas', 'valor': 'true'})
        # todosPrazos=true traz também os avisos com o prazo já em curso; false, só os que aguardam a ciência.
        # Vai sempre explícito: ausente, o eproc usa a configuração do usuário de serviço.
        SubElement(req, f'{{{NS_SERVICO}}}outroParametro',
                   {'nome': 'todosPrazos', 'valor': 'true' if todos_prazos else 'false'})
        return serializar(env)

    @staticmethod
    def envelope_consultar_processo(login, senha, numero, conjuntos=TODOS_OS_CONJUNTOS, chave=''):
        """Só os conjuntos pedidos vão com true; os demais, com false explícito (no eproc, ausente vale false).

        As partes ficam dentro do cabeçalho: incluirPartes acompanha o incluirCabecalho.
        """
        env, req = _requisicao('requisicaoConsultarProcesso', login, senha)
        # A ordem dos elementos segue a <sequence> do XSD.
        SubElement(req, f'{{{NS_SERVICO}}}numeroProcesso').text = numero
        cabecalho = CABECALHO in conjuntos
        for nome, valor in (('incluirCabecalho', cabecalho), ('incluirPartes', cabecalho), ('incluirEnderecos', False),
                            ('incluirMovimentos', MOVIMENTOS in conjuntos), ('incluirDocumentos', DOCUMENTOS in conjuntos)):
            SubElement(req, f'{{{NS_SERVICO}}}{nome}').text = 'true' if valor else 'false'
        # Parâmetros adicionais (último elemento da sequência): pede as descrições
        # de classe, assuntos, movimentos etc., além dos códigos.
        SubElement(req, f'{{{NS_SERVICO}}}parametros', {'nome': 'incluirDescricoes', 'valor': 'true'})
        if chave:  # chave do processo informada pelo usuário: libera, por ex., documentos restritos a quem a tem
            SubElement(req, f'{{{NS_SERVICO}}}parametros', {'nome': 'chave', 'valor': chave})
        return serializar(env)

    @staticmethod
    def envelope_consultar_alteracao(login, senha, numero):
        env, req = _requisicao('requisicaoConsultarAlteracao', login, senha)
        SubElement(req, f'{{{NS_SERVICO}}}numeroProcesso').text = numero
        return serializar(env)

    @staticmethod
    def envelope_consultar_documentos(login, senha, numero, ids_documentos, chave=''):
        env, req = _requisicao('requisicaoConsultarDocumentosProcesso', login, senha)
        SubElement(req, f'{{{NS_SERVICO}}}numeroProcesso').text = numero
        for id_documento in ids_documentos:  # idDocumento: maxOccurs="unbounded" no XSD
            SubElement(req, f'{{{NS_SERVICO}}}idDocumento').text = id_documento
        if chave:  # parametros: último elemento da <sequence>, depois dos idDocumento (judicial/docs/0010)
            SubElement(req, f'{{{NS_SERVICO}}}parametros', {'nome': 'chave', 'valor': chave})
        return serializar(env)

    @staticmethod
    def envelope_consultar_teor(login, senha, id_aviso='', numero_processo=''):
        # <choice> entre numeroProcesso e identificadorAviso. Pelo aviso: só ele. Pelo número do processo:
        # o tribunal dá ciência de todas as comunicações pendentes do consultante no processo.
        env, req = _requisicao('requisicaoConsultarTeorComunicacao', login, senha)
        if id_aviso:
            SubElement(req, f'{{{NS_SERVICO}}}identificadorAviso').text = id_aviso
        else:
            SubElement(req, f'{{{NS_SERVICO}}}numeroProcesso').text = numero_processo
        return serializar(env)

    @staticmethod
    def envelope_consultar_competencias(codigo_localidade):
        # Operação de suporte: não exige autenticação do consultante.
        env, req = envelope_soap(f'{{{NS_MNI}}}requisicaoConsultarCompetencias')
        SubElement(req, f'{{{NS_SERVICO}}}codigoLocalidade').text = codigo_localidade
        return serializar(env)

    # --- interpretação -------------------------------------------------------------------------

    @staticmethod
    def interpretar_avisos_pendentes(conteudo):
        resposta = corpo_resposta(conteudo)
        sucesso, mensagens = _recibo(resposta)
        avisos = []
        for a in filhos(resposta, 'avisos'):
            prazo = texto(a, 'prazo')
            detalhes = _parametros(a)  # só os do próprio aviso: os do processo vêm à parte
            evento = detalhes.get('identificadorMovimento', '')
            orgao = filho(a, 'remetente')
            if orgao is None:
                orgao = filho(filho(a, 'processo'), 'orgaoJulgador')
            avisos.append(Aviso(
                id=texto(a, 'idAviso'),
                tipo_codigo=texto(a, 'tipoComunicacao'),
                numero_processo=texto(a, 'numeroProcesso') or texto(a, 'processo', 'numero'),
                destinatario=texto(a, 'destinatario', 'nome'),
                orgao_julgador=texto(a, 'remetente', 'nome') or texto(a, 'processo', 'orgaoJulgador', 'nome'),
                data_disponibilizacao=data(texto(a, 'dataDisponibilizacao')),
                tipo_prazo=texto(a, 'tipoPrazo'),
                prazo=int(prazo) if prazo.isdigit() else None,
                evento=int(evento) if evento.isdigit() else None,
                movimento=detalhes.get('descricaoMovimento', ''),
                data_movimento=data_local(detalhes.get('dataHoraMovimento', '')),
                situacao_tribunal=detalhes.get('status', ''),
                rito=_parametros(filho(a, 'processo')).get('ritoProcessual', ''),
                data_audiencia=data_local(detalhes.get('dataAudiencia', '')),
                situacao_audiencia=detalhes.get('statusAudiencia', ''),
                xml=tostring(a, encoding='unicode'),
                processo=_processo_do_aviso(a),
                destinatario_documento=texto(a, 'destinatario', 'numeroDocumentoPrincipal'),
                destinatario_qualificacao=qualificacao(texto(a, 'destinatario', 'qualificacaoPessoa')),
                orgao_julgador_codigo=texto(orgao, 'codigo'),
                orgao_julgador_instancia=texto(orgao, 'instancia'),
                orgao_julgador_localidade=texto(orgao, 'codigoLocalidade'),
                codigo_movimento=numero(detalhes.get('codigoMovimento', ''), int),
                codigo_movimento_nacional=numero(detalhes.get('codigoCNJ', ''), int),
                parametros=_lista_parametros(a),
            ))
        avisos.sort(key=lambda av: ordem_data(av.data_disponibilizacao), reverse=True)
        return ResultadoAvisos(sucesso=sucesso, mensagens=mensagens, avisos=avisos)

    @staticmethod
    def interpretar_teor(conteudo):
        resposta = corpo_resposta(conteudo)
        sucesso, mensagens = _recibo(resposta)
        comunicacoes = []
        for c in filhos(resposta, 'comunicacoes'):
            prazo = texto(c, 'prazo')
            # tipoParametro: nome e valor em atributos (o eproc manda dataInicioPrazo).
            parametros = [(p.get('nome', ''), p.get('valor', '')) for p in filhos(c, 'parametro')]
            comunicacoes.append(ComunicacaoProcessual(
                id=texto(c, 'id'),
                tipo_prazo=texto(c, 'tipoPrazo'),
                prazo=int(prazo) if prazo.isdigit() else None,
                data_referencia=data_local(texto(c, 'dataReferencia')),
                data_prazo_calculado=data_local(texto(c, 'dataPrazoCalculado')),
                inicio_prazo=data_local(next((v for n, v in parametros if n == 'dataInicioPrazo'), '')),
                teor=texto(c, 'teor'),
                parametros=parametros,
            ))
        return ResultadoTeor(sucesso=sucesso, mensagens=mensagens, comunicacoes=comunicacoes)

    @staticmethod
    def interpretar_processo(conteudo):
        resposta = corpo_resposta(conteudo)
        sucesso, mensagens = _recibo(resposta)
        el = filho(resposta, 'processo')
        if el is None:
            return ResultadoProcesso(sucesso=sucesso, mensagens=mensagens)

        basicos = filho(el, 'dadosBasicos')
        # MNI 3.0: dadosBasicos (tipoCabecalhoProcesso) > dadosBasicos (tipoCabecalhoProcessoSimples) > numero
        processo = Processo(numero=(
            texto(basicos, 'dadosBasicos', 'numero') or texto(basicos, 'numero') or texto(el, 'numeroProcesso')
            or (basicos.get('numero', '') if basicos is not None else '')
        ))
        if basicos is not None:
            _cabecalho(processo, basicos)
            processo.xml_cabecalho = tostring(basicos, encoding='unicode')
        for m in filhos(el, 'movimento'):
            complementos = textos(m, 'complemento')
            descricao = _descricao_movimento(m, complementos)
            local, nacional = filho(m, 'movimentoLocal'), filho(m, 'movimentoNacional')
            processo.movimentos.append(Movimento(
                data_hora=data(m.get('dataHora', '')),
                descricao=descricao,
                complementos=[c for c in complementos if c != descricao],
                id=m.get('idMovimento', ''),
                ids_documentos=textos(m, 'idDocumentoVinculado'),
                nivel_sigilo=numero(m.get('nivelSigilo', ''), int),
                codigo_nacional=numero(nacional.get('codigoNacional', ''), int) if nacional is not None else None,
                codigo_local=numero(local.get('codigoMovimento', ''), int) if local is not None else None,
                codigo_pai_nacional=numero(local.get('codigoPaiNacional', ''), int) if local is not None else None,
            ))
        organizar_processo(processo, [_documento(d) for d in filhos(el, 'documento')])
        _aplicar_parametros(processo)
        return ResultadoProcesso(sucesso=sucesso, mensagens=mensagens, processo=processo)

    @staticmethod
    def interpretar_alteracao(conteudo):
        resposta = corpo_resposta(conteudo)
        sucesso, mensagens = _recibo(resposta)
        hashes, algoritmo = {}, ''
        for conjunto, nome in ((CABECALHO, 'hashCabecalho'), (MOVIMENTOS, 'hashMovimentacoes'),
                               (DOCUMENTOS, 'hashDocumentos')):
            el = filho(resposta, nome)
            if (valor := texto(el, 'hash')):
                hashes[conjunto] = valor
                algoritmo = algoritmo or texto(el, 'algoritmo')
        return ResultadoAlteracao(sucesso=sucesso, mensagens=mensagens, hashes=hashes, algoritmo=algoritmo)

    @staticmethod
    def interpretar_documentos(conteudo, content_type=''):
        """Aceita o conteúdo em base64 no XML ou como anexo MTOM (xop:Include)."""
        conteudo, anexos = separar_mtom(conteudo, content_type)
        resposta = corpo_resposta(conteudo)
        sucesso, mensagens = _recibo(resposta)
        documentos = [
            ConteudoDocumento(
                id=texto(d, 'idDocumento'), mimetype=texto(d, 'mimetype') or 'application/octet-stream',
                dados=conteudo_binario(filho(d, 'conteudo'), anexos), encoding=texto(d, 'encoding'),
            )
            for d in filhos(resposta, 'documentos')
        ]
        return ResultadoDocumentos(sucesso=sucesso, mensagens=mensagens, documentos=documentos)

    @staticmethod
    def interpretar_competencias(conteudo):
        """{código: descrição} das competências da localidade."""
        resposta = corpo_resposta(conteudo)
        sucesso, mensagens = _recibo(resposta)
        if not sucesso:
            raise ErroMNI('O tribunal não retornou as competências: ' + ' '.join(mensagens))
        return {
            texto(c, 'codigo'): texto(c, 'descricao')
            for c in filhos(resposta, 'competencias') if texto(c, 'codigo')
        }

    # --- competências --------------------------------------------------------------------------

    def consultar_competencias(self, codigo_localidade):
        """Tabela de competências da localidade (consultarCompetencias), com cache de 24 horas."""
        chave = f'mni:competencias:{self.ambiente.pk}:{codigo_localidade}'
        if (tabela := cache.get(chave)) is not None:
            return tabela
        corpo = self.envelope_consultar_competencias(codigo_localidade)
        tabela = self.interpretar_competencias(self._enviar('consultarCompetencias', corpo))
        if tabela:  # tabela vazia pode ser localidade de outra instância ou falha momentânea: não fixa em cache
            cache.set(chave, tabela, CACHE_TABELAS)
        return tabela

    def descrever_competencia(self, processo):
        """Preenche processo.competencia_descricao. Falhas não impedem a exibição do processo."""
        if not processo.competencia or not processo.codigo_localidade:
            return
        try:
            tabela = self.consultar_competencias(processo.codigo_localidade)
        except ErroMNI as exc:
            logger.warning('Competências indisponíveis (ambiente %s, localidade %s): %s',
                           self.ambiente.pk, processo.codigo_localidade, exc)
            return
        processo.competencia_descricao = tabela.get(processo.competencia, '')


# --- auxiliares do MNI 3.0 -------------------------------------------------------------------------

def _requisicao(nome, login, senha):
    env, req = envelope_soap(f'{{{NS_MNI}}}{nome}')
    consultante = SubElement(req, f'{{{NS_SERVICO}}}consultante')
    auth = SubElement(consultante, f'{{{NS_TIPOS}}}autenticacaoSimples')
    SubElement(auth, f'{{{NS_TIPOS}}}usuario').text = login
    SubElement(auth, f'{{{NS_TIPOS}}}senha').text = senha
    return env, req


def _parametros(el):
    """{nome: valor} dos outroParametro filhos diretos de `el` (sem os vazios)."""
    return {p.get('nome'): valor for p in filhos(el, 'outroParametro') if (valor := p.get('valor', '').strip())}


def _recibo(resposta):
    recibo = filho(resposta, 'recibo')
    sucesso = texto(recibo, 'sucesso').lower() == 'true'
    mensagens = [texto(m, 'descritivo').lstrip('->').strip() for m in filhos(recibo, 'mensagens')]
    return sucesso, [m for m in mensagens if m]


def _campo(el, nome):
    """Valor de um campo que pode vir como elemento filho ou como atributo (variações entre tribunais)."""
    return texto(el, nome) or el.get(nome, '')


def _cabecalho(processo, basicos):
    simples = filho(basicos, 'dadosBasicos')
    processo.classe = _campo(basicos, 'classeProcessual') or texto(simples, 'classeProcessual')
    processo.competencia = texto(basicos, 'competencia')
    processo.codigo_localidade = texto(basicos, 'codigoLocalidade')
    orgao = filho(basicos, 'orgaoJulgador')
    if orgao is None:
        orgao = filho(simples, 'orgaoJulgador')
    if orgao is not None:
        processo.orgao = _orgao(orgao)
        processo.orgao_julgador = processo.orgao.nome
    processo.data_ajuizamento = processo.data_ajuizamento_mni = data(_campo(basicos, 'dataAjuizamento'))
    processo.valor_causa = numero(texto(basicos, 'valorCausa'))
    processo.nivel_sigilo = numero(_campo(basicos, 'nivelSigilo'), int)
    processo.intervencao_mp = booleano(texto(basicos, 'intervencaoMP'))
    processo.processo_fisico = booleano(texto(basicos, 'processoFisico'))
    processo.pedido_liminar_pendente = booleano(texto(basicos, 'pedidoLiminarPendente'))
    processo.tamanho_bytes = numero(texto(basicos, 'tamanhoProcesso'), int)
    processo.outros_numeros = textos(basicos, 'outrosNumeros')
    processo.prioridades = textos(basicos, 'prioridade')  # textos() já descarta o <prioridade/> vazio do eproc
    processo.magistrados = textos(basicos, 'magistradoAtuante')
    processo.parametros = _lista_parametros(basicos)
    processo.parametros_simples = _lista_parametros(simples)
    processo.vinculados = [
        (numero_unico(v.get('numeroProcesso', '') or texto(v, 'numeroProcesso')), v.get('vinculo', '') or texto(v, 'vinculo'))
        for v in filhos(basicos, 'processoVinculado')
    ]
    processo.deslocamentos = [
        Deslocamento(
            justica=numero(texto(d, 'unidadeJudiciaria', 'justica'), int),
            tribunal=texto(d, 'unidadeJudiciaria', 'tribunal'),
            unidade=texto(d, 'unidadeJudiciaria', 'unidade'),
            recebido_em=data(texto(d, 'dataAjuizamento')),
            numero=numero_unico(texto(d, 'numeroProcesso')),
            numero_interno=texto(d, 'numeroInterno'),
            classe=numero(texto(d, 'classeProcessual'), int),
        )
        for d in filhos(basicos, 'historicoDeslocamento')
    ]
    for a in filhos(basicos, 'assunto'):
        local = filho(a, 'assuntoLocal')
        processo.assunto_lista.append(Assunto(
            principal=booleano(a.get('principal', '')) is True,
            codigo_nacional=numero(texto(a, 'codigoNacional'), int),
            codigo_local=numero(local.get('codigoAssunto', ''), int) if local is not None else None,
            codigo_pai_nacional=numero(local.get('codigoPaiNacional', ''), int) if local is not None else None,
            codigo_local_pai=(numero(filho(local, 'assuntoLocalPai').get('codigoAssunto', ''), int)
                              if filho(local, 'assuntoLocalPai') is not None else None),
            descricao=local.get('descricao', '') if local is not None else '',
        ))
    processo.assuntos = [a.rotulo for a in processo.assunto_lista]
    for p in filhos(basicos, 'polo'):
        polo = Polo(codigo=p.get('polo', ''))
        polo.partes = [_parte(parte) for parte in filhos(p, 'parte')]
        processo.polos.append(polo)


def _processo_do_aviso(aviso):
    """tipoCabecalhoProcessoSimples do aviso: número, classe, órgão julgador e outroParametro (sem partes)."""
    el = filho(aviso, 'processo')
    numero = texto(aviso, 'numeroProcesso') or texto(el, 'numero')
    if el is None or not numero:
        return None
    processo = Processo(numero=numero_unico(numero), classe=texto(el, 'classeProcessual'))
    orgao = filho(el, 'orgaoJulgador')
    if orgao is None:
        orgao = filho(aviso, 'remetente')
    if orgao is not None:
        processo.orgao = _orgao(orgao)
        processo.orgao_julgador = processo.orgao.nome
    processo.parametros = _lista_parametros(el)
    _aplicar_parametros(processo)
    return processo


def _lista_parametros(el):
    return [
        (o.get('nome', ''), o.get('valor', '') or (o.text or '').strip())
        for o in filhos(el, 'outroParametro') if o.get('nome')
    ]


def _orgao(el) -> OrgaoJulgador:
    colegiado = filho(el, 'orgaoColegiado')
    return OrgaoJulgador(
        codigo=texto(el, 'codigo') or el.get('codigoOrgao', ''),
        nome=texto(el, 'nome') or el.get('nomeOrgao', ''),
        instancia=texto(el, 'instancia') or el.get('instancia', ''),
        codigo_localidade=texto(el, 'codigoLocalidade'),
        codigo_municipio_ibge=el.get('codigoMunicipioIBGE', ''),
        colegiado=_orgao(colegiado) if not nulo(colegiado) else None,
    )


def _parte(el) -> Parte:
    pessoa_el = filho(el, 'pessoa')
    pessoa = _pessoa(pessoa_el) if not nulo(pessoa_el) else None
    interesse = texto(el, 'interessePublico')
    if pessoa is not None:
        nome = pessoa.nome or '—'
    else:
        nome = 'Interesse público' if interesse.lower() == 'true' else (interesse or '—')
    return Parte(
        nome=nome,
        documento=pessoa.documento_principal if pessoa else '',
        tipo_pessoa=pessoa.qualificacao if pessoa else '',
        representantes=[_representante(a) for a in filhos(el, 'advogado') if a.get('nome')],
        pessoa=pessoa,
        interesse_publico='' if pessoa is not None else interesse,
        situacao=texto(el, 'situacao'),
        assistencia_judiciaria=booleano(texto(el, 'assistenciaJudiciaria')),
        intimacao_pendente=numero(texto(el, 'intimacaoPendente'), int),
        relacionamento_processual=texto(el, 'relacionamentoProcessual'),
        complementos=textos(el, 'complemento'),
        relacionadas=[_parte(r) for r in filhos(el, 'pessoaProcessualRelacionada') if not nulo(r)],
    )


def _pessoa(el) -> Pessoa:
    """tipoPessoa. O eproc deixa vazio o qualificacaoPessoa do dadosBasicos e o repete fora dele."""
    basicos = filho(el, 'dadosBasicos')
    cidade = filho(el, 'cidadeNatural')
    vinculada = filho(el, 'pessoaVinculada')
    return Pessoa(
        nome=texto(basicos, 'nome') or texto(el, 'nome'),
        qualificacao=qualificacao(texto(basicos, 'qualificacaoPessoa') or texto(el, 'qualificacaoPessoa')),
        documento_principal=texto(basicos, 'numeroDocumentoPrincipal') or texto(el, 'numeroDocumentoPrincipal'),
        justificativa_sem_documento=(texto(basicos, 'justificativaAusenciaDocumentoPrincipal')
                                     or texto(el, 'justificativaAusenciaDocumentoPrincipal')),
        sexo=texto(el, 'sexo'),
        data_nascimento=data_simples(texto(el, 'dataNascimento')),
        data_obito=data_simples(texto(el, 'dataObito')),
        nome_genitor=texto(el, 'nomeGenitor'),
        nome_genitora=texto(el, 'nomeGenitora'),
        nacionalidade=texto(el, 'nacionalidade'),
        cidade_natural=texto(cidade, 'municipio'),
        uf_natural=texto(cidade, 'unidadeFederacao'),
        ibge_natural=texto(cidade, 'codigoIBGE'),
        escolaridade=numero(texto(el, 'escolaridade'), int),
        outros_nomes=textos(el, 'outroNome'),
        documentos=[
            DocumentoIdentificacao(tipo=d.get('tipoDocumento', ''), codigo=d.get('codigoDocumento', ''),
                                   emissor=d.get('emissorDocumento', ''), nome=d.get('nome', ''))
            for d in filhos(el, 'documento') if d.get('codigoDocumento')
        ],
        enderecos=[_endereco(e) for e in filhos(el, 'endereco') if not nulo(e)],
        relacionadas=[
            (r.get('modalidadeRelacionamento', ''), _pessoa(filho(r, 'pessoa')))
            for r in filhos(el, 'pessoaRelacionada') if not nulo(r) and not nulo(filho(r, 'pessoa'))
        ],
        vinculada=_pessoa(vinculada) if not nulo(vinculada) else None,
    )


def _representante(el) -> Representante:
    return Representante(
        nome=el.get('nome', ''), inscricao=el.get('inscricao', ''), tipo=el.get('tipoRepresentante', ''),
        documento=el.get('numeroDocumentoPrincipal', ''), intimacao=booleano(el.get('intimacao', '')),
        enderecos=[_endereco(e) for e in filhos(el, 'endereco') if not nulo(e)],
    )


def _endereco(el) -> Endereco:
    cidade = filho(el, 'cidade')
    return Endereco(
        cep=texto(el, 'cep') or el.get('cep', ''),
        logradouro=texto(el, 'logradouro'), numero=texto(el, 'numero'), complemento=texto(el, 'complemento'),
        bairro=texto(el, 'bairro'),
        cidade=texto(cidade, 'municipio') or (cidade.text or '').strip() if cidade is not None else '',
        uf=texto(el, 'unidadeFederacao') or texto(cidade, 'unidadeFederacao'),
        codigo_ibge=texto(cidade, 'codigoIBGE'),
        pais=texto(el, 'pais'),
    )


def _documento(el) -> Documento:
    # O conteúdo (base64) é ignorado de propósito: só os dados do documento são usados.
    params = [(p.get('nome', ''), p.get('valor', '')) for p in filhos(el, 'outroParametro') if p.get('nome')]
    por_nome = dict(params)
    conteudo = filho(el, 'conteudo')
    return Documento(
        id=_campo(el, 'idDocumento'),
        descricao=_campo(el, 'descricao'),
        rotulo=por_nome.get('rotulo', ''),
        data_hora=data(_campo(el, 'dataHora')),
        id_movimento=_campo(el, 'idMovimento'),
        nivel_sigilo=numero(_campo(el, 'nivelSigilo'), int),
        mimetype=texto(conteudo, 'mimetype'),
        tamanho=numero(por_nome.get('tamanho') or _campo(el, 'tamanhoConteudo'), int),
        vinculados=[_documento(v) for v in filhos(el, 'documentoVinculado')],
        tipo_local=_campo(el, 'codigoTipoDocumentoLocal'),
        tipo_codigo=numero(_campo(el, 'codigoTipoDocumento'), int),
        encoding=texto(conteudo, 'encoding'),
        hash=texto(conteudo, 'hash', 'hash'),
        algoritmo_hash=texto(conteudo, 'hash', 'algoritmo'),
        parametros=[(n, v) for n, v in params if n not in ('rotulo', 'tamanho')],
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


def _aplicar_parametros(processo):
    """Usa os outroParametro do eproc (com incluirDescricoes=true) para completar o processo."""
    params = {}
    for nome, valor in processo.parametros:
        params.setdefault(nome, valor)
    processo.classe_descricao = params.get('desClasse', '')
    processo.situacao = params.get('situacao', '')
    processo.rito = params.get('ritoProcessual', '')
    processo.prioridades_tribunal = [v for n, v in processo.parametros if n == 'prioridade' and v]
    if params.get('dataAutuacao'):
        processo.data_autuacao = data_local(params['dataAutuacao'])  # AAAAMMDDHHMMSS, horário de Brasília
        processo.data_ajuizamento = processo.data_autuacao or processo.data_ajuizamento
    if not processo.orgao_julgador:
        processo.orgao_julgador = params.get('orgaoJulgador', '')
    # Descrição do assunto principal (o MNI só traz o código).
    if params.get('desAssunto'):
        principal = numero(params.get('assuntoPrincipal', ''), int)
        alvo = next((a for a in processo.assunto_lista
                     if principal is not None and a.codigo_nacional == principal and not a.descricao), None)
        if alvo is not None:
            alvo.descricao = params['desAssunto']
        elif params['desAssunto'] not in processo.assuntos:
            processo.assunto_lista.insert(0, Assunto(principal=True, descricao=params['desAssunto']))
        processo.assuntos = [a.rotulo for a in processo.assunto_lista]
    for polo in processo.polos:
        polo.descricao = params.get(f'desTipoParte{polo.codigo}', '')
