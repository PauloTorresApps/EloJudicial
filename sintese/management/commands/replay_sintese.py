"""Refaz uma execução da síntese com o retrato dos perfis gravado nela (planos/sintese.md, S10.3; sintese/docs/0032).

    manage.py replay_sintese 212          # prepara, mostra a estimativa e pergunta antes de gastar
    manage.py replay_sintese 212 --sim    # aprova a estimativa sem perguntar

A nova execução tem a mesma síntese (dono e processo) e a mesma perspectiva, com os perfis congelados da original,
não os de hoje; a preparação lê os documentos atuais do processo (avisa se o índice mudou). As análises das peças
que não mudaram vêm do cache do dono; ligação e redação pagam de novo, no orçamento do dono. Não aprovada, a nova
execução é descartada.
"""

from django.core.management.base import BaseCommand, CommandError

from sintese import execucao as fluxo
from sintese import llm, tasks
from sintese.models import Execucao


class Command(BaseCommand):
    help = 'Refaz uma execução da síntese com o retrato dos perfis gravado nela (replay).'

    def add_arguments(self, parser):
        parser.add_argument('execucao', type=int, help='O número da execução a refazer.')
        parser.add_argument('--sim', action='store_true', help='Aprova a estimativa de custo sem perguntar.')

    def handle(self, *args, execucao, sim=False, **opcoes):
        original = Execucao.objects.select_related('sintese').filter(pk=execucao).first()
        if original is None:
            raise CommandError(f'Execução #{execucao} não encontrada.')
        try:
            nova = fluxo.nova_reexecucao(original)
        except fluxo.ExecucaoRecusada as exc:
            raise CommandError(str(exc)) from None
        self.stdout.write(f'Execução #{nova.pk}: replay da #{original.pk}, com os perfis dela. Preparando...')
        nova = fluxo.preparar(nova)  # só banco e regras, sem o modelo
        if nova.estado != Execucao.Estado.PREPARADA:
            motivo = nova.transicoes.order_by('-pk').values_list('motivo', flat=True).first() or ''
            raise CommandError(f'A preparação da #{nova.pk} não terminou ({nova.get_estado_display()}). {motivo}'.strip())
        if nova.indice_sha256 != original.indice_sha256:
            self.stdout.write(self.style.WARNING(
                f'O índice do processo mudou desde a #{original.pk} (documentos, eventos ou partes): a comparação '
                'entre as duas não é exata.'))
        estimativa = llm.estimar_execucao(nova)
        self.stdout.write(f'Estimativa (para mais): US$ {estimativa.total:.4f}; {estimativa.unidades} trecho(s) a '
                          f'analisar, {estimativa.no_cache} já no cache; {estimativa.fases} fase(s).')
        if not sim and input('Aprovar e gerar? [s/N] ').strip().lower() not in ('s', 'sim'):
            fluxo.descartar_preparada(nova, f'replay da execução #{original.pk} não aprovado')
            self.stdout.write(f'Execução #{nova.pk} descartada; nada foi gasto.')
            return
        tasks.aprovar_replay(nova)
        self.stdout.write(self.style.SUCCESS(f'Execução #{nova.pk} na fila. Acompanhe na tela da execução ou com '
                                             'estatisticas_sintese.'))
