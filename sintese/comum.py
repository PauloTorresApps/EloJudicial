"""Utilidades do módulo: registros imutáveis e estimativa de tokens.

Escritas idempotentes (regra R6) usam o próprio `Modelo.objects.get_or_create(..., defaults=...)`, sobre
uma restrição de unicidade: ele cria dentro de um atomic e, se outro worker criou o mesmo registro antes
(IntegrityError), devolve o existente.
"""

import math
import re

from django.db import models


class RegistroImutavel(Exception):
    """Tentativa de alterar uma saída da LLM ou uma decisão do usuário (regra R4): crie uma nova versão."""


class ImutavelQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise RegistroImutavel(f'{self.model.__name__} não pode ser alterado: crie uma nova versão.')

    def bulk_update(self, *args, **kwargs):
        self.update()


class Imutavel(models.Model):
    """Modelo que só aceita inclusão. Apagar continua possível (CASCADE do usuário; decisão D3 do plano)."""

    objects = ImutavelQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RegistroImutavel(f'{type(self).__name__} não pode ser alterado: crie uma nova versão.')
        super().save(*args, **kwargs)


def numero_exibido(evento, sequencia):
    """'evento.sequência' (ex.: 24.1), como as telas mostram; '?' sem evento."""
    if evento is None:
        return '?'
    return f'{evento}.{sequencia}' if sequencia else str(evento)


# Provisório: os tokenizadores usuais ficam perto de 4 caracteres por token em português. Com 3, a
# estimativa sobra, o que é o lado seguro para o orçamento. Calibrar com Geracao.tokens_entrada.
CARACTERES_POR_TOKEN = 3


def estimar_tokens(texto):
    """Estimativa conservadora (para mais) dos tokens de um texto, sem tokenizador."""
    return math.ceil(len(texto or '') / CARACTERES_POR_TOKEN)


_PREFIXO_DOC = re.compile(r'^\[?doc:', re.IGNORECASE)


def identificador(referencia):
    """O id_documento de uma citação '[doc:<id>]', 'doc:<id>' ou '<id>' feita pela LLM."""
    return _PREFIXO_DOC.sub('', referencia.strip()).rstrip(']').strip()
