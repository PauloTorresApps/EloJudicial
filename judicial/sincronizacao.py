"""Sincronização dos processos com o tribunal (judicial/docs/0001-sincronizacao-dos-processos.md).

Os dados do processo se dividem em três conjuntos, cada um com um hash no consultarAlteracao:
cabeçalho (com as partes), movimentos e documentos.

- Primeira sincronização (ou processo sem hashes): consultarProcesso completo; 5 s depois, em
  segundo plano, um consultarAlteracao só para capturar os hashes (tarefa judicial.capturar_hashes).
  Assim, as duas requisições não saem em sequência na mesma tela.
- Processo já gravado: ao ser acessado, um consultarAlteracao. Os hashes recebidos são comparados
  com os gravados, e só os conjuntos que mudaram são pedidos de novo, com true apenas nos campos
  incluir* correspondentes.
- Validade de uma hora (judicial/docs/0004): sincronizado há menos de MNI_SINCRONIZACAO_VALIDADE
  (sincronizado_em), o acesso não fala com o tribunal; só o botão "Atualizar" (forcar=True) verifica.
- A tela não espera o tribunal (judicial/docs/0005): processo com dados guardados e fora da validade é
  exibido do banco na hora (abrir), e o worker verifica as alterações (verificar); a tela recarrega sozinha.
- Fila (judicial/docs/0004): os processos dos avisos consultados entram na fila do tribunal, processada
  em segundo plano um processo por vez, com intervalo entre eles e rodízio entre os usuários.

REGRA: a gravação substitui somente os conjuntos pedidos ao tribunal. Um conjunto não pedido nunca é
tocado, mesmo ausente da resposta. Cada hash é gravado na mesma transação do seu conjunto.

A tela sempre é montada a partir do banco (carregar), com os mesmos dataclasses da consulta.
"""

import contextvars
import logging
import re
import secrets
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
from time import monotonic, sleep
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
# Segundos: renovada enquanto a sincronização roda (judicial/docs/0023), a trava só expira se o processo que a tem morrer.
TRAVA_PROCESSO_TTL = 5 * 60
RENOVAR_TRAVA_PROCESSO = 60  # segundos entre as renovações
CAPTURA_VALIDADE = 2 * 60  # segundos: hashes capturados depois disso da gravação são descartados (judicial/docs/0024)
ESPERA_TRAVA_TELA = 15  # segundos que a tela espera a fila terminar o mesmo processo (gunicorn: 30 s)
CAMPO_HASH = {CABECALHO: 'hash_cabecalho', MOVIMENTOS: 'hash_movimentos', DOCUMENTOS: 'hash_documentos'}
CAMPO_SINCRONIZADO = {
    CABECALHO: 'cabecalho_sincronizado_em', MOVIMENTOS: 'movimentos_sincronizados_em',
    DOCUMENTOS: 'documentos_sincronizados_em',
}


class EmSincronizacao(mni.ErroMNI):
    """O processo, ainda sem dados guardados, está sendo sincronizado pela fila: a tela tenta de novo em instantes."""


@dataclass
class Acesso:
    """O que a tela do processo exibe: o resultado (montado do banco quando possível) e um aviso opcional."""
    resultado: mni.ResultadoProcesso
    aviso: str = ''
    registro: m.Processo | None = None
    conjuntos_atualizados: frozenset = frozenset()
    em_sincronizacao: bool = False  # a fila está atualizando o processo: a tela recarrega quando ela terminar
    verificando: bool = False  # exibido do banco enquanto o worker verifica no tribunal (judicial/docs/0005)
    chave_enviada: bool = False  # a chave do processo foi ao tribunal (a tela só a lembra nesse caso, docs/0010)


EM_SEGUNDO_PLANO = 'O processo está sendo atualizado em segundo plano.'
CHAVE_NAO_ENVIADA = ('A consulta com a chave do processo não foi feita, porque ele estava sendo atualizado em segundo '
                     'plano. Clique em "Atualizar" de novo quando a atualização terminar.')

# No worker (fila, verificação da tela), o acesso só precisa do desfecho: o processo não é montado do banco.
_montar = contextvars.ContextVar('montar_processo', default=True)


