"""Sincronização dos processos com o tribunal (judicial/docs/0001-sincronizacao-dos-processos.md).

Os dados do processo se dividem em três conjuntos, cada um com um hash no consultarAlteracao:
cabeçalho (com as partes), movimentos e documentos.

- Primeira sincronização (ou processo sem hashes): consultarProcesso completo; 5 s depois, em
  segundo plano, um consultarAlteracao só para capturar os hashes (tarefa judicial.capturar_hashes).
  Assim, as duas requisições não saem em sequência na mesma tela.
- Processo já gravado: ao ser acessado, um consultarAlteracao. Os hashes recebidos são comparados
  com os gravados, e só os conjuntos que mudaram são pedidos de novo, com true apenas nos campos
  incluir* correspondentes.

REGRA: a gravação substitui somente os conjuntos pedidos ao tribunal. Um conjunto não pedido nunca é
tocado, mesmo ausente da resposta. Cada hash é gravado na mesma transação do seu conjunto.

A tela sempre é montada a partir do banco (carregar), com os mesmos dataclasses da consulta.
"""

import logging
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from . import mni
from . import models_processos as m
from .mni import CABECALHO, DOCUMENTOS, MOVIMENTOS, TODOS_OS_CONJUNTOS

logger = logging.getLogger('judicial.sincronizacao')

ESPERA_CAPTURA = 5  # segundos entre a primeira sincronização e o consultarAlteracao que captura os hashes
CAMPO_HASH = {CABECALHO: 'hash_cabecalho', MOVIMENTOS: 'hash_movimentos', DOCUMENTOS: 'hash_documentos'}
CAMPO_SINCRONIZADO = {
    CABECALHO: 'cabecalho_sincronizado_em', MOVIMENTOS: 'movimentos_sincronizados_em',
    DOCUMENTOS: 'documentos_sincronizados_em',
}


@dataclass
class Acesso:
    """O que a tela do processo exibe: o resultado (montado do banco quando possível) e um aviso opcional."""
    resultado: mni.ResultadoProcesso
    aviso: str = ''
    registro: m.Processo | None = None
    conjuntos_atualizados: frozenset = frozenset()


# --- fluxo do acesso ----------------------------------------------------------------------------

def acessar(usuario, ambiente, login, senha_hash, numero) -> Acesso:
    """Processo pronto para exibir, consultando o tribunal só no necessário (ver o docstring do módulo)."""
    registro = m.Processo.objects.filter(usuario=usuario, ambiente=ambiente, numero=numero).first()
    if registro is None or not all(registro.hashes.values()):
        return _sincronizar_completo(usuario, ambiente, login, senha_hash, numero, registro)

    try:
        alteracao = mni.consultar_alteracao(ambiente, login, senha_hash, numero)
    except mni.ErroMNI as exc:
        return _local(registro, aviso=f'Não foi possível verificar atualizações no tribunal: {exc}')
    if mni.falha_de_autenticacao(alteracao):
        return Acesso(resultado=mni.ResultadoProcesso(sucesso=False, mensagens=alteracao.mensagens))
    if not alteracao.sucesso or not alteracao.hashes:
        # Ex.: no eproc, processo sem procurador ativo faz o consultarAlteracao falhar. A consulta completa
        # decide o acesso; o processo passa a ser sincronizado sempre por ela.
        logger.warning('consultarAlteracao sem hashes (processo #%s): %s', registro.pk, ' '.join(alteracao.mensagens))
        return _sincronizar_completo(usuario, ambiente, login, senha_hash, numero, registro, capturar=False)

    mudaram = frozenset(c for c in TODOS_OS_CONJUNTOS if alteracao.hashes.get(c) != registro.hashes[c])
    if not mudaram:
        m.Processo.objects.filter(pk=registro.pk).update(verificado_em=timezone.now())
        return _local(registro)

    try:
        resultado = mni.consultar_processo(ambiente, login, senha_hash, numero, conjuntos=mudaram)
    except mni.ErroMNI as exc:
        return _local(registro, aviso=f'O processo tem atualizações, mas não foi possível obtê-las: {exc}')
    if not resultado.sucesso or resultado.processo is None:
        return Acesso(resultado=resultado)  # recusa, sem acesso etc.: nada guardado é alterado
    if CABECALHO in resultado.conjuntos:
        mni.descrever_competencia(ambiente, resultado.processo)
    registro = gravar(usuario, ambiente, numero, resultado, alteracao=alteracao)
    return _local(registro, conjuntos_atualizados=resultado.conjuntos)


