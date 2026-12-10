"""{% botao_sintese ambiente_pk numero %}: o botão "Gerar síntese" nas telas do processo e do lote.

As telas do judicial e da ingestão só carregam a tag; não importam nada da síntese. Com o módulo desligado, não
mostra nada. O botão aparece mesmo sem o processo guardado: na tela do processo, a tag roda antes de a consulta
(htmx) guardá-lo, e "Gerar" confere de novo e avisa se ainda faltar a consulta.
"""

from django import template
from django.urls import reverse
from django.utils.http import urlencode

from sintese import fonte
from sintese.execucao import habilitado
from sintese.models import Sintese

register = template.Library()


@register.inclusion_tag('sintese/_botao.html', takes_context=True)
def botao_sintese(context, ambiente_pk, numero):
    request = context.get('request')
    if not habilitado() or request is None or not request.user.is_authenticated:
        return {'mostrar': False}
    try:
        processo_id = fonte.processo_por_numero(request.user, ambiente_pk, numero)
    except fonte.NaoEncontrado:
        processo_id = None
    url_gerar = f"{reverse('sintese:gerar', args=[ambiente_pk, numero])}?{urlencode({'voltar_para': request.path})}"
    return {'mostrar': True, 'url_gerar': url_gerar,
            'sintese': Sintese.objects.filter(usuario=request.user, processo_id=processo_id).first() if processo_id else None,
            'csrf_token': context.get('csrf_token')}
