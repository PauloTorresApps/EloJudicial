from django.apps import AppConfig


class IngestaoConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'ingestao'
    verbose_name = 'Ingestão de documentos'

    def ready(self):
        from django.db.models.signals import post_migrate

        from . import acesso, models  # noqa: F401  (sinais: acesso ao sair; arquivos ao apagar)
        from .tipos_marcados import ao_migrar

        # A cada migrate, a lista de tipos marcados de cada sistema segue dados/tipos_marcados.toml (docs/0026).
        post_migrate.connect(ao_migrar, sender=self, dispatch_uid='ingestao.tipos_marcados')