def _sincronizar_completo(usuario, ambiente, login, senha_hash, numero, registro, capturar=True) -> Acesso:
    try:
        resultado = mni.consultar_processo(ambiente, login, senha_hash, numero)
    except mni.ErroMNI as exc:
        if registro is None or registro.cabecalho_sincronizado_em is None:
            raise  # nada guardado para mostrar (no máximo o registro leve de um aviso): o erro vai para a tela
        return _local(registro, aviso=f'Não foi possível atualizar o processo: {exc}')
    if not resultado.sucesso or resultado.processo is None:
        return Acesso(resultado=resultado)
    if not resultado.processo.numero:
        resultado.processo.numero = numero
    mni.descrever_competencia(ambiente, resultado.processo)
    try:
        registro = gravar(usuario, ambiente, numero, resultado)
    except Exception:  # a falha ao gravar não pode deixar o usuário sem o processo
        logger.exception('Falha ao gravar o processo %s (ambiente %s)', numero, ambiente.pk)
        return Acesso(resultado=resultado)
    if capturar:
        agendar_captura(registro, login, senha_hash)
    return _local(registro, conjuntos_atualizados=resultado.conjuntos)


def _local(registro, aviso='', conjuntos_atualizados=frozenset()) -> Acesso:
    registro.refresh_from_db()
    resultado = mni.ResultadoProcesso(
        sucesso=True, processo=carregar(registro),
        # Documentos nunca gravados com movimentos gravados: o processo é grande demais para a lista deles.
        documentos_omitidos=registro.documentos_sincronizados_em is None and registro.movimentos_sincronizados_em is not None,
    )
    if aviso:
        quando = timezone.localtime(_ultima_sincronizacao(registro)).strftime('%d/%m/%Y %H:%M')
        aviso = f'{aviso} Exibindo os dados guardados em {quando}.'
    return Acesso(resultado=resultado, aviso=aviso, registro=registro, conjuntos_atualizados=conjuntos_atualizados)


def _ultima_sincronizacao(registro):
    datas = [getattr(registro, campo) for campo in CAMPO_SINCRONIZADO.values()]
    return max((d for d in datas if d is not None), default=registro.criado_em)


# --- entrada pelos avisos pendentes ----------------------------------------------------------------

def registrar_do_aviso(usuario, ambiente, p) -> m.Processo | None:
    """Registro leve do processo de um aviso, sem nenhuma requisição ao tribunal.

    Grava só o que o aviso traz (número, classe, órgão julgador, rito, situação, autuação). Não marca
    nenhum conjunto como sincronizado nem grava hashes: o primeiro acesso ao processo faz a
    sincronização completa (ver acessar). Processo já sincronizado não é alterado: os dados dele
    são mais completos que os do aviso.
    """
    numero = re.sub(r'\D', '', p.numero or '')
    if len(numero) != 20:
        return None
    with transaction.atomic():
        registro, _ = m.Processo.objects.get_or_create(usuario=usuario, ambiente=ambiente, numero=numero)
        if registro.cabecalho_sincronizado_em is not None:
            return registro
        campos = {
            'classe_codigo': p.classe[:20], 'classe_descricao': p.classe_descricao[:255],
            'competencia': p.competencia[:20], 'codigo_localidade': p.codigo_localidade[:20],
            'orgao_julgador': _orgao(ambiente, p.orgao), 'orgao_julgador_nome': p.orgao_julgador[:255],
            'situacao': p.situacao[:100], 'rito': p.rito[:100], 'data_autuacao': p.data_autuacao,
            'nivel_sigilo': p.nivel_sigilo if p.nivel_sigilo is not None and 0 <= p.nivel_sigilo <= 5 else None,
        }
        for campo, valor in campos.items():
            if valor not in (None, ''):  # um aviso com menos dados não apaga o que outro aviso trouxe
                setattr(registro, campo, valor)
        registro.save()
    return registro


