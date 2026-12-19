from django.apps import AppConfig


class JudicialConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'judicial'
    verbose_name = 'Sistemas judiciais'

    def ready(self):
        from django.db.models.signals import post_migrate

        from . import senhas  # noqa: F401  (registra o sinal que limpa as senhas ao sair)
        from .sistemas_padrao import ao_migrar

        # A cada migrate, os sistemas e ambientes de dados/sistemas.toml são cadastrados (docs/0026).
        post_migrate.connect(ao_migrar, sender=self, dispatch_uid='judicial.sistemas_padrao')
