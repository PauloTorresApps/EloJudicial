"""Uso de IA pelo restante do EloJudicial: pede-se pelo perfil, nunca pelo modelo.

    from openrouter.servico import completar
    resposta = completar('resumo', 'Resuma o texto: ...', usuario=request.user, origem='ingestao')
    resposta.texto

Cada chamada fica registrada em Geracao (modelo, provedor, tokens, custo), sem o conteúdo.
A requisição pode levar minutos: em telas, chame de uma tarefa do Celery.

Tarefas longas tiram um retrato da configuração no início e o usam em todas as chamadas
(openrouter/docs/0003): `r = retrato('resumo')`, depois `completar(r, ...)`. Editar o perfil no admin
não muda as chamadas que já começaram.
"""

import hashlib
import json

from dataclasses import dataclass
from time import monotonic

from . import cliente
from .models import Geracao, Modelo, Perfil


class PerfilIndisponivel(cliente.ErroOpenRouter):
    """Perfil inexistente, inativo, ou com o modelo principal não liberado ou fora do catálogo."""


@dataclass
class Resposta:
    texto: str
    mensagem: dict  # a mensagem completa (inclui tool_calls, reasoning etc.)
    geracao: Geracao
    dados: dict  # a resposta bruta do OpenRouter


def obter_perfil(perfil):
    if isinstance(perfil, Perfil):
        return perfil
    try:
        perfil = Perfil.objects.select_related('modelo').get(chave=perfil)
    except Perfil.DoesNotExist:
        raise PerfilIndisponivel(f'Perfil de IA "{perfil}" não cadastrado.') from None
    return perfil


def retrato(perfil):
    """A configuração efetiva do perfil, como dict serializável em JSON (openrouter/docs/0003).

    Só o que vai na requisição (sem preços, que mudam sem mudar o comportamento). Falha com
    PerfilIndisponivel se o perfil não puder ser usado agora.
    """
    perfil = obter_perfil(perfil)
    if not perfil.ativo:
        raise PerfilIndisponivel(f'Perfil de IA "{perfil.chave}" está inativo.')
    if not perfil.modelo.utilizavel:
        raise PerfilIndisponivel(f'O modelo {perfil.modelo} do perfil "{perfil.chave}" não está liberado '
                                 'ou saiu do catálogo do OpenRouter.')
    return {
        'perfil_id': perfil.pk,
        'chave': perfil.chave,
        'modelo': perfil.modelo.identificador,
        'reservas': [r.modelo.identificador for r in perfil.reservas.select_related('modelo') if r.modelo.utilizavel],
        'prompt_sistema': perfil.prompt_sistema,
        'temperatura': float(perfil.temperatura) if perfil.temperatura is not None else None,
        'max_tokens': perfil.max_tokens,
        'parametros_extras': dict(perfil.parametros_extras or {}),
        'provider': perfil.preferencias_de_provedor(),
    }


