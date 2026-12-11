"""Único ponto do módulo que lê `judicial` e `ingestao` (planos/sintese.md, S1.1; teste de arquitetura).

Devolve dataclasses próprios, com o mínimo que a síntese usa:
- das partes, só o nome e o polo (nada de documentos, endereços ou filiação: regra R13/S3.4 do plano);
- os movimentos e documentos na ordem do processo, pela mesma regra das telas
  (judicial.sincronizacao.carregar → organizar_processo; judicial/docs/0007);
- para cada documento da última ingestão concluída, a melhor ocorrência ingerida pelo próprio usuário
  (ingestao/docs/0009; sintese/docs/0018);
- as intimações pendentes do próprio usuário no processo, ligadas ao polo da parte destinatária; o número do
  documento do destinatário serve só para a ligação e não sai daqui (planos/olhadinha.md, seção 4).

A única escrita é a dos processos fictícios da avaliação (gravar_processo_sintetico, S11).

Tudo é filtrado pelo dono: processo ou arquivo de outro usuário levam a `NaoEncontrado`.
"""

import hashlib
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime

from django.db.models import Avg, Count, Q

from ingestao.models import ArquivoIngerido, LoteIngestao, PaginaExtraida
from judicial import mni, selecao_documentos, sincronizacao
from judicial.mni.comum import POLOS, conferir_numeracao, formatar_numero_processo
from judicial.models import (Ambiente, AvisoPendente, ConsultaAvisos, Endereco, Parte, Pessoa, PessoaDocumento, Processo,
                             Representacao)


# Situações das páginas sem texto aproveitável e o método do texto do próprio arquivo (ingestao/extracao.py).
PAGINAS_SEM_TEXTO = (PaginaExtraida.Situacao.SEM_TEXTO, PaginaExtraida.Situacao.TEXTO_RUIM,
                     PaginaExtraida.Situacao.ILEGIVEL)
METODO_NATIVO = PaginaExtraida.Metodo.NATIVO


class NaoEncontrado(Exception):
    """Processo ou arquivo inexistente ou de outro usuário."""


# Polo sem código (o MNI 2.2.2 o deixa opcional) e polo de código desconhecido sem descrição do tribunal.
SEM_CODIGO = 'OUTROS'
OUTROS_PARTICIPANTES = 'Outros participantes'
# Intimação ao Ministério Público que não está entre as partes (fiscal da lei, inquéritos): ligada ao polo fixo
# "ministerio_publico" pelo nome do destinatário (sintese/docs/0036). O MP que é parte liga antes, pelas partes.
MINISTERIO_PUBLICO = 'ministerio_publico'
NOMES_DO_MINISTERIO_PUBLICO = ('MINISTERIO PUBLICO',)


@dataclass(frozen=True)
class ParteDoProcesso:
    nome: str
    polo: str  # código do MNI (AT, PA, TC...), como o tribunal manda; SEM_CODIGO se vier vazio
    polo_descricao: str  # o nome dado pelo tribunal (AUTOR, RÉU...); sem ele, o do MNI (Polo ativo, Terceiro...)


@dataclass(frozen=True)
class DadosBasicos:
    numero: str
    numero_formatado: str
    classe: str
    classe_codigo: int | None  # código da classe na TPU (as fases da S6 partem dele)
    orgao_julgador: str
    nivel_sigilo: int | None
    partes: tuple[ParteDoProcesso, ...]


@dataclass(frozen=True)
class Ocorrencia:
    """O arquivo ingerido que a síntese usa para um documento: o mais recente com texto do usuário."""
    arquivo_id: int
    lote_id: int
    situacao: str  # ArquivoIngerido.Situacao (pronto, parcial, sem_texto)
    sha256: str
    evento: int | None  # como gravados no arquivo na ingestão (lotes antigos: numeração da época)
    sequencia: int | None


@dataclass(frozen=True)
class Pagina:
    numero: int
    situacao: str
    texto: str
    qualidade: float | None
    confianca: float | None
    metodo: str


@dataclass(frozen=True)
class DocumentoDoProcesso:
    id_documento: str
    id_principal: str  # id do documento principal, para os vinculados; vazio nos demais
    id_movimento: str
    evento: int | None  # numeração atual (judicial/docs/0007)
    sequencia: int | None
    rotulo: str
    descricao: str
    tipo_codigo: int | None
    tipo_local: str
    data_hora: datetime | None
    nivel_sigilo: int | None
    mimetype: str
    hash: str
    algoritmo_hash: str
    ocorrencia: Ocorrencia | None  # None: não ingerido (só metadados)


