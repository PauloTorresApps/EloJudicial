"""Atualização da TPU guardada a partir do SGT do CNJ (tpu/docs/0001).

- sincronizar(): consulta a versão publicada; se mudou (ou forcar=True), baixa as três tabelas inteiras e os
  complementos, quatro requisições, e grava tudo numa transação. Roda em segundo plano (tarefa tpu.sincronizar).
- consultar_ficha(): a ficha completa de um item, pedida ao CNJ só quando alguém precisa dela e guardada; só é
  pedida de novo depois que a TPU muda de versão.
"""

import logging
from datetime import timedelta

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from . import arvore, sgt
from .models import Complemento, Item, Sincronizacao, Tabela

logger = logging.getLogger('tpu.sincronizacao')

TRAVA = 'tpu:sincronizando'
TRAVA_TTL = 30 * 60  # segundos: uma sincronização travada libera a próxima sozinha
# Uma tabela que volta com menos da metade dos itens guardados é tratada como resposta quebrada: nada é gravado.
PROPORCAO_MINIMA = 0.5


class SincronizacaoEmAndamento(Exception):
    """Já há uma sincronização com o CNJ em andamento."""


def versao_guardada():
    """A versão da TPU da última sincronização concluída (ou None, só com a carga inicial)."""
    return (Sincronizacao.objects.filter(situacao__in=[Sincronizacao.Situacao.CONCLUIDA,
                                                       Sincronizacao.Situacao.SEM_MUDANCA], versao__isnull=False)
            .order_by('-iniciada_em').values_list('versao', flat=True).first())


def iniciar(usuario=None, forcar=False) -> Sincronizacao:
    """Registra a sincronização pedida no admin e a põe na fila (tarefa tpu.sincronizar)."""
    from .tasks import sincronizar as tarefa

    recente = timezone.now() - timedelta(seconds=TRAVA_TTL)  # uma tarefa que morreu não prende a próxima para sempre
    if Sincronizacao.objects.filter(situacao=Sincronizacao.Situacao.ANDAMENTO, iniciada_em__gte=recente).exists():
        raise SincronizacaoEmAndamento('Já há uma atualização da TPU em andamento.')
    registro = Sincronizacao.objects.create(usuario=usuario if getattr(usuario, 'pk', None) else None, forcada=forcar)
    transaction.on_commit(lambda: tarefa.apply_async((registro.pk,)))
    return registro


def sincronizar(registro: Sincronizacao | None = None, forcar=False) -> Sincronizacao:
    """Executa a sincronização (no worker). Devolve o registro, já com a situação final."""
    from judicial import limitador

    registro = registro or Sincronizacao.objects.create(forcada=forcar)
    forcar = forcar or registro.forcada
    if not cache.add(TRAVA, registro.pk, TRAVA_TTL):
        return _encerrar(registro, Sincronizacao.Situacao.FALHA, erro='Já havia outra atualização da TPU em andamento.')
    try:
        with limitador.segundo_plano():  # cede a vez às telas, como a fila dos tribunais
            versao = sgt.data_ultima_versao()
            registro.versao = versao
            if not forcar and versao == versao_guardada():
                return _encerrar(registro, Sincronizacao.Situacao.SEM_MUDANCA)
            tabelas = {tabela: sgt.tabela_inteira(tabela) for tabela in Tabela.values}
            complementos = sgt.complementos()
        _conferir(tabelas)
        contagens = _gravar(tabelas, complementos, versao)
    except (sgt.ErroSGT, ErroDeConteudo) as exc:
        logger.warning('TPU não atualizada: %s', exc)
        return _encerrar(registro, Sincronizacao.Situacao.FALHA, erro=str(exc))
    except Exception as exc:
        logger.exception('Falha ao atualizar a TPU')
        return _encerrar(registro, Sincronizacao.Situacao.FALHA, erro=f'Erro inesperado: {exc.__class__.__name__}')
    finally:
        if cache.get(TRAVA) == registro.pk:
            cache.delete(TRAVA)
    registro.contagens = contagens
    arvore.limpar()
    return _encerrar(registro, Sincronizacao.Situacao.CONCLUIDA)


class ErroDeConteudo(Exception):
    """A resposta do SGT veio, mas não parece a TPU inteira."""


