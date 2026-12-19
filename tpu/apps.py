from django.apps import AppConfig


class TpuConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'tpu'
    verbose_name = 'TPU do CNJ (tabelas processuais)'

    def ready(self):
        from django.db.models.signals import post_migrate

        from .semente import ao_migrar

        # Banco novo já sai com a TPU da semente, sem acesso ao CNJ (docs/0002).
        post_migrate.connect(ao_migrar, sender=self, dispatch_uid='tpu.semente')
