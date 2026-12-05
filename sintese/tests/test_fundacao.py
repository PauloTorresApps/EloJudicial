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
        self.assertFalse(settings.SINTESE['HABILITADO'])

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