@contextmanager
def sem_montar():
    marca = _montar.set(False)
    try:
        yield
    finally:
        _montar.reset(marca)


# --- fluxo do acesso ----------------------------------------------------------------------------

def recente(registro) -> bool:
    """Sincronizado com o tribunal há menos de MNI_SINCRONIZACAO_VALIDADE: dispensa a verificação automática."""
    return (registro is not None and registro.cabecalho_sincronizado_em is not None
            and registro.sincronizado_em is not None
            and timezone.now() - registro.sincronizado_em < timedelta(seconds=settings.MNI_SINCRONIZACAO_VALIDADE))


def _buscar(usuario, ambiente, numero):
    return m.Processo.objects.filter(usuario=usuario, ambiente=ambiente, numero=numero).first()


def _chave_trava_processo(usuario_id, ambiente_id, numero):
    return f'mni:sincronizando:{usuario_id}:{ambiente_id}:{numero}'


@contextmanager
def _trava_processo(usuario, ambiente, numero, espera):
    """Um processo é sincronizado por uma só tela ou fila de cada vez. Rende True se conseguiu a trava.

    A trava tem dono (um token) e é renovada enquanto o bloco roda (judicial/docs/0023): a fila pode esperar a vez
    do tribunal por muito mais que TRAVA_PROCESSO_TTL, e a trava não pode expirar no meio. Na saída, só o dono a apaga.
    """
    chave = _chave_trava_processo(usuario.pk, ambiente.pk, numero)
    token = secrets.token_hex(8)
    limite = monotonic() + espera
    obtida = cache.add(chave, token, TRAVA_PROCESSO_TTL)
    while not obtida and monotonic() < limite:
        sleep(0.5)
        obtida = cache.add(chave, token, TRAVA_PROCESSO_TTL)
    if not obtida:
        yield False
        return
    parar = threading.Event()
    renovacao = threading.Thread(target=_renovar_trava, args=(chave, token, parar), daemon=True,
                                 name=f'trava-processo-{numero}')
    renovacao.start()
    try:
        yield True
    finally:
        parar.set()
        renovacao.join()
        if cache.get(chave) == token:  # não apaga a trava que outro pegou se a nossa expirou
            cache.delete(chave)


def _renovar_trava(chave, token, parar):
    """Renova a trava do processo a cada RENOVAR_TRAVA_PROCESSO segundos até o bloco terminar, enquanto ela for nossa."""
    while not parar.wait(RENOVAR_TRAVA_PROCESSO):
        if cache.get(chave) != token:
            logger.warning('Trava %s perdida durante a sincronização', chave)
            return
        cache.touch(chave, TRAVA_PROCESSO_TTL)


def abrir(usuario, ambiente, login, senha_hash, numero, forcar=False, chave='') -> Acesso:
    """Tela do processo: a tela não espera o tribunal quando há dados guardados (judicial/docs/0005).

    Processo com dados guardados e fora da validade de uma hora: exibido na hora do banco, enquanto o
    worker verifica as alterações (tarefa judicial.verificar_processo). A tela recarrega sozinha até a
    verificação terminar. Processo sem dados guardados (nunca aberto ou só o registro leve), dentro da
    validade ou com o botão "Atualizar" (forcar): como antes, pelo acessar.

    chave: chave do processo informada junto com o "Atualizar" (força a consulta completa, ver acessar).
    """
    registro = _buscar(usuario, ambiente, numero)
    if forcar or chave or registro is None or registro.cabecalho_sincronizado_em is None:
        return acessar(usuario, ambiente, login, senha_hash, numero, forcar=forcar or bool(chave), chave=chave)
    if recente(registro):
        return _local(registro, recarregar=False)
    # Uma ida ao cache por recarga da tela (a cada 3 s enquanto a verificação não termina).
    chave_falha, chave_fila, chave_pendente = (_chave_falha_verificacao(registro.pk),
                                               _chave_trava_processo(usuario.pk, ambiente.pk, numero),
                                               _chave_verificacao(registro.pk))
    marcas = cache.get_many([chave_falha, chave_fila, chave_pendente])
    if (falha := marcas.get(chave_falha)) is not None:
        tipo, conteudo = falha
        if tipo == 'aviso':  # não verifica de novo sozinha até a marca expirar
            acesso = _local(registro, recarregar=False)
            acesso.aviso = conteudo
            return acesso
        if tipo == 'senha':
            cache.delete(chave_falha)  # com a senha nova, a próxima abertura verifica de novo
        # O tribunal recusou (senha, sem acesso): a tela trata como na consulta direta.
        return Acesso(resultado=mni.ResultadoProcesso(sucesso=False, mensagens=conteudo))
    if chave_fila in marcas:
        return _na_fila(registro)
    if chave_pendente not in marcas:
        agendar_verificacao(registro, login, senha_hash)
    acesso = _local(registro, recarregar=False)
    acesso.em_sincronizacao = acesso.verificando = True  # a tela recarrega até a verificação terminar
    return acesso


