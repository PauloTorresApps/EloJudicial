"""Fundação do módulo (planos/sintese.md, S0): flag, recusa em modo eager, fila e arquitetura."""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from sintese import execucao


def sintese(**valores):
    """settings.SINTESE com os valores trocados (override_settings troca o dicionário inteiro)."""
    return override_settings(SINTESE={**settings.SINTESE, **valores})


class Flag(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user('ana', email='ana@exemplo.com', password='x')
        self.client.force_login(self.user)

    def test_desligado_por_padrao(self):
        """Sem SINTESE_HABILITADO no ambiente, o módulo fica desligado (o dev pode ligá-lo no .env)."""
        import os
        import runpy
        from unittest import mock
        ambiente = {k: v for k, v in os.environ.items() if k != 'SINTESE_HABILITADO'}
        with mock.patch.dict(os.environ, ambiente, clear=True):
            self.assertFalse(runpy.run_module('config.settings')['SINTESE']['HABILITADO'])

    @sintese(HABILITADO=False)
    def test_desligado_as_telas_nao_existem(self):
        self.assertEqual(self.client.get(reverse('sintese:sinteses')).status_code, 404)

    @sintese(HABILITADO=True)
    def test_ligado_a_tela_abre(self):
        self.assertContains(self.client.get(reverse('sintese:sinteses')), 'Sínteses')

    @sintese(HABILITADO=False)
    def test_desligado_nenhuma_execucao(self):
        with self.assertRaisesMessage(execucao.ExecucaoRecusada, 'desligada'):
            execucao.verificar_execucao_permitida()


class ModoEager(TestCase):
    """R15: sem a fila de verdade, a LLM rodaria dentro da requisição web."""

    @sintese(HABILITADO=True, PERMITIR_EAGER=False)
    @override_settings(CELERY_TASK_ALWAYS_EAGER=True)
    def test_recusa_em_modo_eager_fora_dos_testes(self):
        with self.assertRaisesMessage(execucao.ExecucaoRecusada, 'REDIS_FILA_URL'):
            execucao.verificar_execucao_permitida()

    @sintese(HABILITADO=True, PERMITIR_EAGER=False)
    @override_settings(CELERY_TASK_ALWAYS_EAGER=False)
    def test_com_a_fila_de_verdade_permite(self):
        execucao.verificar_execucao_permitida()

    def test_nos_testes_o_eager_e_permitido(self):
        self.assertTrue(settings.SINTESE['PERMITIR_EAGER'])


class Fila(TestCase):
    def test_tarefas_da_sintese_vao_para_a_fila_ia(self):
        from config.celery import app
        rota = app.amqp.router.route({}, 'sintese.mapear_unidade')
        self.assertEqual(rota['queue'].name, 'ia')

    def test_as_outras_filas_nao_mudam(self):
        from config.celery import app
        self.assertEqual(app.amqp.router.route({}, 'ingestao.baixar_lote')['queue'].name, 'ingestao')
        self.assertEqual(app.amqp.router.route({}, 'ingestao.reconhecer_arquivo')['queue'].name, 'ocr')