@dataclass(frozen=True)
class MovimentoDoProcesso:
    numero: int
    id_movimento: str
    data_hora: datetime | None
    descricao: str
    complementos: tuple[str, ...]
    codigo_nacional: int | None
    codigo_local: int | None
    codigo_pai_nacional: int | None  # no eproc TJTO o código da TPU vem só aqui (o nacional vem vazio)
    nivel_sigilo: int | None
    ids_documentos: tuple[str, ...]  # documentos juntados ou citados no evento


@dataclass(frozen=True)
class Fonte:
    processo_id: int
    dados: DadosBasicos
    movimentos: tuple[MovimentoDoProcesso, ...]  # do mais antigo ao mais recente
    documentos: tuple[DocumentoDoProcesso, ...]  # na ordem do processo (evento, sequência)
    numeracao_oficial: bool
    vinculados: tuple[tuple[str, str], ...] = field(default=())  # (número, código do vínculo no MNI)
    alertas_numeracao: tuple[tuple[str, str], ...] = field(default=())

    def documento(self, id_documento):
        return next((d for d in self.documentos if d.id_documento == id_documento), None)


@dataclass(frozen=True)
class DadosSensiveis:
    """O que o processo guarda e nunca vai ao provedor (minimização, planos/sintese.md S3.4)."""
    documentos: frozenset[str]  # códigos de CPF, CNPJ, RG etc. das pessoas
    filiacao: frozenset[str]  # nomes do pai e da mãe (exceto os que também são partes)
    enderecos: frozenset[str]  # logradouros e complementos
    ceps: frozenset[str]


def dados_sensiveis(usuario, processo_id):
    registro = processo_do_usuario(usuario, processo_id)
    pessoas = Pessoa.objects.filter(processo=registro)
    partes = {n.strip().upper() for n in Parte.objects.filter(polo__processo=registro, pessoa__isnull=False)
              .values_list('pessoa__nome', flat=True) if n}
    documentos = {p.documento_principal for p in pessoas if p.documento_principal}
    documentos |= set(PessoaDocumento.objects.filter(pessoa__processo=registro).values_list('codigo', flat=True))
    filiacao = {n for p in pessoas for n in (p.nome_genitor, p.nome_genitora) if n and n.strip().upper() not in partes}
    enderecos = Endereco.objects.filter(pessoa__processo=registro) | Endereco.objects.filter(representante__processo=registro)
    return DadosSensiveis(
        documentos=frozenset(d for d in documentos if d),
        filiacao=frozenset(filiacao),
        enderecos=frozenset(t for e in enderecos for t in (e.logradouro, e.complemento) if t),
        ceps=frozenset(e.cep for e in enderecos if e.cep),
    )


def processo_do_usuario(usuario, processo_id):
    try:
        return Processo.objects.select_related('ambiente').get(pk=processo_id, usuario=usuario)
    except Processo.DoesNotExist:
        raise NaoEncontrado from None


def sugerir_atualizacao(usuario, processo_id, ids, desde_evento, citados=()):
    """Sugere, para a próxima abertura da tela do processo, a seleção da atualização da síntese (S10.1,
    sintese/docs/0033; judicial/docs/0019): os documentos `ids`, que continuam, os `citados` por peças lidas e
    ainda não ingeridos (sintese/docs/0040) e os dos eventos depois do `desde_evento`."""
    processo = processo_do_usuario(usuario, processo_id)
    selecao_documentos.sugerir_selecao(usuario, processo.ambiente, processo.numero, ids, desde_evento, citados)


@dataclass(frozen=True)
class ResumoDoProcesso:
    """O mínimo para as telas da síntese: número e onde o processo é aberto (judicial: sistemas:processo)."""
    numero: str
    numero_formatado: str
    ambiente_id: int
    sistema_id: int
    ambiente: str  # "Sistema · Ambiente"


def resumos(usuario, processo_ids):
    """{processo_id: ResumoDoProcesso} dos processos do usuário."""
    registros = Processo.objects.filter(usuario=usuario, pk__in=processo_ids).select_related('ambiente__sistema')
    return {r.pk: ResumoDoProcesso(numero=r.numero, numero_formatado=formatar_numero_processo(r.numero),
                                   ambiente_id=r.ambiente_id, sistema_id=r.ambiente.sistema_id,
                                   ambiente=f'{r.ambiente.sistema.nome} · {r.ambiente.descricao}')
            for r in registros}