# --- captura dos hashes depois da primeira sincronização --------------------------------------------
# O worker não tem a sessão: login e hash da senha vão para o cache sem persistência (como em
# ingestao/acesso.py), nunca para a mensagem da fila, que é persistida em disco.

def _chave_captura(processo_id):
    return f'mni:alteracao:{processo_id}'


def agendar_captura(registro, login, senha_hash):
    from .tasks import capturar_hashes

    cache.set(_chave_captura(registro.pk), (login, senha_hash), min(settings.MNI_SENHA_TTL, 10 * 60))
    processo_id = registro.pk
    transaction.on_commit(lambda: capturar_hashes.apply_async((processo_id,), countdown=ESPERA_CAPTURA))


def acesso_da_captura(processo_id):
    """(login, hash da senha) guardados para a captura; a chave é apagada ao ser lida."""
    chave = _chave_captura(processo_id)
    acesso = cache.get(chave)
    cache.delete(chave)
    return acesso


def gravar_hashes(registro, alteracao):
    """Hashes capturados depois da primeira sincronização: só dos conjuntos já gravados."""
    campos = {'verificado_em': timezone.now(), 'algoritmo_hash': alteracao.algoritmo}
    for conjunto, valor in alteracao.hashes.items():
        if getattr(registro, CAMPO_SINCRONIZADO[conjunto]) is not None:
            campos[CAMPO_HASH[conjunto]] = valor
    m.Processo.objects.filter(pk=registro.pk).update(**campos)


# --- gravação ---------------------------------------------------------------------------------------

def gravar(usuario, ambiente, numero, resultado, alteracao=None) -> m.Processo:
    """Grava os conjuntos pedidos ao tribunal (resultado.conjuntos) e, se houver, os hashes deles.

    Sem alteracao (primeira sincronização), os hashes desses conjuntos ficam vazios até a captura.
    """
    p = resultado.processo
    conjuntos = resultado.conjuntos
    agora = timezone.now()
    with transaction.atomic():
        registro, criado = m.Processo.objects.get_or_create(usuario=usuario, ambiente=ambiente, numero=numero)
        registro = m.Processo.objects.select_for_update().get(pk=registro.pk)  # duas abas não gravam juntas
        if criado:  # avisos recebidos antes de o processo existir passam a apontar para ele
            from .models import AvisoPendente

            AvisoPendente.objects.filter(usuario=usuario, ambiente=ambiente, numero_processo=numero,
                                         processo__isnull=True).update(processo=registro)
        registro.versao_mni = resultado.versao_mni or registro.versao_mni
        if CABECALHO in conjuntos:
            _gravar_cabecalho(registro, ambiente, p)
        if MOVIMENTOS in conjuntos:
            _gravar_movimentos(registro, p)
        if DOCUMENTOS in conjuntos:
            _gravar_documentos(registro, p)
        for conjunto in conjuntos:
            setattr(registro, CAMPO_SINCRONIZADO[conjunto], agora)
            setattr(registro, CAMPO_HASH[conjunto], (alteracao.hashes.get(conjunto, '') if alteracao else ''))
        if alteracao is not None:
            registro.algoritmo_hash = alteracao.algoritmo or registro.algoritmo_hash
            registro.verificado_em = agora
        registro.save()
    return registro


def _decimal(valor):
    if valor is None:
        return None
    try:
        return Decimal(str(valor)).quantize(Decimal('0.01'))
    except InvalidOperation:
        return None


