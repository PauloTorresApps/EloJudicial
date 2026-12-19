from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'core'

    def ready(self):
        from django.db.models.signals import pre_migrate

        from . import seguranca  # noqa: F401  (registra o receptor de login recusado)
        from .consolidacao import ao_pre_migrar

        # Banco que não passou pela etapa 1 da consolidação das migrações é recusado antes de migrar (docs/0005).
        pre_migrate.connect(ao_pre_migrar, sender=self, dispatch_uid='core.consolidacao')
