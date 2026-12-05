from django.core.management.base import BaseCommand, CommandError

from openrouter import catalogo, cliente


class Command(BaseCommand):
    help = 'Sincroniza o catálogo de modelos do OpenRouter (mesmo que o botão do admin).'

    def handle(self, *args, **opcoes):
        try:
            resultado = catalogo.sincronizar_modelos()
        except cliente.ErroOpenRouter as exc:
            raise CommandError(f'Catálogo não sincronizado: {exc}') from exc
        self.stdout.write(self.style.SUCCESS(f'Catálogo sincronizado: {resultado}'))