def _na_fila(registro) -> Acesso:
    """A fila está com o processo: a tela mostra os dados guardados e recarrega sozinha até ela terminar."""
    acesso = _local(registro, aviso=EM_SEGUNDO_PLANO, recarregar=False)
    acesso.em_sincronizacao = True
    return acesso


# --- verificação em segundo plano do processo aberto na tela (judicial/docs/0005) --------------------
# Como na captura dos hashes, login e hash da senha ficam no cache sem persistência, nunca na mensagem.
# A chave serve também de marca "verificação pendente": abas e recargas da tela não agendam outra.

VERIFICACAO_TTL = 5 * 60  # segundos: se a tarefa morrer, a marca expira e a próxima abertura agenda de novo
FALHA_VERIFICACAO_TTL = 5 * 60  # segundos sem nova verificação automática depois de uma falha
ESPERA_VERIFICACAO = 2 * 60  # segundos que a verificação espera a vez do tribunal (no worker, não prende a tela)


def _chave_verificacao(processo_id):
    return f'mni:verificacao:{processo_id}'


def _chave_falha_verificacao(processo_id):
    return f'mni:verificacao:falha:{processo_id}'


def agendar_verificacao(registro, login, senha_hash):
    from .tasks import verificar_processo

    if not cache.add(_chave_verificacao(registro.pk), (login, senha_hash), min(settings.MNI_SENHA_TTL, VERIFICACAO_TTL)):
        return  # já há uma verificação pendente deste processo
    processo_id = registro.pk
    transaction.on_commit(lambda: verificar_processo.apply_async((processo_id,)))


def verificar(processo_id):
    """Verifica no tribunal o processo aberto na tela (tarefa judicial.verificar_processo).

    Tem a prioridade de uma tela (não roda em limitador.segundo_plano): a fila cede a vez a ela. A falha
    fica guardada por FALHA_VERIFICACAO_TTL para a tela exibir, e a tela não agenda outra verificação
    nesse tempo; o botão "Atualizar" tenta na hora.
    """
    from . import limitador

    chave = _chave_verificacao(processo_id)
    if (acesso := cache.get(chave)) is None:
        return
    falha = None  # ('aviso', texto) | ('senha' ou 'recusa', mensagens do tribunal)
    try:
        registro = m.Processo.objects.select_related('usuario', 'ambiente__sistema').filter(pk=processo_id).first()
        if registro is None:
            return
        login, senha_hash = acesso
        try:
            with limitador.paciencia(ESPERA_VERIFICACAO), sem_montar():
                obtido = acessar(registro.usuario, registro.ambiente, login, senha_hash, registro.numero, espera=0)
        except mni.ErroMNI as exc:
            falha = ('aviso', f'Não foi possível verificar atualizações no tribunal: {exc}')
        except Exception:
            logger.exception('Falha ao verificar o processo #%s', processo_id)
            falha = ('aviso', 'Não foi possível verificar atualizações no tribunal.')
        else:
            resultado = obtido.resultado
            if mni.falha_de_autenticacao(resultado):
                falha = ('senha', list(resultado.mensagens))
            elif not resultado.sucesso:
                falha = ('recusa', list(resultado.mensagens))
            elif obtido.aviso and not obtido.em_sincronizacao:
                falha = ('aviso', obtido.aviso)
            elif obtido.registro is None:  # ex.: o tribunal disse sucesso, mas não mandou o processo
                falha = ('aviso', 'Não foi possível verificar atualizações no tribunal.')
    finally:
        if falha is not None:
            cache.set(_chave_falha_verificacao(processo_id), falha, FALHA_VERIFICACAO_TTL)
        cache.delete(chave)


