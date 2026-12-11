"""Documentos citados por peças lidas e não ingeridos (sintese/docs/0040)."""
from django.core.cache import cache
from django.test import SimpleTestCase
from django.urls import reverse

from judicial import selecao_documentos
from judicial.models import DocumentoProcesso
from sintese import citados
from sintese.models import Execucao
from sintese.tests.test_consolidacao import BaseConsolidacao, delta, item, narrativa
from sintese.tests.test_fonte import NUMERO
from sintese.tests.test_vinculos import peca, residuo

Estado = Execucao.Estado
TEXTO = 'Conforme noticiado pelo Chefe da Cadeia Pública (evento 3), o reeducando deixou de se apresentar.'


class Expressao(SimpleTestCase):
    def test_formas_de_citar_o_evento(self):
        self.assertEqual(citados.eventos_citados('(evento 109); eventos 3 e 4; Evento nº 12; evento n. 7'),
                         {109, 3, 12, 7})
        self.assertEqual(citados.eventos_citados('sem citação'), set())


class Citados(BaseConsolidacao):
    def cenario(self, descricao='CERTIDÃO'):
        self.d3 = self.evento(3, descricao)  # não ingerido: sem páginas
        self.d4 = self.evento(4, 'DECISÃO', texto=TEXTO)

    def gerar_pronta(self):
        return self.gerar(peca('decisao', trecho=TEXTO), residuo('indeterminado'), delta([item()]), narrativa())

    def test_alerta_preciso_no_lugar_do_vago(self):
        self.cenario()
        e, _ = self.gerar_pronta()
        self.assertEqual(e.estado, Estado.CONSOLIDADA)
        alerta = e.alertas.get(regra=citados.REGRA)
        self.assertEqual((alerta.nivel, alerta.documentos), ('aviso', [self.d4, self.d3]))
        self.assertIn('cita o evento 3, com documentos não ingeridos: 3.1 (CERTIDÃO)', alerta.mensagem)
        self.assertFalse(e.alertas.filter(regra='vinculo_indeterminado', documentos__contains=[self.d4]).exists())
        self.assertEqual(citados.ids_faltantes(e), [self.d3])

    def test_formal_e_midia_nao_contam(self):
        self.d3 = self.evento(3, 'CIÊNCIA')
        self.d4 = self.evento(4, 'DECISÃO', texto=TEXTO)
        e, _ = self.gerar_pronta()
        self.assertFalse(e.alertas.filter(regra=citados.REGRA).exists())
        DocumentoProcesso.objects.filter(id_documento=self.d3).update(descricao='AUDIO', mimetype='audio/mpeg')
        self.assertEqual(citados.procurar(self.execucao_preparada()), [])

    def execucao_preparada(self):
        from sintese import execucao as fluxo
        return fluxo.preparar(self.execucao())

    def test_estimativa_oferece_ingerir_e_o_botao_marca_os_citados(self):
        cache.clear()
        self.cenario()
        e = self.execucao_preparada()
        self.assertEqual(e.estado, Estado.PREPARADA)
        self.client.force_login(self.ana)
        pagina = self.client.get(reverse('sintese:execucao', args=[e.pk]))
        self.assertContains(pagina, 'Peças citam documentos que não foram ingeridos.')
        resposta = self.client.post(reverse('sintese:ingerir_citados', args=[e.pk]))
        self.assertRedirects(resposta, reverse('sistemas:processo', args=[self.ambiente.sistema_id, self.ambiente.pk,
                                                                          NUMERO]) + '?marcar=sugestao',
                             fetch_redirect_response=False)
        sugestao = selecao_documentos.sugestao(self.ana, self.ambiente, NUMERO)
        self.assertEqual(sugestao['citados'], [self.d3])
        self.assertIn(self.d4, sugestao['ids'])

    def test_sintese_pronta_tem_o_botao_de_atualizar(self):
        self.cenario()
        e, _ = self.gerar_pronta()
        self.client.force_login(self.ana)
        self.assertContains(self.client.get(reverse('sintese:execucao', args=[e.pk])),
                            'Ingerir os documentos citados e atualizar')

    def test_sem_citados_o_botao_avisa(self):
        e, _ = self.uma_fase(delta([item()]), narrativa())
        self.client.force_login(self.ana)
        resposta = self.client.post(reverse('sintese:ingerir_citados', args=[e.pk]), follow=True)
        self.assertContains(resposta, 'Não há documentos citados a ingerir nesta execução.')
