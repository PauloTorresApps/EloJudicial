"""Limites de tempo das tarefas da síntese (planos/sintese.md, S10.5), em SINTESE['LIMITES']."""
from django.conf import settings
from django.test import SimpleTestCase

from sintese import execucao as fluxo
from sintese import tasks

TAREFAS = [tasks.preparar_execucao, tasks.ordenar_evento, tasks.mapear_unidade, tasks.vincular_execucao, tasks.vincular_peca,
           tasks.consolidar_execucao, tasks.consolidar_fase, tasks.montar_linha_do_tempo]


class Limites(SimpleTestCase):
    def test_toda_tarefa_tem_limite_abaixo_do_broker_e_acima_do_openrouter(self):
        broker = settings.CELERY_BROKER_TRANSPORT_OPTIONS['visibility_timeout']
        configuradas = {nome for nome in settings.SINTESE['LIMITES'] if nome.islower()}
        self.assertEqual(configuradas, {t.name.removeprefix('sintese.') for t in TAREFAS})
        for tarefa in TAREFAS:
            with self.subTest(tarefa.name):
                self.assertGreater(tarefa.soft_time_limit, settings.OPENROUTER_TIMEOUT)
                self.assertGreater(tarefa.time_limit, tarefa.soft_time_limit)
                self.assertLess(tarefa.time_limit, broker)

    def test_execucao_parada_so_depois_da_tarefa_mais_longa(self):
        mais_longa = max(t.time_limit for t in TAREFAS)
        self.assertGreater(fluxo.sem_andamento().total_seconds(), mais_longa)
        self.assertLess(fluxo.sem_andamento().total_seconds(),
                        settings.CELERY_BROKER_TRANSPORT_OPTIONS['visibility_timeout'])

    def test_os_limites_vem_da_configuracao(self):
        self.assertEqual(tasks.mapear_unidade.soft_time_limit, settings.SINTESE['LIMITES']['mapear_unidade'])
        self.assertEqual(tasks.limites('consolidar_fase')['time_limit'],
                         settings.SINTESE['LIMITES']['consolidar_fase'] + settings.SINTESE['LIMITES']['MARGEM_S'])