def _orgao(ambiente, orgao):
    if orgao is None or not orgao.codigo:
        return None
    colegiado = _orgao(ambiente, orgao.colegiado)
    registro, _ = m.OrgaoJulgador.objects.update_or_create(
        ambiente=ambiente, codigo=orgao.codigo[:50],
        defaults={'nome': orgao.nome[:255], 'instancia': orgao.instancia[:4],
                  'codigo_localidade': orgao.codigo_localidade[:20],
                  'codigo_municipio_ibge': orgao.codigo_municipio_ibge[:7], 'colegiado': colegiado},
    )
    return registro


def _gravar_cabecalho(registro, ambiente, p):
    registro.classe_codigo = p.classe[:20]
    registro.classe_descricao = p.classe_descricao[:255]
    registro.competencia = p.competencia[:20]
    registro.competencia_descricao = p.competencia_descricao[:255]
    registro.codigo_localidade = p.codigo_localidade[:20]
    registro.orgao_julgador = _orgao(ambiente, p.orgao)
    registro.orgao_julgador_nome = p.orgao_julgador[:255]
    registro.nivel_sigilo = p.nivel_sigilo if p.nivel_sigilo is not None and 0 <= p.nivel_sigilo <= 5 else None
    registro.data_ajuizamento = p.data_ajuizamento_mni or (p.data_ajuizamento if p.data_autuacao is None else None)
    registro.data_autuacao = p.data_autuacao
    registro.valor_causa = _decimal(p.valor_causa)
    registro.intervencao_mp = p.intervencao_mp
    registro.processo_fisico = p.processo_fisico
    registro.pedido_liminar_pendente = p.pedido_liminar_pendente
    registro.tamanho_bytes = p.tamanho_bytes
    registro.situacao = p.situacao[:100]
    registro.rito = p.rito[:100]
    registro.prioridades = p.prioridades
    registro.prioridades_tribunal = p.prioridades_tribunal
    registro.outros_numeros = p.outros_numeros
    registro.magistrados_atuantes = p.magistrados
    registro.xml_cabecalho = p.xml_cabecalho

    # Substitui tudo o que pende do cabeçalho (o MNI não dá identificador estável a partes e pessoas).
    m.Polo.objects.filter(processo=registro).delete()  # partes, representações
    m.Pessoa.objects.filter(processo=registro).delete()  # documentos, relacionamentos, endereços
    m.Representante.objects.filter(processo=registro).delete()
    for modelo in (m.ProcessoAssunto, m.ProcessoParametro, m.ProcessoVinculado, m.ProcessoDeslocamento):
        modelo.objects.filter(processo=registro).delete()

    m.ProcessoAssunto.objects.bulk_create([
        m.ProcessoAssunto(processo=registro, ordem=i, principal=a.principal, codigo_nacional=a.codigo_nacional,
                          codigo_local=a.codigo_local, codigo_pai_nacional=a.codigo_pai_nacional,
                          codigo_local_pai=a.codigo_local_pai, descricao=a.descricao[:500])
        for i, a in enumerate(p.assunto_lista)
    ])
    Escopo = m.ProcessoParametro.Escopo
    parametros = [(Escopo.CABECALHO, n, v) for n, v in p.parametros] + [(Escopo.SIMPLES, n, v) for n, v in p.parametros_simples]
    m.ProcessoParametro.objects.bulk_create([
        m.ProcessoParametro(processo=registro, ordem=i, escopo=escopo, nome=nome[:100], valor=valor or '')
        for i, (escopo, nome, valor) in enumerate(parametros)
    ])
    vistos = set()
    m.ProcessoVinculado.objects.bulk_create([
        m.ProcessoVinculado(processo=registro, ordem=i, numero=numero[:20], vinculo=vinculo[:2])
        for i, (numero, vinculo) in enumerate(p.vinculados)
        if numero and (numero, vinculo) not in vistos and not vistos.add((numero, vinculo))
    ])
    m.ProcessoDeslocamento.objects.bulk_create([
        m.ProcessoDeslocamento(processo=registro, ordem=i, justica=d.justica, tribunal=d.tribunal[:2],
                               unidade=d.unidade[:4], recebido_em=d.recebido_em, numero=d.numero[:20],
                               numero_interno=d.numero_interno[:100], classe_codigo=d.classe)
        for i, d in enumerate(p.deslocamentos)
    ])

    representantes = {}  # chave -> registro: o mesmo advogado em várias partes é um só
    polos = {}  # código -> registro: dois <polo> com o mesmo código viram um só
    for polo in p.polos:
        if polo.codigo not in polos:
            polos[polo.codigo] = m.Polo.objects.create(
                processo=registro, ordem=len(polos), codigo=polo.codigo[:2], descricao=polo.descricao[:100],
            )
        registro_polo = polos[polo.codigo]
        if polo.descricao and not registro_polo.descricao:
            registro_polo.descricao = polo.descricao[:100]
            registro_polo.save(update_fields=['descricao'])
        inicio = registro_polo.partes.count()
        for i, parte in enumerate(polo.partes, start=inicio):
            _gravar_parte(registro, registro_polo, parte, i, representantes)


