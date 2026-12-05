from functools import wraps

from django.http import Http404
from django.shortcuts import render

from .execucao import habilitado


def exige_habilitado(view):
    """Com o módulo desligado (SINTESE_HABILITADO), as telas da síntese não existem: 404."""
    @wraps(view)
    def _view(request, *args, **kwargs):
        if not habilitado():
            raise Http404
        return view(request, *args, **kwargs)
    return _view


@exige_habilitado
def sinteses(request):
    return render(request, 'sintese/sinteses.html')
