"""Catálogo de modelos: cópia local do GET /models do OpenRouter e consulta dos provedores de cada modelo."""

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timezone as tz

from django.db import transaction
from django.utils import timezone

from . import cliente
from .models import Modelo, Perfil

logger = logging.getLogger('openrouter')


@dataclass
class ResultadoSincronizacao:
    novos: int = 0
    atualizados: int = 0
    retirados: int = 0  # saíram do catálogo do OpenRouter
    perfis_afetados: list = field(default_factory=list)  # perfis ativos cujo modelo principal saiu

    def __str__(self):
        texto = f'{self.novos} modelos novos, {self.atualizados} atualizados, {self.retirados} fora do catálogo'
        if self.perfis_afetados:
            texto += '. Perfis com o modelo principal fora do catálogo: ' + ', '.join(self.perfis_afetados)
        return texto + '.'


def sincronizar_modelos():
    """Copia o catálogo do OpenRouter (modelos de texto e de embeddings); marca os que saíram dele.

    Não habilita nem desabilita nada: a liberação de uso é decisão da administração.
    """
    itens = cliente.listar_modelos()
    try:
        itens += cliente.listar_modelos_de_embeddings()
    except cliente.ErroOpenRouter as exc:  # o catálogo de texto basta; embeddings é complemento
        logger.warning('catálogo de embeddings não obtido: %s', exc)

    agora = timezone.now()
    modelos = {}  # por identificador: o primeiro vence, se a API repetir
    for item in itens:
        if item.get('id') and item['id'] not in modelos:
            modelos[item['id']] = Modelo(identificador=item['id'], disponivel=True, sincronizado_em=agora,
                                         criado_em=agora, atualizado_em=agora, **_campos(item))
    with transaction.atomic():
        existentes = set(Modelo.objects.values_list('identificador', flat=True))
        # Um só INSERT ... ON CONFLICT: atualiza os dados do OpenRouter e preserva a liberação (habilitado).
        Modelo.objects.bulk_create(
            modelos.values(), batch_size=200, update_conflicts=True, unique_fields=['identificador'],
            update_fields=[*CAMPOS_DO_CATALOGO, 'disponivel', 'sincronizado_em', 'atualizado_em'],
        )
        vistos = modelos.keys()
        resultado = ResultadoSincronizacao(novos=len(vistos - existentes), atualizados=len(vistos & existentes))
        resultado.retirados = (Modelo.objects.filter(disponivel=True).exclude(identificador__in=list(vistos))
                               .update(disponivel=False, sincronizado_em=agora))
    resultado.perfis_afetados = list(
        Perfil.objects.filter(ativo=True, modelo__disponivel=False).values_list('chave', flat=True)
    )
    logger.info('catálogo do OpenRouter sincronizado: %s', resultado)
    return resultado


def atualizar_provedores(modelo):
    """Consulta os provedores (endpoints) que servem o modelo e guarda a lista no próprio modelo."""
    modelo.provedores = cliente.endpoints_do_modelo(modelo.identificador).get('endpoints') or []
    modelo.provedores_atualizados_em = timezone.now()
    modelo.save(update_fields=['provedores', 'provedores_atualizados_em', 'atualizado_em'])
    return modelo.provedores


def _campos(item):
    arquitetura = item.get('architecture') or {}
    preco = item.get('pricing') or {}
    top = item.get('top_provider') or {}
    return {
        'slug_canonico': item.get('canonical_slug') or '',
        'nome': (item.get('name') or item['id'])[:200],
        'descricao': item.get('description') or '',
        'contexto': cliente.inteiro(item.get('context_length')),
        'max_tokens_saida': cliente.inteiro(top.get('max_completion_tokens')),
        'modalidade': arquitetura.get('modality') or '',
        'modalidades_entrada': arquitetura.get('input_modalities') or [],
        'modalidades_saida': arquitetura.get('output_modalities') or [],
        'parametros_suportados': item.get('supported_parameters') or [],
        'preco_entrada': _preco(preco.get('prompt')),
        'preco_saida': _preco(preco.get('completion')),
        'preco_requisicao': _preco(preco.get('request')),
        'preco_imagem': _preco(preco.get('image')),
        'moderado': bool(top.get('is_moderated')),
        'publicado_em': datetime.fromtimestamp(item['created'], tz.utc) if item.get('created') else None,
        'expira_em': _data(item.get('expiration_date')),
        'dados': item,
    }


def _preco(valor):
    """Preço em USD; negativo (preço variável, como o do openrouter/auto) fica sem valor."""
    numero = cliente.decimal(valor)
    return numero if numero is not None and numero >= 0 else None


def _data(valor):
    try:
        return date.fromisoformat(str(valor)[:10]) if valor else None
    except ValueError:
        return None


# Campos copiados do OpenRouter, atualizados a cada sincronização (os demais são do EloJudicial).
CAMPOS_DO_CATALOGO = list(_campos({'id': '-'}))