def hash_do_retrato(configuracao):
    """SHA-256 do retrato (JSON canônico, sem o id do perfil): muda quando a configuração muda."""
    canonico = {k: v for k, v in configuracao.items() if k != 'perfil_id'}
    return hashlib.sha256(json.dumps(canonico, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


def _configuracao(perfil):
    """Retrato pronto (dict) ou perfil/chave, de que se tira o retrato agora."""
    if isinstance(perfil, dict):
        # O retrato vale como foi tirado, mas a administração ainda pode bloquear um modelo no meio do caminho.
        if not Modelo.objects.utilizaveis().filter(identificador=perfil['modelo']).exists():
            raise PerfilIndisponivel(f'O modelo {perfil["modelo"]} do perfil "{perfil["chave"]}" não está mais '
                                     'liberado ou saiu do catálogo do OpenRouter.')
        return perfil
    return retrato(perfil)


def montar_corpo(perfil, mensagens, **parametros):
    """Corpo do POST /chat/completions para o perfil (ou o seu retrato). `parametros` sobrepõem os do perfil."""
    configuracao = _configuracao(perfil)
    if isinstance(mensagens, str):
        mensagens = [{'role': 'user', 'content': mensagens}]
    if configuracao['prompt_sistema']:
        mensagens = [{'role': 'system', 'content': configuracao['prompt_sistema']}, *mensagens]

    corpo = {'model': configuracao['modelo'], 'messages': list(mensagens)}
    if configuracao['reservas']:
        corpo['models'] = [configuracao['modelo'], *configuracao['reservas']]
    if configuracao['temperatura'] is not None:
        corpo['temperature'] = configuracao['temperatura']
    if configuracao['max_tokens']:
        corpo['max_tokens'] = configuracao['max_tokens']
    if configuracao['provider']:
        corpo['provider'] = dict(configuracao['provider'])
    corpo.update(configuracao['parametros_extras'])
    corpo.update(parametros)
    return corpo


def completar(perfil, mensagens, *, usuario=None, origem='', timeout=None, **parametros):
    """Envia `mensagens` (texto ou lista no formato da OpenAI) ao modelo do perfil e registra a geração.

    `perfil`: o Perfil, a chave dele ou um retrato (retrato()). `parametros` vão direto para a requisição
    (ex.: response_format, tools, max_tokens) e sobrepõem os do perfil. Falha com cliente.ErroOpenRouter
    (PerfilIndisponivel se o perfil não puder ser usado).
    """
    configuracao = _configuracao(perfil)
    corpo = montar_corpo(configuracao, mensagens, **parametros)
    perfil_id = configuracao['perfil_id'] if Perfil.objects.filter(pk=configuracao['perfil_id']).exists() else None
    geracao = Geracao(perfil_id=perfil_id, usuario=usuario if getattr(usuario, 'pk', None) else None,
                      origem=origem[:100], modelo_solicitado=corpo['model'])
    inicio = monotonic()
    try:
        dados = cliente.completar_chat(corpo, timeout=timeout)
    except cliente.ErroOpenRouter as exc:
        geracao.sucesso, geracao.erro = False, str(exc)
        raise
    else:
        escolha = (dados.get('choices') or [{}])[0]
        _preencher(geracao, dados, escolha)
    finally:
        geracao.duracao_ms = int((monotonic() - inicio) * 1000)
        geracao.save()
    mensagem = escolha.get('message') or {}
    return Resposta(texto=mensagem.get('content') or '', mensagem=mensagem, geracao=geracao, dados=dados)


def atualizar_estatisticas(geracao):
    """Completa a geração com os dados do GET /generation (provedor, tokens nativos, custo final)."""
    if not geracao.id_geracao:
        raise cliente.ErroOpenRouter('Geração sem id do OpenRouter.')
    dados = cliente.geracao(geracao.id_geracao)
    geracao.modelo_usado = dados.get('model') or geracao.modelo_usado
    geracao.provedor = dados.get('provider_name') or geracao.provedor
    geracao.tokens_entrada = cliente.inteiro(dados.get('native_tokens_prompt'), geracao.tokens_entrada)
    geracao.tokens_saida = cliente.inteiro(dados.get('native_tokens_completion'), geracao.tokens_saida)
    geracao.tokens_raciocinio = cliente.inteiro(dados.get('native_tokens_reasoning'), geracao.tokens_raciocinio)
    geracao.custo = cliente.decimal(dados.get('total_cost'), geracao.custo)
    geracao.motivo_fim = (dados.get('finish_reason') or geracao.motivo_fim)[:50]
    geracao.save()
    return geracao


def _preencher(geracao, dados, escolha):
    uso = dados.get('usage') or {}
    geracao.id_geracao = (dados.get('id') or '')[:100]
    geracao.modelo_usado = (dados.get('model') or '')[:200]
    geracao.provedor = (dados.get('provider') or '')[:100]
    geracao.tokens_entrada = cliente.inteiro(uso.get('prompt_tokens'))
    geracao.tokens_saida = cliente.inteiro(uso.get('completion_tokens'))
    geracao.tokens_raciocinio = cliente.inteiro((uso.get('completion_tokens_details') or {}).get('reasoning_tokens'))
    geracao.custo = cliente.decimal(uso.get('cost'))
    geracao.motivo_fim = (escolha.get('finish_reason') or '')[:50]