def processo_por_numero(usuario, ambiente_id, numero):
    """O id do processo guardado do usuário no ambiente; NaoEncontrado se ele ainda não foi consultado."""
    pk = Processo.objects.filter(usuario=usuario, ambiente_id=ambiente_id, numero=numero).values_list('pk', flat=True).first()
    if pk is None:
        raise NaoEncontrado
    return pk


def ler(usuario, processo_id):
    """Os dados do processo guardado, os movimentos e os documentos, com a ocorrência ingerida de cada um."""
    registro = processo_do_usuario(usuario, processo_id)
    p = sincronizacao.carregar(registro)
    ocorrencias = _ocorrencias(registro)

    documentos = []
    for d in _todos(p.documentos):
        documentos.append(DocumentoDoProcesso(
            id_documento=d.id, id_principal=d.principal_id, id_movimento=d.id_movimento, evento=d.evento,
            sequencia=d.sequencia, rotulo=d.rotulo, descricao=d.descricao, tipo_codigo=d.tipo_codigo,
            tipo_local=d.tipo_local, data_hora=d.data_hora, nivel_sigilo=d.nivel_sigilo, mimetype=d.mimetype,
            hash=d.hash, algoritmo_hash=d.algoritmo_hash, ocorrencia=ocorrencias.get(d.id),
        ))
    documentos.sort(key=lambda d: (d.evento is None, d.evento or 0, d.sequencia or 0))

    movimentos = tuple(
        MovimentoDoProcesso(
            numero=mv.numero, id_movimento=mv.id, data_hora=mv.data_hora, descricao=mv.descricao,
            complementos=tuple(mv.complementos), codigo_nacional=mv.codigo_nacional, codigo_local=mv.codigo_local,
            codigo_pai_nacional=mv.codigo_pai_nacional, nivel_sigilo=mv.nivel_sigilo, ids_documentos=tuple(d.id for d in mv.documentos),
        )
        for mv in sorted(p.movimentos, key=lambda mv: mv.numero)
    )
    return Fonte(
        processo_id=registro.pk, dados=_dados_basicos(registro), movimentos=movimentos,
        documentos=tuple(documentos), numeracao_oficial=p.numeracao_oficial,
        vinculados=tuple((numero, vinculo) for numero, vinculo in p.vinculados),
        alertas_numeracao=tuple(conferir_numeracao(p)),
    )


def paginas(usuario, arquivo_id):
    """As páginas extraídas de um arquivo ingerido pelo usuário, em ordem."""
    if not ArquivoIngerido.objects.filter(pk=arquivo_id, lote__usuario=usuario).exists():
        raise NaoEncontrado
    return [
        Pagina(numero=pg.numero, situacao=pg.situacao, texto=pg.texto, qualidade=pg.qualidade,
               confianca=pg.confianca, metodo=pg.metodo)
        for pg in PaginaExtraida.objects.filter(arquivo_id=arquivo_id).order_by('numero')
    ]


def estatisticas_das_paginas(usuario, arquivo_ids):
    """{arquivo_id: (páginas, qualidade média)} dos arquivos do usuário, sem carregar o texto."""
    linhas = (PaginaExtraida.objects.filter(arquivo_id__in=arquivo_ids, arquivo__lote__usuario=usuario)
              .values('arquivo_id').annotate(n=Count('id'), qualidade=Avg('qualidade')))
    return {linha['arquivo_id']: (linha['n'], linha['qualidade']) for linha in linhas}


def _todos(documentos):
    """Os documentos e os vinculados, com o id do principal (atributo principal_id)."""
    for d in documentos:
        d.principal_id = ''
        yield d
        for v in d.vinculados:
            v.principal_id = d.id
            yield v


def _partes(registro):
    partes = (Parte.objects.filter(polo__processo=registro, pessoa__isnull=False)
              .select_related('polo', 'pessoa').order_by('polo__pk', 'ordem', 'pk'))
    return tuple(
        ParteDoProcesso(nome=pa.pessoa.nome, polo=pa.polo.codigo or SEM_CODIGO,
                        polo_descricao=pa.polo.descricao or POLOS.get(pa.polo.codigo) or OUTROS_PARTICIPANTES)
        for pa in partes if pa.pessoa.nome
    )


