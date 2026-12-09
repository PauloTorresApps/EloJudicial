from .models import Ambiente, Preferencia


def ambiente_padrao(usuario):
    """Ambiente padrão do usuário, se ainda estiver ativo (ambiente e sistema)."""
    if not usuario.is_authenticated:
        return None
    return Ambiente.objects.ativos().filter(
        pk=Preferencia.objects.filter(usuario=usuario).values('ambiente_padrao')[:1],
    ).first()


def definir_ambiente_padrao(usuario, ambiente):
    Preferencia.objects.update_or_create(usuario=usuario, defaults={'ambiente_padrao': ambiente})


def avisos_todos_prazos(usuario):
    """Posição do toggle "todos os prazos" do Painel (padrão: ligado, judicial/docs/0012)."""
    return not Preferencia.objects.filter(usuario=usuario, avisos_todos_prazos=False).exists()


def definir_avisos_todos_prazos(usuario, valor):
    Preferencia.objects.update_or_create(usuario=usuario, defaults={'avisos_todos_prazos': bool(valor)})
