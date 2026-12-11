"""replay_sintese (planos/sintese.md, S10.3; sintese/docs/0032): refaz com o retrato gravado, não o perfil de hoje."""
from io import StringIO
from unittest import mock

from django.core.management import CommandError, call_command
from django.urls import reverse

from openrouter.models import Perfil
from sintese.models import Execucao, MapeamentoUnidade
from sintese.tests.test_consolidacao import TEXTO_DECISAO, BaseConsolidacao, delta, item, narrativa
from sintese.tests.test_fonte import DECISAO
from sintese.tests.test_vinculos import residuo

Estado = Execucao.Estado


class Replay(BaseConsolidacao):
    def setUp(self):
        super().setUp()
        self.original, _ = self.uma_fase(delta([item(situacao='deferido')]), narrativa())
        self.assertEqual(self.original.estado, Estado.CONSOLIDADA)

    def replay(self, *args, resposta_do_terminal=None):
        saida = StringIO()
        with mock.patch('builtins.input', return_value=resposta_do_terminal or 'n') as pergunta, \
                self.captureOnCommitCallbacks(execute=True):
            call_command('replay_sintese', str(self.original.pk), *args, stdout=saida)
        self.pergunta = pergunta
        return Execucao.objects.order_by('-pk').first(), saida.getvalue()

    def test_usa_o_retrato_gravado_e_o_cache(self):
        Perfil.objects.filter(chave='sintese-narrar').update(prompt_sistema='Prompt editado depois.')
        simulado = self.simular(residuo('sem_vinculo'), delta([item(situacao='deferido')]), narrativa())
        nova, saida = self.replay('--sim')
        self.pergunta.assert_not_called()
        self.assertNotEqual(nova.pk, self.original.pk)
        self.assertEqual((nova.estado, nova.replay_de, nova.perspectiva), (Estado.CONSOLIDADA, self.original, {}))
        self.assertEqual(nova.perfis, self.original.perfis)
        # a análise da peça veio do cache (nenhuma chamada do MAP); a narrativa foi com o prompt da original
        self.assertEqual(list(MapeamentoUnidade.objects.filter(execucao=nova).values_list('situacao', flat=True)),
                         [MapeamentoUnidade.Situacao.REAPROVEITADA])
        self.assertEqual(simulado.call_count, 3)
        sistema = self.corpo(simulado, 2)['messages'][0]['content']
        self.assertEqual(sistema, self.original.perfis['narrar']['prompt_sistema'])
        self.assertNotIn('Prompt editado', sistema)
        transicao = nova.transicoes.get(para=Estado.MAPEANDO)
        self.assertIsNone(transicao.autor)
        self.assertIn(f'replay da execução #{self.original.pk}', transicao.motivo)
        self.assertIn('na fila', saida)
        self.client.force_login(self.ana)
        historico = self.client.get(reverse('sintese:sintese', args=[nova.sintese_id]))
        self.assertContains(historico, f'replay da #{self.original.pk}')
        self.assertNotIn('índice do processo mudou', saida)

    def test_sem_aprovar_descarta_sem_gastar(self):
        simulado = self.simular()
        nova, saida = self.replay(resposta_do_terminal='n')
        self.pergunta.assert_called_once()
        self.assertEqual(nova.estado, Estado.DESCARTADA)
        simulado.assert_not_called()
        self.assertIn('nada foi gasto', saida)

    def test_avisa_quando_o_indice_mudou(self):
        self.descricao(DECISAO, 'DECISÃO INTERLOCUTÓRIA')
        self.simular()
        _, saida = self.replay(resposta_do_terminal='n')
        self.assertIn('O índice do processo mudou', saida)

    def test_recusa_com_execucao_em_andamento(self):
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        andamento = self.execucao()  # PREPARANDO
        with self.assertRaisesMessage(CommandError, f'#{andamento.pk}'):
            self.replay('--sim')

    def test_execucao_inexistente(self):
        with self.assertRaisesMessage(CommandError, 'não encontrada'):
            call_command('replay_sintese', '999999', stdout=StringIO())