def partes(usuario, processo_id):
    """As partes do processo do usuário (nome e polo), na ordem do processo: as opções de perspectiva."""
    return _partes(processo_do_usuario(usuario, processo_id))


def _dados_basicos(registro):
    return DadosBasicos(
        numero=registro.numero, numero_formatado=formatar_numero_processo(registro.numero),
        classe=registro.classe_descricao or registro.classe_codigo,
        classe_codigo=int(registro.classe_codigo) if str(registro.classe_codigo or '').isdigit() else None,
        orgao_julgador=registro.orgao_julgador_nome, nivel_sigilo=registro.nivel_sigilo,
        partes=_partes(registro),
    )


# Preferência entre as ocorrências de um documento: com texto antes de sem texto; depois, a mais recente.
_PRIORIDADE = {ArquivoIngerido.Situacao.PRONTO: 0, ArquivoIngerido.Situacao.PARCIAL: 0,
               ArquivoIngerido.Situacao.SEM_TEXTO: 1}


def arquivos_ingeridos(usuario, processo_id):
    """{id_documento: id do arquivo} que a síntese usaria agora (o mesmo critério de ler)."""
    return {id_doc: oc.arquivo_id for id_doc, oc in _ocorrencias(processo_do_usuario(usuario, processo_id)).items()}


# O lote ainda não terminou enquanto algum arquivo estiver na fila, baixando ou no OCR.
_NAO_TERMINADOS = (*ArquivoIngerido.EM_ANDAMENTO, ArquivoIngerido.Situacao.RECONHECENDO)


def _lote_vigente(lotes):
    """O lote que define os documentos da síntese: o mais recente já terminado; sem nenhum terminado, o mais
    recente (sintese/docs/0018)."""
    terminados = [l for l in lotes if not any(s in _NAO_TERMINADOS for s in l.situacoes)]
    return (terminados or lotes or [None])[0]


def _ocorrencias(registro):
    """{id_documento: Ocorrencia}: os documentos da última ingestão terminada (desmarcar um documento e ingerir de
    novo o tira da síntese); para cada um, o arquivo concluído mais recente do usuário, de qualquer lote,
    preferindo os com texto (sintese/docs/0018)."""
    do_processo = dict(lote__usuario=registro.usuario, lote__ambiente=registro.ambiente,
                       lote__numero_processo=registro.numero)
    situacoes = {}
    for lote_id, situacao in ArquivoIngerido.objects.filter(**do_processo).values_list('lote_id', 'situacao'):
        situacoes.setdefault(lote_id, set()).add(situacao)
    lotes = list(LoteIngestao.objects.filter(pk__in=situacoes).order_by('-criado_em', '-pk'))
    for lote in lotes:
        lote.situacoes = situacoes[lote.pk]
    vigente = _lote_vigente(lotes)
    if vigente is None:
        return {}
    escolhidos = set(ArquivoIngerido.objects.filter(lote=vigente).values_list('id_documento', flat=True))
    arquivos = (ArquivoIngerido.objects
                .filter(**do_processo, id_documento__in=escolhidos, situacao__in=ArquivoIngerido.CONCLUIDOS)
                .order_by('-lote__criado_em', '-pk'))
    melhores = {}
    for a in arquivos:
        atual = melhores.get(a.id_documento)
        if atual is None or _PRIORIDADE[a.situacao] < _PRIORIDADE[atual.situacao]:
            melhores[a.id_documento] = a
    return {
        id_doc: Ocorrencia(arquivo_id=a.pk, lote_id=a.lote_id, situacao=a.situacao, sha256=a.sha256,
                           evento=a.evento, sequencia=a.sequencia)
        for id_doc, a in melhores.items()
    }


# --- intimações pendentes do usuário (planos/olhadinha.md, E4) -----------------------------------------

@dataclass(frozen=True)
class IntimacaoPendente:
    """O que o tribunal informou sobre uma intimação pendente. Nunca a data final do prazo (judicial/docs/0003)."""
    tipo: str  # descrição do tipo de comunicação (Intimação, Citação...)
    prazo: str  # como o tribunal informou ("10 dias", "Sem prazo"); vazio em "data certa"
    disponibilizada_em: datetime | None
    evento: int | None
    urgente: bool
    prazo_aberto: bool  # o eproc informa "Aberto" quando o prazo já começou a correr
    destinatario: str  # o nome, como veio no aviso
    polo: str  # código do polo da parte destinatária; vazio sem ligação
    polo_descricao: str
    ligacao: str  # documento, representante, nome ou vazio