def _gravar_parte(registro, polo, parte, ordem, representantes, principal=None):
    pessoa = _gravar_pessoa(registro, parte.pessoa) if parte.pessoa is not None else None
    # Sem pessoa nem interesse público (resposta fora do XSD): guarda o nome exibido, para a <choice> valer.
    interesse = parte.interesse_publico or ('' if pessoa else parte.nome or '—')
    registro_parte = m.Parte.objects.create(
        polo=polo, ordem=ordem, pessoa=pessoa, interesse_publico=interesse[:500], parte_principal=principal,
        relacionamento_processual=parte.relacionamento_processual[:2], situacao=parte.situacao[:20],
        assistencia_judiciaria=parte.assistencia_judiciaria, intimacao_pendente=parte.intimacao_pendente,
        complementos=parte.complementos,
    )
    for i, rep in enumerate(parte.representantes):
        chave = rep.chave
        if chave not in representantes:
            representantes[chave] = m.Representante.objects.create(
                processo=registro, tipo=rep.tipo[:1], nome=rep.nome[:500], inscricao_oab=rep.inscricao[:20],
                documento_principal=rep.documento[:20], chave=chave,
            )
            _gravar_enderecos(rep.enderecos, representante=representantes[chave])
        m.Representacao.objects.get_or_create(
            parte=registro_parte, representante=representantes[chave],
            defaults={'intimacao': rep.intimacao, 'ordem': i},
        )
    for i, relacionada in enumerate(parte.relacionadas):
        _gravar_parte(registro, polo, relacionada, i, representantes, principal=registro_parte)


def _gravar_pessoa(registro, pessoa, profundidade=0):
    vinculada = None
    if pessoa.vinculada is not None and profundidade < 3:  # pessoaVinculada é recursiva no XSD
        vinculada = _gravar_pessoa(registro, pessoa.vinculada, profundidade + 1)
    registro_pessoa = m.Pessoa.objects.create(
        processo=registro, nome=pessoa.nome[:500], qualificacao=pessoa.qualificacao[:3],
        documento_principal=pessoa.documento_principal[:20],
        justificativa_sem_documento=pessoa.justificativa_sem_documento[:500], sexo=pessoa.sexo[:1],
        data_nascimento=pessoa.data_nascimento, data_obito=pessoa.data_obito,
        nome_genitor=pessoa.nome_genitor[:500], nome_genitora=pessoa.nome_genitora[:500],
        nacionalidade=pessoa.nacionalidade[:2], cidade_natural=pessoa.cidade_natural[:255],
        uf_natural=pessoa.uf_natural[:2], ibge_natural=pessoa.ibge_natural[:7],
        escolaridade=pessoa.escolaridade, outros_nomes=pessoa.outros_nomes, pessoa_vinculada=vinculada,
    )
    vistos = set()
    m.PessoaDocumento.objects.bulk_create([
        m.PessoaDocumento(pessoa=registro_pessoa, tipo=d.tipo[:10], codigo=d.codigo[:50], emissor=d.emissor[:100],
                          nome=d.nome[:500])
        for d in pessoa.documentos
        if (d.tipo, d.codigo) not in vistos and not vistos.add((d.tipo, d.codigo))
    ])
    _gravar_enderecos(pessoa.enderecos, pessoa=registro_pessoa)
    if profundidade < 3:
        for modalidade, relacionada in pessoa.relacionadas:
            m.PessoaRelacionamento.objects.create(
                pessoa=registro_pessoa, relacionada=_gravar_pessoa(registro, relacionada, profundidade + 1),
                modalidade=modalidade[:2],
            )
    return registro_pessoa