def acessar(usuario, ambiente, login, senha_hash, numero, forcar=False, espera=ESPERA_TRAVA_TELA, chave='') -> Acesso:
    """Processo pronto para exibir, consultando o tribunal só no necessário (ver o docstring do módulo).

    forcar=True (botão "Atualizar"): verifica no tribunal mesmo dentro da validade de uma hora.
    chave: chave do processo. Vai na consulta completa (consultarProcesso), sem passar pelos hashes do
    consultarAlteracao: o que a chave libera não muda os hashes, e a consulta só por eles não o traria.
    espera: quanto aguardar se o processo estiver sendo sincronizado por outra tela ou pela fila.
    """
    registro = _buscar(usuario, ambiente, numero)
    if not forcar and recente(registro):
        return _local(registro, recarregar=False)
    with _trava_processo(usuario, ambiente, numero, espera) as obtida:
        registro = _buscar(usuario, ambiente, numero)  # pode ter sido sincronizado enquanto esperava
        if not obtida:
            # A fila está com o processo: a tela não dá erro, mostra o que houver e recarrega sozinha.
            # A chave informada não foi ao tribunal: a tela avisa, em vez de dar a entender que foi usada.
            if registro is not None and registro.cabecalho_sincronizado_em is not None:
                acesso = _na_fila(registro)
                if chave:
                    acesso.aviso = CHAVE_NAO_ENVIADA
                return acesso
            raise EmSincronizacao(CHAVE_NAO_ENVIADA if chave else
                                  'O processo está sendo sincronizado. Ele será exibido assim que terminar.')
        if not forcar and recente(registro):
            return _local(registro, recarregar=False)
        if chave:
            return _sincronizar_completo(usuario, ambiente, login, senha_hash, numero, registro, chave=chave)
        return _acessar(usuario, ambiente, login, senha_hash, numero, registro)


def _acessar(usuario, ambiente, login, senha_hash, numero, registro) -> Acesso:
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
        agora = timezone.now()
        m.Processo.objects.filter(pk=registro.pk).update(verificado_em=agora, sincronizado_em=agora)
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


def _sincronizar_completo(usuario, ambiente, login, senha_hash, numero, registro, capturar=True, chave='') -> Acesso:
    try:
        resultado = mni.consultar_processo(ambiente, login, senha_hash, numero, chave=chave)
    except mni.ErroMNI as exc:
        if registro is None or registro.cabecalho_sincronizado_em is None:
            raise  # nada guardado para mostrar (no máximo o registro leve de um aviso): o erro vai para a tela
        return _local(registro, aviso=f'Não foi possível atualizar o processo: {exc}')
    chave_enviada = bool(chave)  # sem ErroMNI, a consulta saiu com ela
    if not resultado.sucesso or resultado.processo is None:
        return Acesso(resultado=resultado, chave_enviada=chave_enviada)
    if not resultado.processo.numero:
        resultado.processo.numero = numero
    mni.descrever_competencia(ambiente, resultado.processo)
    try:
        registro = gravar(usuario, ambiente, numero, resultado)
    except Exception:  # a falha ao gravar não pode deixar o usuário sem o processo
        logger.exception('Falha ao gravar o processo %s (ambiente %s)', numero, ambiente.pk)
        # Com o aviso, a verificação em segundo plano registra a falha e a tela não repete a consulta a cada recarga.
        return Acesso(resultado=resultado, chave_enviada=chave_enviada,
                      aviso='Não foi possível guardar os dados do processo no EloJudicial.')
    if capturar:
        agendar_captura(registro, login, senha_hash)
    acesso = _local(registro, conjuntos_atualizados=resultado.conjuntos)
    acesso.chave_enviada = chave_enviada
    return acesso