@dataclass(frozen=True)
class Intimacoes:
    consultadas_em: datetime | None  # a última consulta completa e bem-sucedida aos avisos do ambiente
    pendentes: tuple[IntimacaoPendente, ...]


def _normalizado(nome):
    sem_acento = unicodedata.normalize('NFKD', nome or '').encode('ascii', 'ignore').decode()
    return ' '.join(sem_acento.upper().split())


def _polos_por_destinatario(registro):
    """Três dicionários, {documento: polos} das partes, {documento: polos} dos representantes (os das partes
    representadas) e {nome normalizado: polos} de partes e representantes; polos = {(código, descrição)}."""
    def polo(parte):
        return (parte.polo.codigo or SEM_CODIGO,
                parte.polo.descricao or POLOS.get(parte.polo.codigo) or OUTROS_PARTICIPANTES)

    por_documento, por_representante, por_nome = {}, {}, {}
    partes = list(Parte.objects.filter(polo__processo=registro, pessoa__isnull=False).select_related('polo', 'pessoa'))
    documentos = {}
    for pk, codigo in PessoaDocumento.objects.filter(pessoa__processo=registro).values_list('pessoa_id', 'codigo'):
        documentos.setdefault(pk, set()).add(codigo)
    for pa in partes:
        for documento in {pa.pessoa.documento_principal, *documentos.get(pa.pessoa_id, ())} - {''}:
            por_documento.setdefault(documento, set()).add(polo(pa))
        if pa.pessoa.nome:
            por_nome.setdefault(_normalizado(pa.pessoa.nome), set()).add(polo(pa))
    for r in Representacao.objects.filter(parte__polo__processo=registro).select_related('representante', 'parte__polo'):
        if r.representante.documento_principal:
            por_representante.setdefault(r.representante.documento_principal, set()).add(polo(r.parte))
        por_nome.setdefault(_normalizado(r.representante.nome), set()).add(polo(r.parte))
    return por_documento, por_representante, por_nome


def _ligar(aviso, por_documento, por_representante, por_nome):
    """(código, descrição, ligação) do polo do destinatário: pelo documento da parte, pelo do representante, pelo
    nome. Destinatário que leva a mais de um polo fica sem ligação. O Ministério Público que não é parte vai para o
    polo fixo "ministerio_publico" (sintese/docs/0036)."""
    tentativas = (('documento', por_documento.get(aviso.destinatario_documento) if aviso.destinatario_documento else None),
                  ('representante', por_representante.get(aviso.destinatario_documento) if aviso.destinatario_documento else None),
                  ('nome', por_nome.get(_normalizado(aviso.destinatario))))
    for ligacao, polos in tentativas:
        if polos:
            if len(polos) > 1:
                return '', '', ''
            (codigo, descricao), = polos
            return codigo, descricao, ligacao
    if any(nome in _normalizado(aviso.destinatario) for nome in NOMES_DO_MINISTERIO_PUBLICO):
        return MINISTERIO_PUBLICO, 'Ministério Público', 'ministerio_publico'
    return '', '', ''


def intimacoes(usuario, processo_id):
    """As intimações pendentes do usuário no processo, da mais antiga para a mais recente (regra R12: só as
    dele), com o polo de cada uma."""
    registro = processo_do_usuario(usuario, processo_id)
    avisos = (AvisoPendente.objects.filter(usuario=usuario, pendente=True)
              .filter(Q(processo=registro) | Q(processo__isnull=True, ambiente=registro.ambiente,
                                               numero_processo=registro.numero))
              .order_by('data_disponibilizacao', 'evento', 'pk'))
    consulta = (ConsultaAvisos.objects.filter(usuario=usuario, ambiente=registro.ambiente, sucesso=True, tipos_aviso='')
                .values_list('realizada_em', flat=True).first())
    tabelas = _polos_por_destinatario(registro)
    pendentes = []
    for a in avisos:
        polo, descricao, ligacao = _ligar(a, *tabelas)
        pendentes.append(IntimacaoPendente(
            tipo=a.tipo, prazo=a.prazo_descricao, disponibilizada_em=a.data_disponibilizacao, evento=a.evento,
            urgente=a.urgente, prazo_aberto=a.prazo_aberto, destinatario=a.destinatario, polo=polo,
            polo_descricao=descricao, ligacao=ligacao))
    return Intimacoes(consultadas_em=consulta, pendentes=tuple(pendentes))