def _gravar_enderecos(enderecos, **dono):
    m.Endereco.objects.bulk_create([
        m.Endereco(ordem=i, cep=e.cep[:8], logradouro=e.logradouro[:500], numero=e.numero[:50],
                   complemento=e.complemento[:500], bairro=e.bairro[:255], cidade=e.cidade[:255], uf=e.uf[:2],
                   codigo_ibge=e.codigo_ibge[:7], pais=e.pais[:2], **dono)
        for i, e in enumerate(enderecos)
    ])


def _gravar_movimentos(registro, p):
    m.Movimento.objects.filter(processo=registro).delete()
    vistos = set()
    novos = []
    # Em ordem cronológica (como os eventos são numerados), para a ordem gravada ser estável.
    for mov in sorted(p.movimentos, key=lambda mv: mni.comum.ordem_data(mv.data_hora)):
        if mov.id and mov.id in vistos:
            continue
        vistos.add(mov.id)
        novos.append(m.Movimento(
            processo=registro, ordem=len(novos), id_movimento=mov.id[:50], data_hora=mov.data_hora,
            nivel_sigilo=mov.nivel_sigilo, codigo_nacional=mov.codigo_nacional, codigo_local=mov.codigo_local,
            codigo_pai_nacional=mov.codigo_pai_nacional, descricao=mov.descricao[:500],
            complementos=mov.complementos, ids_documentos=mov.ids_documentos,
        ))
    m.Movimento.objects.bulk_create(novos)


def _gravar_documentos(registro, p):
    m.DocumentoProcesso.objects.filter(processo=registro).delete()
    vistos = set()
    ordem = 0

    def gravar_doc(doc, principal=None):
        nonlocal ordem
        if not doc.id or doc.id in vistos:
            return
        vistos.add(doc.id)
        registro_doc = m.DocumentoProcesso.objects.create(
            processo=registro, ordem=ordem, id_documento=doc.id[:100], principal=principal,
            id_movimento=doc.id_movimento[:50], tipo_codigo=doc.tipo_codigo, tipo_local=doc.tipo_local[:20],
            descricao=doc.descricao[:500], rotulo=doc.rotulo[:50], data_hora=doc.data_hora,
            nivel_sigilo=doc.nivel_sigilo, mimetype=doc.mimetype[:100], encoding=doc.encoding[:30],
            tamanho=doc.tamanho, hash=doc.hash[:128], algoritmo_hash=doc.algoritmo_hash[:10],
            parametros=[list(par) for par in doc.parametros],
        )
        ordem += 1
        for vinculado in doc.vinculados:
            gravar_doc(vinculado, principal=registro_doc)

    for doc in p.documentos:
        gravar_doc(doc)


# --- leitura (banco → dataclasses da tela) ----------------------------------------------------------

