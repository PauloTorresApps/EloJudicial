"""Chave do processo informada pelo usuário — nunca persistida (judicial/docs/0010).

A chave digitada ao lado do "Atualizar" fica no cache (Redis sem persistência), presa à sessão de
login do usuário, ao ambiente e ao processo, com o prazo da senha (settings.MNI_SENHA_TTL). Assim o
download dos documentos (abrir um documento, ingerir um lote) leva a mesma chave que a consulta,
sem o usuário digitá-la de novo. Ao sair do EloJudicial a sessão muda e a chave deixa de ser achada.
"""

from django.conf import settings
from django.core.cache import cache


def _chave(request, ambiente, numero):
    if not request.session.session_key:
        request.session.save()
    return f'processo:chave:{request.user.pk}:{request.session.session_key}:{ambiente.pk}:{numero}'


def lembrar(request, ambiente, numero, chave):
    """Guarda a chave do processo; vazia, esquece a que havia (o usuário limpou o campo e atualizou)."""
    if chave:
        cache.set(_chave(request, ambiente, numero), chave, settings.MNI_SENHA_TTL)
    else:
        cache.delete(_chave(request, ambiente, numero))


def lembrada(request, ambiente, numero):
    """A chave do processo guardada nesta sessão, ou ''."""
    return cache.get(_chave(request, ambiente, numero)) or ''