# --- casos sintéticos da avaliação (S11, sintese/docs/0034) ----------------------------------------------------
# A única escrita da síntese em `judicial` e `ingestao`: grava um processo fictício, como se tivesse vindo do
# tribunal e sido ingerido, para o usuário próprio da avaliação. Nada vai ao tribunal.

@dataclass(frozen=True)
class DocumentoSintetico:
    id_documento: str
    descricao: str
    rotulo: str
    paginas: tuple[str, ...]
    nivel_sigilo: int = 0
    ingerido: bool = True

    @property
    def sha256(self):
        return hashlib.sha256('\f'.join(self.paginas).encode()).hexdigest()


@dataclass(frozen=True)
class EventoSintetico:
    numero: int
    data_hora: datetime
    descricao: str
    codigo_tpu: int | None = None
    documentos: tuple[DocumentoSintetico, ...] = ()


def gravar_processo_sintetico(usuario, numero, classe, classe_descricao, partes, eventos):
    """Grava (ou regrava) o processo fictício `numero` do `usuario`: cabeçalho, partes [(polo, nome, qualificação)],
    eventos e documentos (`EventoSintetico`), com o SHA-256 do texto no lugar do hash do tribunal; e um lote de
    ingestão com o texto dos documentos ingeridos, se o último lote não for igual. Devolve o id do processo."""
    registro = Processo.objects.filter(usuario=usuario, numero=numero).select_related('ambiente').first()
    ambiente = registro.ambiente if registro else Ambiente.objects.order_by('sistema__nome', 'ordem', 'pk').first()
    polos = {}
    for polo, nome, qualificacao in partes:
        polos.setdefault(polo, mni.Polo(codigo=polo)).partes.append(
            mni.Parte(nome=nome, pessoa=mni.Pessoa(nome=nome, qualificacao=qualificacao)))
    movimentos, documentos = [], []
    for ev in eventos:
        movimentos.append(mni.Movimento(data_hora=ev.data_hora, descricao=ev.descricao, id=str(ev.numero),
                                        codigo_pai_nacional=ev.codigo_tpu))
        documentos.extend(mni.Documento(id=d.id_documento, descricao=d.descricao, rotulo=d.rotulo, data_hora=ev.data_hora,
                                        id_movimento=str(ev.numero), nivel_sigilo=d.nivel_sigilo, mimetype='text/plain',
                                        hash=d.sha256.upper(), algoritmo_hash='SHA-256')
                          for d in ev.documentos)
    processo = mni.Processo(numero=numero, classe=str(classe), classe_descricao=classe_descricao,
                            polos=list(polos.values()), movimentos=movimentos, documentos=documentos)
    registro = sincronizacao.gravar(usuario, ambiente, numero, mni.ResultadoProcesso(sucesso=True, processo=processo))

    ingeridos = [(ev, d) for ev in eventos for d in ev.documentos if d.ingerido]
    ultimo = (LoteIngestao.objects.filter(usuario=usuario, ambiente=ambiente, numero_processo=numero)
              .order_by('-criado_em', '-pk').first())
    if ingeridos and (ultimo is None or set(ultimo.arquivos.values_list('id_documento', 'sha256'))
                      != {(d.id_documento, d.sha256) for _, d in ingeridos}):
        lote = LoteIngestao.objects.create(usuario=usuario, ambiente=ambiente, numero_processo=numero, login='avaliacao')
        for ev, d in ingeridos:
            arquivo = lote.arquivos.create(
                id_documento=d.id_documento, nome=d.rotulo, descricao=d.descricao, evento=ev.numero,
                sequencia=_sequencia(ev, d), situacao=ArquivoIngerido.Situacao.PRONTO, mimetype='text/plain',
                sha256=d.sha256, tamanho=len('\f'.join(d.paginas).encode()))
            PaginaExtraida.objects.bulk_create(
                PaginaExtraida(arquivo=arquivo, numero=n, texto=texto, situacao=PaginaExtraida.Situacao.COM_TEXTO,
                               metodo=PaginaExtraida.Metodo.NATIVO, caracteres=len(''.join(texto.split())),
                               qualidade=1.0)
                for n, texto in enumerate(d.paginas, start=1))
    return registro.pk


def _sequencia(evento, documento):
    return evento.documentos.index(documento) + 1
