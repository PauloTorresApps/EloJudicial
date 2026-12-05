"""Cria os perfis de IA da síntese (sintese/docs/0008), com os prompts iniciais de sintese/prompts_padrao.

    manage.py criar_perfis_sintese --mapear openai/gpt-6-luna --vincular openai/gpt-6-luna \\
        --consolidar openai/gpt-6-luna --narrar openai/gpt-6-luna

Não altera perfis que já existem: depois de criados, eles são ajustados no admin (openrouter/docs/0002).
"""

from django.core.management.base import BaseCommand, CommandError

from sintese import llm


class Command(BaseCommand):
    help = 'Cria os perfis de IA da síntese de processos que ainda não existem.'

    def add_arguments(self, parser):
        for etapa, chave in {**llm.PERFIS, **llm.PERFIS_OPCIONAIS}.items():
            opcional = ' (opcional)' if etapa in llm.PERFIS_OPCIONAIS else ''
            parser.add_argument(f'--{etapa.replace("_", "-")}', dest=etapa, metavar='MODELO',
                                help=f'Modelo do perfil {chave}{opcional}.')

    def handle(self, *args, **opcoes):
        try:
            resultado = llm.criar_perfis({etapa: opcoes[etapa] for etapa in {**llm.PERFIS, **llm.PERFIS_OPCIONAIS}})
        except llm.ConfiguracaoInvalida as exc:
            raise CommandError(str(exc)) from None
        for chave, criado in resultado.items():
            self.stdout.write(self.style.SUCCESS(f'{chave}: criado.') if criado else f'{chave}: já existe (ajuste no admin).')