def _local(registro, aviso='', conjuntos_atualizados=frozenset(), recarregar=True) -> Acesso:
    """Acesso montado do banco. recarregar=False: o registro acabou de ser lido. Em sem_montar(), sem o processo."""
    if recarregar:
        registro.refresh_from_db()
    resultado = mni.ResultadoProcesso(
        sucesso=True, processo=carregar(registro) if _montar.get() else None,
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
        # Trava a linha, como em gravar: uma sincronização terminada agora não é desfeita por este registro leve.
        registro = m.Processo.objects.select_for_update().get(pk=registro.pk)
        if registro.cabecalho_sincronizado_em is not None:
            return registro
        campos = {
            'classe_codigo': p.classe[:20], 'classe_descricao': p.classe_descricao[:255],
            'competencia': p.competencia[:20], 'codigo_localidade': p.codigo_localidade[:20],
            'orgao_julgador': _orgao_do_aviso(ambiente, p.orgao), 'orgao_julgador_nome': p.orgao_julgador[:255],
            'situacao': p.situacao[:100], 'rito': p.rito[:100], 'data_autuacao': p.data_autuacao,
            'nivel_sigilo': p.nivel_sigilo if p.nivel_sigilo is not None and 0 <= p.nivel_sigilo <= 5 else None,
        }
        alterados = [campo for campo, valor in campos.items()
                     if valor not in (None, '')]  # um aviso com menos dados não apaga o que outro aviso trouxe
        for campo in alterados:
            setattr(registro, campo, campos[campo])
        if alterados:
            registro.save(update_fields=alterados)  # só o que o aviso trouxe: nunca as marcas da sincronização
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


# --- fila de sincronização dos processos dos avisos (judicial/docs/0004) ----------------------------
# Uma fila por tribunal, em rodízio entre os usuários: um processo por vez, com MNI_FILA_INTERVALO entre
# eles (além do intervalo do limitador entre requisições). A fila é a coluna Processo.na_fila_desde; uma
# tarefa por tribunal a percorre (trava no cache).
# O acesso do usuário (login e hash da senha) fica no cache sem persistência, como na captura dos hashes,
# e é apagado ao sair do EloJudicial ou ao encerrar o acesso ao sistema.

# Segundos; renovada a cada processo: uma tarefa morta libera a fila sozinha. Acima da espera máxima do
# segundo plano pela vez do tribunal (limitador.ESPERA_SEGUNDO_PLANO), que cede a vez às telas.
TRAVA_FILA_TTL = 40 * 60


def _chave_acesso_fila(usuario_id):
    return f'mni:fila:acesso:{usuario_id}'


def guardar_acesso_da_fila(usuario, ambiente, login, senha_hash):
    chave = _chave_acesso_fila(usuario.pk)
    acessos = cache.get(chave) or {}
    acessos[ambiente.pk] = (login, senha_hash)
    cache.set(chave, acessos, settings.MNI_SENHA_TTL)


def acesso_da_fila(usuario_id, ambiente_id):
    return (cache.get(_chave_acesso_fila(usuario_id)) or {}).get(ambiente_id)


def esquecer_acesso_da_fila(usuario_id, ambientes=None):
    """Sem ambientes, apaga o acesso de todos: a fila para no próximo processo e os pendentes ficam na fila."""
    chave = _chave_acesso_fila(usuario_id)
    if ambientes is None:
        cache.delete(chave)
        return
    acessos = cache.get(chave) or {}
    for pk in ambientes:
        acessos.pop(pk, None)
    cache.set(chave, acessos, settings.MNI_SENHA_TTL) if acessos else cache.delete(chave)


def tribunal_do_ambiente(ambiente):
    """Chave do tribunal (a mesma do limitador): a fila e a vez das requisições são por tribunal."""
    from .limitador import chave_tribunal

    return chave_tribunal(ambiente.url_servico)


def _ambientes_do_tribunal(tribunal):
    from .models import Ambiente

    return [a.pk for a in Ambiente.objects.only('pk', 'url_servico') if tribunal_do_ambiente(a) == tribunal]


def enfileirar(usuario, ambiente, numeros, login, senha_hash) -> int:
    """Põe na fila os processos dos avisos consultados e dispara a fila do tribunal. Retorna quantos entraram.

    Ficam de fora os já na fila e os sincronizados há menos de MNI_SINCRONIZACAO_VALIDADE. Processos ainda
    não sincronizados (registro leve do aviso) entram para a sincronização completa.
    """
    numeros = {re.sub(r'\D', '', n or '') for n in numeros} - {''}
    agora = timezone.now()
    limite = agora - timedelta(seconds=settings.MNI_SINCRONIZACAO_VALIDADE)
    entraram = 0
    if numeros:
        entraram = (m.Processo.objects
                    .filter(usuario=usuario, ambiente=ambiente, numero__in=numeros, na_fila_desde__isnull=True)
                    .exclude(cabecalho_sincronizado_em__isnull=False, sincronizado_em__gte=limite)
                    .update(na_fila_desde=agora))
    if m.Processo.objects.filter(usuario=usuario, ambiente=ambiente, na_fila_desde__isnull=False).exists():
        guardar_acesso_da_fila(usuario, ambiente, login, senha_hash)
        disparar_fila(tribunal_do_ambiente(ambiente))
    if entraram:
        logger.info('%s processo(s) na fila de sincronização (usuário #%s, ambiente #%s).', entraram, usuario.pk, ambiente.pk)
    return entraram


def disparar_fila(tribunal, espera=0):
    from .tasks import sincronizar_fila

    transaction.on_commit(lambda: sincronizar_fila.apply_async((tribunal,), countdown=espera))


def _proximo(pendentes, atendidos, excluidos):
    """Rodízio entre os usuários (pares usuário/ambiente): o atendido há mais tempo vem primeiro; entre os
    nunca atendidos nesta execução, o que tem o processo mais antigo na fila. Devolve o processo ou None."""
    pares = {}
    for pk, usuario_id, ambiente_id, desde in pendentes.order_by('na_fila_desde', 'pk').values_list(
            'pk', 'usuario_id', 'ambiente_id', 'na_fila_desde'):
        par = (usuario_id, ambiente_id)
        if par not in excluidos and par not in pares:
            pares[par] = (atendidos.get(par, -1), desde, pk)
    if not pares:
        return None
    par = min(pares, key=lambda p: pares[p][:2])
    return m.Processo.objects.select_related('usuario', 'ambiente__sistema').get(pk=pares[par][2])


def processar_fila(tribunal):
    """Sincroniza, um por vez, os processos na fila do tribunal (tarefa judicial.sincronizar_fila).

    Uma execução por tribunal: tribunais diferentes andam em paralelo, porque a vez das requisições
    também é por tribunal (judicial.limitador). Os usuários são atendidos em rodízio, e o intervalo
    MNI_FILA_INTERVALO vale para o tribunal inteiro. Outra execução disparada no meio sai na hora, e os
    processos que ela traria são vistos por esta, que relê a fila a cada volta.
    """
    from . import limitador

    trava = f'mni:fila:trava:{tribunal}'
    if not cache.add(trava, True, TRAVA_FILA_TTL):
        return
    pendentes = m.Processo.objects.filter(ambiente_id__in=_ambientes_do_tribunal(tribunal), na_fila_desde__isnull=False)
    atendidos, excluidos = {}, set()  # par -> ordem do último atendimento; pares sem acesso nesta execução
    sincronizados = vez = 0
    try:
        while True:
            cache.touch(trava, TRAVA_FILA_TTL)
            registro = _proximo(pendentes, atendidos, excluidos)
            if registro is None:
                return
            par = (registro.usuario_id, registro.ambiente_id)
            acesso = acesso_da_fila(*par)
            if acesso is None:  # sem o acesso do usuário: os processos dele esperam a próxima consulta de avisos
                logger.info('Fila %s: sem o acesso do usuário #%s (ambiente #%s); os processos dele ficam na fila.',
                            tribunal, *par)
                excluidos.add(par)
                continue
            vez += 1
            atendidos[par] = vez
            m.Processo.objects.filter(pk=registro.pk).update(na_fila_desde=None)
            if recente(registro):  # sincronizado por uma tela depois de entrar na fila
                continue
            login, senha_hash = acesso
            try:
                with limitador.segundo_plano(), sem_montar():  # a tela tem prioridade sobre a fila
                    resultado = acessar(registro.usuario, registro.ambiente, login, senha_hash, registro.numero,
                                        espera=0).resultado
            except mni.ErroMNI as exc:
                logger.warning('Fila %s: processo #%s não sincronizado: %s', tribunal, registro.pk, exc)
            except Exception:
                logger.exception('Fila %s: falha ao sincronizar o processo #%s', tribunal, registro.pk)
            else:
                if mni.falha_de_autenticacao(resultado):
                    logger.warning('Fila %s: senha recusada (usuário #%s); os processos dele ficam na fila.',
                                   tribunal, par[0])
                    esquecer_acesso_da_fila(par[0], [par[1]])
                    excluidos.add(par)
                    continue
                sincronizados += 1
            sleep(settings.MNI_FILA_INTERVALO)  # nunca um processo logo atrás do outro no mesmo tribunal
    finally:
        cache.delete(trava)
        if sincronizados:
            logger.info('Fila %s: %s processo(s) sincronizado(s).', tribunal, sincronizados)
        # Processo posto na fila entre a última leitura e a liberação da trava: outra volta, se houver acesso.
        if any(acesso_da_fila(u, a) is not None for u, a in set(pendentes.values_list('usuario_id', 'ambiente_id'))):
            disparar_fila(tribunal, espera=settings.MNI_FILA_INTERVALO)


def gravar_hashes(registro, alteracao):
    """Hashes capturados depois da primeira sincronização: só dos conjuntos gravados há menos de CAPTURA_VALIDADE.

    O hash é do estado atual no tribunal, e os dados gravados são do instante da consulta. Se a captura demorou (a
    vez do tribunal, no segundo plano, pode levar minutos), algo juntado nesse meio entraria no hash sem estar no
    banco e nunca seria baixado (judicial/docs/0024). Sem o hash, o próximo acesso sincroniza o conjunto de novo.
    Relê o processo: uma sincronização feita depois da tarefa ser agendada pode ter mudado as datas.
    """
    agora = timezone.now()
    with transaction.atomic():
        registro = m.Processo.objects.select_for_update().filter(pk=registro.pk).first()
        if registro is None:
            return
        campos = {}
        for conjunto, valor in alteracao.hashes.items():
            gravado_em = getattr(registro, CAMPO_SINCRONIZADO[conjunto])
            if gravado_em is None or getattr(registro, CAMPO_HASH[conjunto]):
                continue  # conjunto nunca gravado, ou já com hash (de uma verificação mais nova)
            if (agora - gravado_em).total_seconds() > CAPTURA_VALIDADE:
                logger.info('Hash de %s do processo #%s descartado: capturado %.0f s depois da gravação.',
                            conjunto, registro.pk, (agora - gravado_em).total_seconds())
                continue
            campos[CAMPO_HASH[conjunto]] = valor
        if campos:
            campos.update(verificado_em=agora, algoritmo_hash=alteracao.algoritmo)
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
        registro.sincronizado_em = agora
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


def _orgao_do_aviso(ambiente, orgao):
    """Órgão julgador de um aviso. O órgão é do ambiente, compartilhado por todos os usuários, e o do aviso é parcial
    (em geral sem o colegiado): um órgão já gravado só recebe os campos que lhe faltam, nunca perde os que tem."""
    if orgao is None or not orgao.codigo:
        return None
    colegiado = _orgao_do_aviso(ambiente, orgao.colegiado)
    valores = {'nome': orgao.nome[:255], 'instancia': orgao.instancia[:4],
               'codigo_localidade': orgao.codigo_localidade[:20],
               'codigo_municipio_ibge': orgao.codigo_municipio_ibge[:7], 'colegiado': colegiado}
    registro, criado = m.OrgaoJulgador.objects.get_or_create(ambiente=ambiente, codigo=orgao.codigo[:50],
                                                             defaults=valores)
    if not criado:
        faltando = [campo for campo, valor in valores.items() if valor not in (None, '') and not getattr(registro, campo)]
        for campo in faltando:
            setattr(registro, campo, valores[campo])
        if faltando:
            registro.save(update_fields=faltando)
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