def carregar(registro) -> mni.Processo:
    """O processo guardado, nos mesmos dataclasses que a consulta ao tribunal produz."""
    orgao = registro.orgao_julgador
    p = mni.Processo(
        numero=registro.numero, classe=registro.classe_codigo, competencia=registro.competencia,
        competencia_descricao=registro.competencia_descricao, codigo_localidade=registro.codigo_localidade,
        classe_descricao=registro.classe_descricao, situacao=registro.situacao,
        prioridades_tribunal=list(registro.prioridades_tribunal), orgao_julgador=registro.orgao_julgador_nome,
        data_ajuizamento=registro.data_autuacao or registro.data_ajuizamento,
        valor_causa=float(registro.valor_causa) if registro.valor_causa is not None else None,
        nivel_sigilo=registro.nivel_sigilo, outros_numeros=list(registro.outros_numeros),
        prioridades=list(registro.prioridades),
        orgao=_orgao_dataclass(orgao), data_ajuizamento_mni=registro.data_ajuizamento,
        data_autuacao=registro.data_autuacao, rito=registro.rito, intervencao_mp=registro.intervencao_mp,
        processo_fisico=registro.processo_fisico, pedido_liminar_pendente=registro.pedido_liminar_pendente,
        tamanho_bytes=registro.tamanho_bytes, magistrados=list(registro.magistrados_atuantes),
        xml_cabecalho=registro.xml_cabecalho,
    )
    p.assunto_lista = [
        mni.Assunto(principal=a.principal, codigo_nacional=a.codigo_nacional, codigo_local=a.codigo_local,
                    codigo_pai_nacional=a.codigo_pai_nacional, codigo_local_pai=a.codigo_local_pai, descricao=a.descricao)
        for a in registro.assuntos.all()
    ]
    p.assuntos = [a.rotulo for a in p.assunto_lista]
    Escopo = m.ProcessoParametro.Escopo
    for par in registro.parametros.all():
        (p.parametros if par.escopo == Escopo.CABECALHO else p.parametros_simples).append((par.nome, par.valor))
    p.vinculados = [(v.numero, v.vinculo) for v in registro.vinculados.all()]
    p.deslocamentos = [
        mni.Deslocamento(justica=d.justica, tribunal=d.tribunal, unidade=d.unidade, recebido_em=d.recebido_em,
                         numero=d.numero, numero_interno=d.numero_interno, classe=d.classe_codigo)
        for d in registro.deslocamentos.all()
    ]
    p.polos = _carregar_polos(registro)
    p.movimentos = [
        mni.Movimento(data_hora=mv.data_hora, descricao=mv.descricao, complementos=list(mv.complementos),
                      id=mv.id_movimento, ids_documentos=list(mv.ids_documentos), nivel_sigilo=mv.nivel_sigilo,
                      codigo_nacional=mv.codigo_nacional, codigo_local=mv.codigo_local,
                      codigo_pai_nacional=mv.codigo_pai_nacional)
        for mv in registro.movimentos.all()
    ]
    mni.organizar_processo(p, _carregar_documentos(registro))
    return p


def _orgao_dataclass(orgao, profundidade=0):
    if orgao is None:
        return None
    colegiado = orgao.colegiado if profundidade < 3 else None
    return mni.OrgaoJulgador(
        codigo=orgao.codigo, nome=orgao.nome, instancia=orgao.instancia, codigo_localidade=orgao.codigo_localidade,
        codigo_municipio_ibge=orgao.codigo_municipio_ibge, colegiado=_orgao_dataclass(colegiado, profundidade + 1),
    )