def _conferir(tabelas):
    for tabela, itens in tabelas.items():
        guardados = Item.objects.filter(tabela=tabela, removido_em__isnull=True).count()
        if not itens:
            raise ErroDeConteudo(f'O SGT não devolveu nenhum item da tabela de {Tabela(tabela).label.lower()}.')
        if guardados and len(itens) < guardados * PROPORCAO_MINIMA:
            raise ErroDeConteudo(f'O SGT devolveu só {len(itens)} itens da tabela de {Tabela(tabela).label.lower()}, '
                                 f'e há {guardados} guardados. Nada foi alterado.')


@transaction.atomic
def _gravar(tabelas, complementos, versao):
    agora = timezone.now()
    contagens = {}
    for tabela, itens in tabelas.items():
        existentes = {i.codigo: i for i in Item.objects.filter(tabela=tabela)}
        novos, alterados = [], []
        for dado in itens:
            item = existentes.get(dado.codigo)
            if item is None:
                novos.append(Item(tabela=tabela, codigo=dado.codigo, codigo_pai=dado.codigo_pai, nome=dado.nome[:500],
                                  glossario=dado.glossario))
                continue
            valores = {'codigo_pai': dado.codigo_pai, 'nome': dado.nome[:500], 'glossario': dado.glossario,
                       'removido_em': None}
            if any(getattr(item, campo) != valor for campo, valor in valores.items()):
                for campo, valor in valores.items():
                    setattr(item, campo, valor)
                item.atualizado_em = agora
                alterados.append(item)
        Item.objects.bulk_create(novos, batch_size=1000)
        Item.objects.bulk_update(alterados, ['codigo_pai', 'nome', 'glossario', 'removido_em', 'atualizado_em'],
                                 batch_size=1000)
        vieram = {dado.codigo for dado in itens}
        removidos = (Item.objects.filter(tabela=tabela, removido_em__isnull=True).exclude(codigo__in=vieram)
                     .update(removido_em=agora))
        contagens[tabela] = {'total': len(itens), 'novos': len(novos), 'alterados': len(alterados),
                             'removidos': removidos}
    contagens['complementos'] = _gravar_complementos(complementos, versao, agora)
    return contagens


def _gravar_complementos(complementos, versao, agora):
    Complemento.objects.all().delete()
    Complemento.objects.bulk_create([
        Complemento(seq_complemento=c.seq_complemento, seq_tipo_complemento=c.seq_tipo_complemento,
                    descricao=c.descricao[:255], observacao=c.observacao, valores=c.valores,
                    movimentos=sorted({int(m['cod_item']) for m in c.movimentos}))
        for c in complementos
    ])
    # Os movimentos ligados a um complemento vêm com a ficha completa: ela é guardada sem custar requisições.
    fichas = {int(m['cod_item']): m for c in complementos for m in c.movimentos}
    itens = list(Item.objects.filter(tabela=Tabela.MOVIMENTOS, codigo__in=fichas))
    for item in itens:
        _aplicar_ficha(item, fichas[item.codigo], versao, agora)
    Item.objects.bulk_update(itens, ['situacao', 'dispositivo_legal', 'artigo', 'texto', 'glossario', 'ficha',
                                     'ficha_versao_tpu', 'ficha_consultada_em'], batch_size=500)
    return {'total': len(complementos), 'fichas_de_movimentos': len(itens)}


def _aplicar_ficha(item, dados, versao, agora):
    for campo, valor in sgt.colunas_da_ficha(dados).items():
        setattr(item, campo, valor[:255] if campo in ('dispositivo_legal', 'artigo') else valor)
    item.ficha = {chave: valor for chave, valor in dados.items() if chave not in ('glossario', 'dscGlossario')}
    item.ficha_versao_tpu = versao
    item.ficha_consultada_em = agora


def _encerrar(registro, situacao, erro=''):
    registro.situacao = situacao
    registro.erro = erro
    registro.concluida_em = timezone.now()
    registro.save()
    return registro


def ficha_atual(item) -> bool:
    """A ficha guardada é da versão da TPU em uso (não precisa consultar o CNJ de novo)."""
    return item.ficha_consultada_em is not None and item.ficha_versao_tpu == versao_guardada()


def consultar_ficha(item: Item, forcar=False) -> Item:
    """A ficha do item, consultada no CNJ se ainda não estiver guardada para a versão atual da TPU. ErroSGT se falhar."""
    if not forcar and ficha_atual(item):
        return item
    dados = sgt.ficha(item.tabela, item.codigo)
    if not dados:
        raise sgt.ErroSGT(f'O SGT não tem a ficha do código {item.codigo}.')
    _aplicar_ficha(item, dados, versao_guardada(), timezone.now())
    item.save()
    return item
