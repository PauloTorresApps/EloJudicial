"""Atualização da síntese: recompor a partir da fase afetada (planos/sintese.md, S10.1; sintese/docs/0033)."""
from unittest import mock

from django.core.cache import cache
from django.urls import reverse

from judicial import selecao_documentos
from openrouter.models import Perfil
from sintese import execucao as fluxo
from sintese import llm, recomposicao
from sintese.tabelas import vigencia as tabela_de_vigencia
from sintese.models import EstadoFase, Execucao, NarrativaFase, ResiduoVinculo, VersaoSintese
from sintese.tests.test_consolidacao import (AUDIENCIA_INSTRUCAO, TEXTO_AUDIENCIA, BaseConsolidacao, delta, item,
                                             mudanca, narrativa)
from sintese.tests.test_fonte import DECISAO, NUMERO
from sintese.tests.test_vinculos import peca, residuo

Estado = Execucao.Estado


class Atualizacao(BaseConsolidacao):
    def setUp(self):
        super().setUp()
        self.primeira, _ = self.uma_fase(delta([item()]), narrativa())
        self.assertEqual(self.primeira.estado, Estado.CONSOLIDADA)

    def chega_a_audiencia(self):
        """Evento novo, que abre a fase de instrução, ingerido junto com a decisão (a mesma seleção + o novo)."""
        self.evento(3, 'TERMO DE AUDIÊNCIA', codigo_tpu=AUDIENCIA_INSTRUCAO, texto=TEXTO_AUDIENCIA)

    def gerar_de_novo(self, *respostas):
        e, simulado = self.gerar(*respostas)
        self.assertEqual(e.estado, Estado.CONSOLIDADA)
        return e, simulado

    def test_reaproveita_a_fase_anterior_e_so_redige_a_nova(self):
        self.chega_a_audiencia()
        # Só a peça nova vai ao modelo: a decisão vem do cache do MAP, a ligação dela e a fase 1 da primeira execução.
        e, simulado = self.gerar_de_novo(peca('termo_ou_ata', trecho=TEXTO_AUDIENCIA), residuo('sem_vinculo'),
                                         delta(mudancas=[mudanca()]), narrativa('Realizada a audiência [doc:d3].'))
        self.assertEqual(simulado.call_count, 4)
        fase1, fase2 = EstadoFase.objects.filter(execucao=e).order_by('fase__ordem')
        base1 = EstadoFase.objects.get(execucao=self.primeira)
        self.assertEqual((fase1.estado, fase1.delta, fase1.geracao), (base1.estado, base1.delta, base1.geracao))
        self.assertEqual(NarrativaFase.objects.get(fase=fase1.fase).texto,
                         NarrativaFase.objects.get(execucao=self.primeira).texto)
        self.assertEqual(fase2.estado['itens']['pedido-liberdade']['situacao'], 'deferido')
        self.assertEqual(ResiduoVinculo.objects.get(execucao=e, documento__id_documento=DECISAO).situacao,
                         ResiduoVinculo.Situacao.SEM_VINCULO)
        alerta = e.alertas.get(regra='fases_reaproveitadas')
        self.assertEqual(alerta.nivel, 'info')
        self.assertIn(f'a fase 1 de 2 reaproveitada(s) da execução #{self.primeira.pk}', alerta.mensagem)
        texto = VersaoSintese.objects.get(execucao=e).markdown
        self.assertIn('O juízo deferiu a liberdade', texto)
        self.assertIn('Realizada a audiência', texto)
        # o custo da fase copiada continua só na primeira
        self.assertEqual(llm.uso_por_etapa([e.pk]).get('narrar', {}).get('n'), 1)

    def test_sem_nada_novo_reaproveita_tudo(self):
        e, simulado = self.gerar_de_novo()
        simulado.assert_not_called()
        self.assertIn('todas as fases', e.alertas.get(regra='fases_reaproveitadas').mensagem)

    def test_perfil_da_redacao_mudou_redige_de_novo(self):
        Perfil.objects.filter(chave='sintese-narrar').update(prompt_sistema='Outro prompt.')
        e, simulado = self.gerar_de_novo(delta([item()]), narrativa())  # a ligação da decisão vem da primeira
        self.assertEqual(simulado.call_count, 2)
        self.assertFalse(e.alertas.filter(regra='fases_reaproveitadas').exists())

    def test_regra_de_vigencia_mudou_redige_de_novo(self):
        # docs/0035: a fase da base, refeita com as regras de hoje, daria outra vigência (aqui, a decisão deixa de ter)
        regra = {**tabela_de_vigencia(), 'decisorios': ['sentenca', 'acordao']}
        with mock.patch('sintese.vinculos.vigencia', return_value=regra):
            e, simulado = self.gerar_de_novo(delta([item()]), narrativa())
        self.assertEqual(simulado.call_count, 2)
        self.assertFalse(e.alertas.filter(regra='fases_reaproveitadas').exists())

    def test_rejeitada_ou_descartada_nao_serve_de_base(self):
        fluxo.decidir(self.primeira.pk, self.ana, 'descartar')
        e, simulado = self.gerar_de_novo(residuo('sem_vinculo'), delta([item()]), narrativa())
        self.assertEqual(simulado.call_count, 3)
        self.assertIsNone(recomposicao.base(e))

    def test_outra_perspectiva_nao_serve_de_base(self):
        nova = Execucao.objects.create(sintese=self.sintese, perspectiva={'polo': 'PA', 'polo_descricao': 'Passivo'})
        self.assertIsNone(recomposicao.base(nova))
        self.assertEqual(recomposicao.base(Execucao.objects.create(sintese=self.sintese)), self.primeira)

    def test_linha_do_tempo_nao_serve_de_base(self):
        Execucao.objects.filter(pk=self.primeira.pk).update(sem_ia_desde_fase=1)
        self.assertIsNone(recomposicao.base(Execucao.objects.create(sintese=self.sintese)))


class BotaoDeAtualizar(BaseConsolidacao):
    def test_abre_o_processo_com_os_documentos_marcados(self):
        cache.clear()
        e, _ = self.uma_fase(delta([item()]), narrativa())
        self.client.force_login(self.ana)
        self.assertContains(self.client.get(reverse('sintese:execucao', args=[e.pk])), 'Buscar documentos novos')
        resposta = self.client.post(reverse('sintese:atualizar', args=[e.pk]))
        self.assertRedirects(resposta, reverse('sistemas:processo', args=[self.ambiente.sistema_id, self.ambiente.pk,
                                                                          NUMERO]) + '?marcar=sugestao',
                             fetch_redirect_response=False)
        sugestao = selecao_documentos.sugestao(self.ana, self.ambiente, NUMERO)
        self.assertEqual(sugestao, {'ids': [DECISAO], 'desde_evento': 2})

    def test_so_para_sintese_pronta(self):
        self.com_paginas(DECISAO, 'x')
        e = fluxo.preparar(self.execucao())
        self.client.force_login(self.ana)
        self.assertNotContains(self.client.get(reverse('sintese:execucao', args=[e.pk])), 'Buscar documentos novos')
        resposta = self.client.post(reverse('sintese:atualizar', args=[e.pk]), follow=True)
        self.assertContains(resposta, 'Só uma síntese pronta pode ser atualizada.')

    def test_de_outro_usuario_404(self):
        e, _ = self.uma_fase(delta([item()]), narrativa())
        self.client.force_login(self.beto)
        self.assertEqual(self.client.post(reverse('sintese:atualizar', args=[e.pk])).status_code, 404)
