"""Modo degradado: a linha do tempo sem IA (planos/sintese.md, S10.4; sintese/docs/0031)."""
from django.urls import reverse

from sintese import execucao as fluxo
from sintese import olhadinha, progresso, tasks
from sintese.models import EstadoFase, Execucao, NarrativaFase, VersaoSintese
from sintese.tests.test_consolidacao import (AUDIENCIA_INSTRUCAO, TEXTO_AUDIENCIA, TEXTO_DECISAO, BaseConsolidacao,
                                             delta, item, narrativa)
from sintese.tests.test_fonte import DECISAO, INICIAL
from sintese.tests.test_llm import resposta
from sintese.tests.test_vinculos import peca, residuo

Estado = Execucao.Estado


class Escolhida(BaseConsolidacao):
    """O dono escolhe, na execução preparada, só a linha do tempo: nada vai ao modelo."""

    def preparada(self):
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        self.simulado = self.simular()
        return fluxo.preparar(self.execucao())

    def so_linha_do_tempo(self, e):
        with self.captureOnCommitCallbacks(execute=True):
            tasks.so_linha_do_tempo(e, self.ana)
        e.refresh_from_db()
        return e

    def test_monta_sem_chamar_o_modelo(self):
        e = self.so_linha_do_tempo(self.preparada())
        self.simulado.assert_not_called()
        self.assertEqual((e.estado, e.sem_ia_desde_fase), (Estado.CONSOLIDADA, 1))
        transicao = e.transicoes.get(para=Estado.CONSOLIDANDO)
        self.assertEqual((transicao.de, transicao.autor), (Estado.PREPARADA, self.ana))
        self.assertEqual(set(EstadoFase.objects.filter(execucao=e).values_list('situacao', flat=True)),
                         {EstadoFase.Situacao.SEM_IA})
        self.assertEqual(set(NarrativaFase.objects.filter(execucao=e).values_list('origem', flat=True)),
                         {NarrativaFase.Origem.LINHA_DO_TEMPO})
        self.assertEqual(e.alertas.get(regra='modo_degradado').nivel, 'info')
        texto = VersaoSintese.objects.get(execucao=e).markdown
        self.assertIn('Linha do tempo montada sem IA', texto)
        self.assertNotIn('Texto gerado com o auxílio de um modelo de IA', texto)
        self.assertIn('os pedidos, determinações, medidas, obrigações e questões não são listados', texto)
        self.assertIn('- Evento 1 (', texto)
        self.assertIn('[evento 2.1, 0002_001_DECDESPA1]', texto)
        self.assertNotIn(DECISAO, texto)
        self.assertNotIn(INICIAL, texto)
        self.assertIn('Montado sem a leitura das peças pela IA', olhadinha.markdown(e))

    def test_etapas_da_ia_aparecem_como_nao_feitas(self):
        e = self.so_linha_do_tempo(self.preparada())
        etapas = {etapa.chave: etapa for etapa in progresso.etapas(e)}
        self.assertEqual([etapas[c].situacao for c in ('mapear', 'vincular')], [progresso.IGNORADO] * 2)
        self.assertEqual(etapas['mapear'].itens, [])
        self.assertEqual({i.situacao for i in etapas['consolidar'].itens}, {progresso.IGNORADO})

    def test_so_da_execucao_preparada(self):
        e = self.so_linha_do_tempo(self.preparada())
        with self.assertRaises(fluxo.TransicaoInvalida):
            tasks.so_linha_do_tempo(e, self.ana)

    def test_pela_tela(self):
        e = self.preparada()
        self.client.force_login(self.ana)
        pagina = self.client.get(reverse('sintese:execucao', args=[e.pk]))
        self.assertContains(pagina, 'Só a linha do tempo, sem IA')
        with self.captureOnCommitCallbacks(execute=True):
            resposta_ = self.client.post(reverse('sintese:linha_do_tempo', args=[e.pk]))
        self.assertRedirects(resposta_, reverse('sintese:execucao', args=[e.pk]))
        e.refresh_from_db()
        self.assertEqual(e.estado, Estado.CONSOLIDADA)

    def test_de_outro_usuario_404(self):
        e = self.preparada()
        self.client.force_login(self.beto)
        self.assertEqual(self.client.post(reverse('sintese:linha_do_tempo', args=[e.pk])).status_code, 404)
        e.refresh_from_db()
        self.assertEqual(e.estado, Estado.PREPARADA)


class Reserva(BaseConsolidacao):
    """A redação de uma fase falha: dali em diante, a linha do tempo; as fases anteriores ficam como estão."""

    def test_falha_na_segunda_fase(self):
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        self.evento(3, 'TERMO DE AUDIÊNCIA', codigo_tpu=AUDIENCIA_INSTRUCAO, texto=TEXTO_AUDIENCIA)
        e, _ = self.gerar(
            peca('decisao', resultado='deferido', trecho=TEXTO_DECISAO), peca('termo_ou_ata', trecho=TEXTO_AUDIENCIA),
            residuo('sem_vinculo'), residuo('sem_vinculo'),
            delta([item()]), narrativa(),
            *[resposta('não é JSON')] * 3)
        self.assertEqual((e.estado, e.sem_ia_desde_fase), (Estado.CONSOLIDADA, 2))
        fase1, fase2 = EstadoFase.objects.filter(execucao=e).order_by('fase__ordem')
        self.assertEqual((fase1.situacao, fase2.situacao), (EstadoFase.Situacao.CONSOLIDADA, EstadoFase.Situacao.SEM_IA))
        texto = VersaoSintese.objects.get(execucao=e).markdown
        self.assertIn('Texto gerado com o auxílio de um modelo de IA', texto)
        self.assertIn('A redação pela IA falhou na fase 2', texto)
        self.assertIn('O juízo deferiu a liberdade', texto)  # a narrativa da fase 1 fica
        self.assertIn('- Evento 3 (', texto)
        self.assertNotIn('Liberdade provisória', texto.split('## Histórico')[0])  # os itens velhos não aparecem
        alerta = e.alertas.get(regra='modo_degradado')
        self.assertIn('A partir da fase 2', alerta.mensagem)
        self.assertIn('A partir da fase 2, sem a leitura das peças pela IA', olhadinha.markdown(e))
        self.assertIn('modo_degradado', [a.regra for a in e.alertas.filter(nivel='erro')])
        consolidar = {etapa.chave: etapa for etapa in progresso.etapas(e)}['consolidar']
        self.assertEqual([i.situacao for i in consolidar.itens], [progresso.OK, progresso.ALERTA])

    def test_degradar_duas_vezes_nao_muda(self):
        e, _ = self.uma_fase(*[resposta('não é JSON')] * 3)
        self.assertFalse(fluxo.degradar(e.pk, 1, 'outra'))
        self.assertEqual(e.alertas.filter(regra='modo_degradado').count(), 1)