def _carregar_polos(registro):
    pessoas = {pe.pk: pe for pe in m.Pessoa.objects.filter(processo=registro)}
    documentos, enderecos_pessoa, enderecos_rep, relacionamentos = {}, {}, {}, {}
    for d in m.PessoaDocumento.objects.filter(pessoa__processo=registro).order_by('pk'):
        documentos.setdefault(d.pessoa_id, []).append(mni.DocumentoIdentificacao(d.tipo, d.codigo, d.emissor, d.nome))
    for e in m.Endereco.objects.filter(pessoa__processo=registro) | m.Endereco.objects.filter(representante__processo=registro):
        endereco = mni.Endereco(cep=e.cep, logradouro=e.logradouro, numero=e.numero, complemento=e.complemento,
                                bairro=e.bairro, cidade=e.cidade, uf=e.uf, codigo_ibge=e.codigo_ibge, pais=e.pais)
        if e.pessoa_id:
            enderecos_pessoa.setdefault(e.pessoa_id, []).append(endereco)
        else:
            enderecos_rep.setdefault(e.representante_id, []).append(endereco)
    for r in m.PessoaRelacionamento.objects.filter(pessoa__processo=registro).order_by('pk'):
        relacionamentos.setdefault(r.pessoa_id, []).append((r.modalidade, r.relacionada_id))

    def pessoa(pk, profundidade=0):
        pe = pessoas.get(pk)
        if pe is None:
            return None
        return mni.Pessoa(
            nome=pe.nome, qualificacao=pe.qualificacao, documento_principal=pe.documento_principal,
            justificativa_sem_documento=pe.justificativa_sem_documento, sexo=pe.sexo,
            data_nascimento=pe.data_nascimento, data_obito=pe.data_obito, nome_genitor=pe.nome_genitor,
            nome_genitora=pe.nome_genitora, nacionalidade=pe.nacionalidade, cidade_natural=pe.cidade_natural,
            uf_natural=pe.uf_natural, ibge_natural=pe.ibge_natural, escolaridade=pe.escolaridade,
            outros_nomes=list(pe.outros_nomes), documentos=documentos.get(pk, []), enderecos=enderecos_pessoa.get(pk, []),
            relacionadas=[(mod, pessoa(rel, profundidade + 1)) for mod, rel in relacionamentos.get(pk, [])
                          if profundidade < 3 and rel in pessoas],
            vinculada=pessoa(pe.pessoa_vinculada_id, profundidade + 1) if profundidade < 3 else None,
        )

    representacoes = {}
    for rp in m.Representacao.objects.filter(parte__polo__processo=registro).select_related('representante').order_by('ordem', 'pk'):
        rep = rp.representante
        representacoes.setdefault(rp.parte_id, []).append(mni.Representante(
            nome=rep.nome, inscricao=rep.inscricao_oab, tipo=rep.tipo, documento=rep.documento_principal,
            intimacao=rp.intimacao, enderecos=enderecos_rep.get(rep.pk, []),
        ))

    partes_por_polo, relacionadas = {}, {}
    for pt in m.Parte.objects.filter(polo__processo=registro).order_by('ordem', 'pk'):
        (relacionadas.setdefault(pt.parte_principal_id, []) if pt.parte_principal_id
         else partes_por_polo.setdefault(pt.polo_id, [])).append(pt)

    def parte(pt):
        pe = pessoa(pt.pessoa_id)
        if pe is not None:
            nome = pe.nome or '—'
        else:
            nome = 'Interesse público' if pt.interesse_publico.lower() == 'true' else (pt.interesse_publico or '—')
        return mni.Parte(
            nome=nome, documento=pe.documento_principal if pe else '', tipo_pessoa=pe.qualificacao if pe else '',
            representantes=representacoes.get(pt.pk, []), pessoa=pe,
            interesse_publico='' if pe else pt.interesse_publico, situacao=pt.situacao,
            assistencia_judiciaria=pt.assistencia_judiciaria, intimacao_pendente=pt.intimacao_pendente,
            relacionamento_processual=pt.relacionamento_processual, complementos=list(pt.complementos),
            relacionadas=[parte(r) for r in relacionadas.get(pt.pk, [])],
        )

    return [
        mni.Polo(codigo=polo.codigo, descricao=polo.descricao, partes=[parte(pt) for pt in partes_por_polo.get(polo.pk, [])])
        for polo in registro.polos.all()
    ]


def _carregar_documentos(registro):
    """Documentos de cima (com os vinculados dentro), na ordem recebida do tribunal."""
    por_pk, de_cima = {}, []
    for d in registro.documentos.all():
        doc = mni.Documento(
            id=d.id_documento, descricao=d.descricao, rotulo=d.rotulo, data_hora=d.data_hora,
            id_movimento=d.id_movimento, nivel_sigilo=d.nivel_sigilo, mimetype=d.mimetype, tamanho=d.tamanho,
            tipo_local=d.tipo_local, tipo_codigo=d.tipo_codigo, encoding=d.encoding, hash=d.hash,
            algoritmo_hash=d.algoritmo_hash, parametros=[tuple(par) for par in d.parametros],
        )
        por_pk[d.pk] = doc
        if d.principal_id and d.principal_id in por_pk:
            por_pk[d.principal_id].vinculados.append(doc)
        else:
            de_cima.append(doc)
    return de_cima
