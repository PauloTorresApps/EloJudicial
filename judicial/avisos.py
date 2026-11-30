"""Consulta de avisos pendentes com registro de tudo o que o tribunal devolve.

O consultarAvisosPendentes do MNI (3.0 e 2.2.2) entrega cada aviso uma única vez: depois de
consultado, ele deixa de ser devolvido. Por isso a resposta bruta é gravada assim que
chega (antes de ser interpretada) e cada aviso vira um registro do usuário, marcado
como pendente até ser tratado.
"""
import logging
from dataclasses import dataclass, field

from django.db import transaction

from . import mni, sincronizacao
from .models import AvisoPendente, ConsultaAvisos

logger = logging.getLogger(__name__)

# Campos de texto do aviso que o tribunal pode mandar maiores que a coluna: cortados no max_length do modelo.
CAMPOS_TEXTO = ('tipo_codigo', 'numero_processo', 'destinatario', 'orgao_julgador', 'tipo_prazo',
                'movimento', 'situacao_tribunal', 'rito', 'situacao_audiencia', 'destinatario_documento',
                'destinatario_qualificacao', 'orgao_julgador_codigo', 'orgao_julgador_instancia',
                'orgao_julgador_localidade')
CAMPOS = ('data_disponibilizacao', 'prazo', 'evento', 'data_movimento', 'data_audiencia', 'xml',
          'codigo_movimento', 'codigo_movimento_nacional')


def _cortar(campo, valor):
    return valor[:AvisoPendente._meta.get_field(campo).max_length]


def consultar_e_registrar(usuario, ambiente, login, senha_hash):
    """Consulta os avisos pendentes e grava resposta e avisos. Retorna (resultado, pks dos avisos novos)."""
    consulta = None

    def guardar_resposta(conteudo):
        nonlocal consulta
        consulta = ConsultaAvisos.objects.create(
            usuario=usuario, ambiente=ambiente, login=login, resposta=bytes(conteudo),
        )

    try:
        resultado = mni.consultar_avisos_pendentes(ambiente, login, senha_hash, ao_receber=guardar_resposta)
    except mni.RespostaGrandeDemais:
        if consulta is not None:  # a parte que chegou ficou gravada: não se perde tudo
            consulta.mensagens = ('Resposta acima do tamanho máximo: gravada só até o limite, '
                                  'sem os avisos interpretados.')
            consulta.save(update_fields=['mensagens'])
            logger.error('Avisos pendentes: resposta acima do limite gravada cortada (consulta #%s).', consulta.pk)
        raise
    novos = set()
    if consulta is None:  # nada chegou do tribunal
        return resultado, novos

    registros = []  # (aviso interpretado, registro do aviso)
    with transaction.atomic():
        consulta.sucesso = resultado.sucesso
        consulta.mensagens = '\n'.join(resultado.mensagens)
        consulta.total_avisos = len(resultado.avisos)
        consulta.save(update_fields=['sucesso', 'mensagens', 'total_avisos'])
        for aviso in resultado.avisos:
            dados = {
                'consulta': consulta, 'login': login,
                **{campo: getattr(aviso, campo) for campo in CAMPOS},
                **{campo: _cortar(campo, getattr(aviso, campo)) for campo in CAMPOS_TEXTO},
                'parametros': [list(par) for par in aviso.parametros],
            }
            if not aviso.id:
                obj, criado = AvisoPendente.objects.create(usuario=usuario, ambiente=ambiente, **dados), True
            else:
                # Se o tribunal devolver de novo um aviso já guardado, mantém o registro original.
                obj, criado = AvisoPendente.objects.get_or_create(
                    usuario=usuario, ambiente=ambiente, id_aviso=_cortar('id_aviso', aviso.id), defaults=dados,
                )
            if criado:
                novos.add(obj.pk)
            registros.append((aviso, obj))
    _registrar_processos(usuario, ambiente, registros)
    if novos:
        logger.info('%s aviso(s) pendente(s) registrado(s) (consulta #%s).', len(novos), consulta.pk)
    return resultado, novos


