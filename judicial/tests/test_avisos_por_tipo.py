"""Tela inicial: processos com avisos pendentes, agrupados por tipo de comunicação."""

from datetime import datetime, timezone as tz
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from judicial import mni, wsdl
from judicial.avisos import agrupar_por_tipo
from judicial.models import AvisoPendente, SistemaJudicial
from judicial.preferencias import definir_ambiente_padrao

from .test_avisos import RESPOSTA_FALHA_AUTH, WSDL
from .test_sincronizacao import _ENVELOPE, _RECIBO, Tribunal

NUMERO = '00012341420248272729'
OUTRO = '00098761220258272729'


def aviso_xml(id_aviso, tipo, numero, data):
    return (
        f'<ns2:avisos><ns1:idAviso>{id_aviso}</ns1:idAviso><ns1:tipoComunicacao>{tipo}</ns1:tipoComunicacao>'
        '<ns1:destinatario><ns1:nome>DESTINATÁRIO EXEMPLO</ns1:nome><ns1:qualificacaoPessoa>JUR</ns1:qualificacaoPessoa>'
        '<ns1:numeroDocumentoPrincipal>01786078000146</ns1:numeroDocumentoPrincipal></ns1:destinatario>'
        f'<ns1:processo><ns1:numero>{numero}</ns1:numero><ns1:classeProcessual>436</ns1:classeProcessual></ns1:processo>'
        '<ns1:remetente><ns1:codigo>TO1</ns1:codigo><ns1:nome>Vara Exemplo</ns1:nome><ns1:instancia>ORIG</ns1:instancia></ns1:remetente>'
        f'<ns1:numeroProcesso>{numero}</ns1:numeroProcesso><ns1:dataDisponibilizacao>{data}</ns1:dataDisponibilizacao>'
        '<ns1:tipoPrazo>DIA</ns1:tipoPrazo><ns1:prazo>5</ns1:prazo>'
        f'<ns1:outroParametro nome="descricaoMovimento" valor="Movimento do aviso {id_aviso}"/></ns2:avisos>'
    )


def resposta_avisos(*avisos):
    corpo = ('<ns3:respostaConsultarAvisosPendentes>' + _RECIBO.format('true', 'Consulta realizada com sucesso')
             + ''.join(avisos) + '</ns3:respostaConsultarAvisosPendentes>')
    return _ENVELOPE.format(corpo).encode()


AVISOS = resposta_avisos(
    aviso_xml('1', 'INT', NUMERO, '2026-11-20T10:00:00-03:00'),
    aviso_xml('2', 'INT', NUMERO, '2026-11-21T10:00:00-03:00'),
    aviso_xml('3', 'CIT', OUTRO, '2026-11-22T10:00:00-03:00'),
    aviso_xml('4', 'URG', OUTRO, '2026-11-23T10:00:00-03:00'),
    aviso_xml('5', 'XYZ', NUMERO, '2026-11-19T10:00:00-03:00'),
)
SEM_AVISOS = resposta_avisos()


class AgruparPorTipoTests(TestCase):
    def aviso(self, pk, tipo, numero, dia):
        return AvisoPendente(pk=pk, tipo_codigo=tipo, numero_processo=numero,
                             data_disponibilizacao=datetime(2026, 11, dia, tzinfo=tz.utc))

    def test_urgentes_a_parte_e_os_demais_na_ordem_da_lista(self):
        urgentes, grupos = agrupar_por_tipo([
            self.aviso(1, 'NOT', NUMERO, 1), self.aviso(2, 'URG', NUMERO, 2), self.aviso(3, 'CIT', OUTRO, 3),
            self.aviso(4, 'XYZ', OUTRO, 4), self.aviso(5, 'INT', NUMERO, 5),
        ])
        self.assertEqual((urgentes.codigo, urgentes.titulo), ('URG', 'Urgentes'))
        self.assertEqual([g.codigo for g in grupos], ['CIT', 'INT', 'NOT', 'XYZ'])
        self.assertEqual(grupos[-1].titulo, 'Outras comunicações (XYZ)')

    def test_um_item_por_processo_com_os_avisos_do_tipo(self):
        _, grupos = agrupar_por_tipo([self.aviso(1, 'INT', NUMERO, 1), self.aviso(2, 'INT', OUTRO, 2),
                                      self.aviso(3, 'INT', NUMERO, 3)])
        intimacoes = grupos[0]
        self.assertEqual([p.numero for p in intimacoes.processos], [NUMERO, OUTRO])  # o do aviso mais recente primeiro
        self.assertEqual([a.pk for a in intimacoes.processos[0].avisos], [3, 1])
        self.assertEqual(intimacoes.total_avisos, 3)

    def test_sem_urgentes(self):
        urgentes, grupos = agrupar_por_tipo([self.aviso(1, 'CIT', NUMERO, 1)])
        self.assertIsNone(urgentes)
        self.assertEqual(len(grupos), 1)