def _registrar_processos(usuario, ambiente, registros):
    """Registro leve dos processos dos avisos, sem consultar o tribunal (judicial/docs/0001).

    Fora da transação dos avisos: uma falha aqui não pode custar avisos, que o tribunal não entrega de novo.
    """
    processos = {}  # número -> registro do processo (vários avisos do mesmo processo: um registro)
    for aviso, obj in registros:
        if aviso.processo is None or obj.processo_id:
            continue
        numero = aviso.processo.numero
        try:
            if numero not in processos:
                processos[numero] = sincronizacao.registrar_do_aviso(usuario, ambiente, aviso.processo)
        except Exception:
            logger.exception('Falha ao registrar o processo do aviso #%s', obj.pk)
            processos[numero] = None
        if processos[numero] is not None:
            AvisoPendente.objects.filter(pk=obj.pk).update(processo=processos[numero])


def ultima_consulta(usuario, ambiente):
    """Data da última consulta ao tribunal que trouxe resposta (do próprio usuário)."""
    return (
        ConsultaAvisos.objects.filter(usuario=usuario, ambiente=ambiente)
        .order_by('-realizada_em').values_list('realizada_em', flat=True).first()
    )


def avisos_guardados(usuario, ambiente):
    """Avisos ainda pendentes do usuário neste ambiente — somente os dele."""
    # O XML original não é exibido na lista: evita trazer essa coluna (grande) do banco.
    return AvisoPendente.objects.filter(usuario=usuario, ambiente=ambiente, pendente=True).defer('xml')


# --- avisos agrupados por tipo de comunicação (tela inicial: processos com avisos pendentes) --------

# Na ordem de exibição. URG fica à parte: sempre no topo e sempre aberto.
GRUPOS = (
    ('CIT', 'Citações'), ('INT', 'Intimações'), ('IDP', 'Intimações de despacho'), ('IDC', 'Intimações de decisão'),
    ('IAD', 'Intimações de audiência'), ('IST', 'Intimações de sentença'), ('IAC', 'Intimações de acórdão'),
    ('NOT', 'Notificações'), ('VIS', 'Vistas para manifestação'), ('URG', 'Urgentes'),
    ('PTA', 'Pautas de julgamento/audiência'),
)
URGENTE = 'URG'


@dataclass
class ProcessoComAvisos:
    numero: str
    registro: object = None  # judicial.Processo, quando o processo já está gravado
    avisos: list = field(default_factory=list)

    @property
    def numero_formatado(self):
        return mni.formatar_numero_processo(self.numero)


@dataclass
class GrupoDeAvisos:
    codigo: str
    titulo: str
    processos: list[ProcessoComAvisos] = field(default_factory=list)

    @property
    def total_avisos(self):
        return sum(len(p.avisos) for p in self.processos)


def agrupar_por_tipo(avisos):
    """(grupo dos urgentes ou None, demais grupos na ordem de GRUPOS, só os que têm avisos).

    Dentro de cada grupo, um item por processo, com os avisos daquele tipo; o processo com o aviso
    mais recente vem primeiro. Um processo com avisos de tipos diferentes aparece em cada grupo.
    Tipos fora da lista vão para grupos próprios, no fim.
    """
    titulos = dict(GRUPOS)
    por_tipo = {}
    for aviso in sorted(avisos, key=lambda a: mni.comum.ordem_data(a.data_disponibilizacao), reverse=True):
        codigo = aviso.tipo_codigo or ''
        grupo = por_tipo.setdefault(codigo, GrupoDeAvisos(codigo, titulos.get(codigo) or f'Outras comunicações ({codigo or "sem tipo"})'))
        chave = aviso.numero_processo or f'aviso-{aviso.pk}'
        item = next((p for p in grupo.processos if p.numero == chave), None)
        if item is None:
            item = ProcessoComAvisos(numero=aviso.numero_processo, registro=aviso.processo)
            grupo.processos.append(item)
        item.avisos.append(aviso)
    urgentes = por_tipo.pop(URGENTE, None)
    ordem = [codigo for codigo, _ in GRUPOS]
    demais = sorted(por_tipo.values(), key=lambda g: (ordem.index(g.codigo) if g.codigo in ordem else len(ordem), g.codigo))
    return urgentes, demais