class Base(TestCase):
    def setUp(self):
        cache.clear()
        p = mock.patch.object(wsdl, '_baixar', return_value=WSDL)
        p.start()
        self.addCleanup(p.stop)
        self.user = get_user_model().objects.create_user('ana', email='ana@exemplo.com', password='x')
        self.client.force_login(self.user)
        self.eproc = SistemaJudicial.objects.get(nome='EPROC TJTO')
        self.amb = self.eproc.ambientes.order_by('ordem').first()
        definir_ambiente_padrao(self.user, self.amb)
        self.user.credenciais_judiciais.create(sistema=self.eproc, login='123')

    def informar_senha(self):
        self.client.post(reverse('sistemas:informar_senha', args=[self.eproc.pk]), {'login': '123', 'senha': 's'})

    def pagina(self):
        return self.client.get(reverse('processos:avisos'))

    def consultar(self, resposta=AVISOS):
        tribunal = Tribunal(consultarAvisosPendentes=resposta)
        with mock.patch.object(mni.ClienteMNI, '_enviar_bruto', autospec=True, side_effect=tribunal):
            resp = self.client.get(reverse('processos:avisos_dados'))
        return resp, tribunal


class TelaDeAvisosPorTipoTests(Base):
    def test_sem_ambiente_de_trabalho_pede_para_escolher(self):
        self.user.preferencia_judicial.delete()
        self.assertRedirects(self.pagina(), reverse('sistemas:lista'))

    def test_sem_senha_pede_a_senha_e_nao_consulta(self):
        with mock.patch('urllib.request.urlopen') as urlopen:
            resp = self.pagina()
        urlopen.assert_not_called()
        self.assertContains(resp, 'A consulta dos avisos pendentes começa assim que você informar a senha.')
        self.assertNotContains(resp, 'hx-trigger="load"')

    def test_primeira_abertura_da_sessao_consulta_em_seguida_e_depois_so_pelo_botao(self):
        self.informar_senha()
        resp = self.pagina()
        self.assertContains(resp, 'hx-trigger="load"')
        self.assertContains(resp, f'hx-get="{reverse("processos:avisos_dados")}"')
        self.consultar()
        resp = self.pagina()
        self.assertNotContains(resp, 'hx-trigger="load"')
        self.assertContains(resp, 'Consultar avisos pendentes')

    def test_consulta_agrupa_por_tipo_com_urgentes_no_topo_e_abertos(self):
        self.informar_senha()
        resp, tribunal = self.consultar()
        self.assertEqual(tribunal.operacoes, ['consultarAvisosPendentes'])
        html = resp.content.decode()
        # Urgentes primeiro, sempre visíveis (sem o botão de recolher); depois os grupos, recolhidos.
        posicoes = [html.index(t) for t in ('aria-label="Avisos urgentes"', 'Citações', 'Intimações', 'Outras comunicações (XYZ)')]
        self.assertEqual(posicoes, sorted(posicoes))
        self.assertEqual(html.count('x-data="{ aberta: false }"'), 3)
        self.assertNotIn('x-data="{ aberta: true }"', html)
        self.assertContains(resp, '5 avisos pendentes')
        self.assertContains(resp, 'em 2 processos')
        self.assertContains(resp, '(1 processo · 2 avisos)')  # intimações: o mesmo processo, dois avisos
        self.assertContains(resp, 'Movimento do aviso 4')
        self.assertContains(resp, 'Prazo: 5 dias')
        self.assertContains(resp, 'novo', count=5)  # rótulo nos 5 avisos recebidos agora
        self.assertContains(resp, reverse('sistemas:processo', args=[self.eproc.pk, self.amb.pk, NUMERO]))
        self.assertContains(resp, 'consultado às')

    def test_avisos_guardados_aparecem_ja_na_pagina(self):
        self.informar_senha()
        self.consultar()
        resp = self.pagina()
        self.assertContains(resp, 'Urgentes')
        self.assertContains(resp, 'Movimento do aviso 1')
        self.assertContains(resp, 'última consulta em')

    def test_tudo_em_dia(self):
        self.informar_senha()
        resp, _ = self.consultar(SEM_AVISOS)
        self.assertContains(resp, 'Tudo em dia!')

    def test_erro_de_conexao_mantem_os_avisos_guardados(self):
        self.informar_senha()
        self.consultar()
        resp, _ = self.consultar(mni.ErroMNI('Não foi possível conectar ao tribunal.'))
        self.assertContains(resp, 'Não foi possível conectar ao tribunal.')
        self.assertContains(resp, 'Movimento do aviso 4')

    def test_senha_recusada_pede_de_novo(self):
        self.informar_senha()
        resp, _ = self.consultar(RESPOSTA_FALHA_AUTH.replace(b'respostaConsultarProcesso', b'respostaConsultarAvisosPendentes'))
        self.assertContains(resp, 'A consulta dos avisos pendentes começa assim que você informar a senha.')
        self.assertNotContains(resp, 'Consultar avisos pendentes</button>', html=False)

    def test_so_os_avisos_do_usuario(self):
        self.informar_senha()
        self.consultar()
        outro = get_user_model().objects.create_user('bia', email='bia@exemplo.com', password='x')
        definir_ambiente_padrao(outro, self.amb)
        self.client.force_login(outro)
        resp = self.pagina()
        self.assertNotContains(resp, 'Movimento do aviso')
