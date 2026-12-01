"""Tela inicial: processos com avisos pendentes, agrupados por tipo de comunicação."""

from datetime import datetime, timezone as tz
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from judicial import mni, wsdl
from judicial.avisos import (
    ABERTAS, AGUARDANDO_ABERTURA, AGUARDANDO_AUDIENCIA, OUTROS, agrupar_por_tipo, agrupar_urgentes, separar_por_situacao, situacao_de_abertura,
)
from judicial.models import AvisoPendente, ConsultaAvisos, SistemaJudicial
from judicial.preferencias import avisos_todos_prazos, definir_ambiente_padrao

from . import sem_consulta_de_urgentes
from .test_avisos import RESPOSTA_FALHA_AUTH, WSDL
from .test_sincronizacao import _ENVELOPE, _RECIBO, Tribunal

NUMERO = '00012341420248272729'
OUTRO = '00098761220258272729'


def aviso_xml(id_aviso, tipo, numero, data, status=None, inicio=None, final=None):
    situacao = f'<ns1:outroParametro nome="status" valor="{status}"/>' if status else ''
    situacao += f'<ns1:outroParametro nome="inicioPrazo" valor="{inicio}"/>' if inicio else ''
    situacao += f'<ns1:outroParametro nome="finalPrazo" valor="{final}"/>' if final else ''
    return (
        f'<ns2:avisos><ns1:idAviso>{id_aviso}</ns1:idAviso><ns1:tipoComunicacao>{tipo}</ns1:tipoComunicacao>'
        '<ns1:destinatario><ns1:nome>DESTINATÁRIO EXEMPLO</ns1:nome><ns1:qualificacaoPessoa>JUR</ns1:qualificacaoPessoa>'
        '<ns1:numeroDocumentoPrincipal>01786078000146</ns1:numeroDocumentoPrincipal></ns1:destinatario>'
        f'<ns1:processo><ns1:numero>{numero}</ns1:numero><ns1:classeProcessual>436</ns1:classeProcessual></ns1:processo>'
        '<ns1:remetente><ns1:codigo>TO1</ns1:codigo><ns1:nome>Vara Exemplo</ns1:nome><ns1:instancia>ORIG</ns1:instancia></ns1:remetente>'
        f'<ns1:numeroProcesso>{numero}</ns1:numeroProcesso><ns1:dataDisponibilizacao>{data}</ns1:dataDisponibilizacao>'
        '<ns1:tipoPrazo>DIA</ns1:tipoPrazo><ns1:prazo>5</ns1:prazo>'
        f'<ns1:outroParametro nome="descricaoMovimento" valor="Movimento do aviso {id_aviso}"/>{situacao}</ns2:avisos>'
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

    def test_grupos_na_ordem_da_lista(self):
        grupos = agrupar_por_tipo([
            self.aviso(1, 'NOT', NUMERO, 1), self.aviso(2, 'URG', NUMERO, 2), self.aviso(3, 'CIT', OUTRO, 3),
            self.aviso(4, 'XYZ', OUTRO, 4), self.aviso(5, 'INT', NUMERO, 5),
        ])
        self.assertEqual([g.codigo for g in grupos], ['CIT', 'INT', 'NOT', 'URG', 'XYZ'])
        self.assertEqual(grupos[-1].titulo, 'Outras comunicações (XYZ)')

    def test_um_item_por_processo_com_os_avisos_do_tipo(self):
        grupos = agrupar_por_tipo([self.aviso(1, 'INT', NUMERO, 1), self.aviso(2, 'INT', OUTRO, 2),
                                   self.aviso(3, 'INT', NUMERO, 3)])
        intimacoes = grupos[0]
        self.assertEqual([p.numero for p in intimacoes.processos], [NUMERO, OUTRO])  # o do aviso mais recente primeiro
        self.assertEqual([a.pk for a in intimacoes.processos[0].avisos], [3, 1])
        self.assertEqual(intimacoes.total_avisos, 3)

    def test_urgentes_de_qualquer_tipo_num_grupo_so(self):
        avisos = [self.aviso(1, 'IDC', NUMERO, 1), self.aviso(2, 'URG', OUTRO, 2), self.aviso(3, 'INT', NUMERO, 3)]
        avisos[0].urgente = avisos[1].urgente = True
        urgentes = agrupar_urgentes(avisos)
        self.assertEqual((urgentes.codigo, urgentes.titulo, urgentes.total_avisos), ('URG', 'Urgentes', 2))
        self.assertEqual([p.numero for p in urgentes.processos], [OUTRO, NUMERO])
        self.assertIsNone(agrupar_urgentes([self.aviso(1, 'CIT', NUMERO, 1)]))


class Base(TestCase):
    CONSULTA_DE_URGENTES = False  # ver sem_consulta_de_urgentes

    def setUp(self):
        cache.clear()
        if not self.CONSULTA_DE_URGENTES:
            sem_consulta_de_urgentes(self)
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
        return self.client.get(reverse('painel:index'))

    def consultar(self, resposta=AVISOS, **params):
        tribunal = Tribunal(consultarAvisosPendentes=resposta)
        with mock.patch.object(mni.ClienteMNI, '_enviar_bruto', autospec=True, side_effect=tribunal):
            resp = self.client.get(reverse('painel:avisos'), params)
        return resp, tribunal


class SepararPorSituacaoTests(TestCase):
    def aviso(self, pk, situacao, tipo='INT', audiencia=None):
        return AvisoPendente(pk=pk, tipo_codigo=tipo, numero_processo=f'{pk:020d}', situacao_tribunal=situacao,
                             data_audiencia=audiencia)

    def test_situacao_de_abertura(self):
        for situacao, esperado in (('Aberto', ABERTAS), ('Aguardando Abertura', AGUARDANDO_ABERTURA),
                                   (' aguardando abertura ', AGUARDANDO_ABERTURA), ('', OUTROS),
                                   ('Outra coisa', OUTROS)):
            self.assertEqual(situacao_de_abertura(self.aviso(1, situacao)), esperado, situacao)
        # Audiência designada: sem situação de prazo, só aguarda a audiência.
        audiencia = datetime(2026, 12, 9, 16, tzinfo=tz.utc)
        self.assertEqual(situacao_de_abertura(self.aviso(1, '', 'IAD', audiencia)), AGUARDANDO_AUDIENCIA)
        # Intimação de audiência com prazo segue a situação do prazo.
        self.assertEqual(situacao_de_abertura(self.aviso(1, 'Aguardando Abertura', 'IAD', audiencia)), AGUARDANDO_ABERTURA)

    def test_secoes_na_ordem_e_sem_situacao_so_quando_ha(self):
        secoes = separar_por_situacao([self.aviso(1, 'Aguardando Abertura'), self.aviso(2, 'Aguardando Abertura', 'URG')])
        self.assertEqual([s.codigo for s in secoes], [ABERTAS, AGUARDANDO_ABERTURA])
        self.assertEqual((secoes[0].total_avisos, secoes[0].grupos), (0, []))
        self.assertEqual((secoes[1].total_avisos, secoes[1].total_processos), (2, 2))
        self.assertEqual([g.codigo for g in secoes[1].grupos], ['INT', 'URG'])
        secoes = separar_por_situacao([self.aviso(1, ''), self.aviso(2, '', 'IAD', datetime(2026, 12, 9, tzinfo=tz.utc))])
        self.assertEqual([s.codigo for s in secoes], [ABERTAS, AGUARDANDO_ABERTURA, AGUARDANDO_AUDIENCIA, OUTROS])
        self.assertEqual([s.titulo for s in secoes[2:]], ['Aguardando audiência', 'Outros avisos'])


class TelaDeAvisosPorTipoTests(Base):
    def test_sem_ambiente_de_trabalho_pede_para_escolher(self):
        self.user.preferencia_judicial.delete()
        self.assertRedirects(self.pagina(), reverse('inicio'))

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
        self.assertContains(resp, f'hx-get="{reverse("painel:avisos")}"')
        self.consultar()
        resp = self.pagina()
        self.assertNotContains(resp, 'hx-trigger="load"')
        self.assertContains(resp, 'Consultar avisos pendentes')

    def test_consulta_agrupa_por_tipo_com_urgentes_no_topo_e_abertos(self):
        self.informar_senha()
        resp, tribunal = self.consultar()
        self.assertEqual(tribunal.operacoes, ['consultarAvisosPendentes'])
        html = resp.content.decode()
        # Urgentes no topo, antes de todas as seções, sempre visíveis (sem o botão de recolher).
        self.assertLess(html.index('aria-label="Avisos urgentes"'), html.index('id="secao-abertas"'))
        # Sem situação do prazo nem audiência, os avisos ficam em "Outros avisos", depois das demais seções.
        inicio = html.index('id="secao-outros"')
        self.assertLess(html.index('id="secao-abertas"'), html.index('id="secao-aguardando"'))
        self.assertLess(html.index('id="secao-aguardando"'), inicio)
        # Nas seções, os grupos por tipo, recolhidos (o urgente também aparece no grupo do seu tipo).
        posicoes = [html.index(t, inicio) for t in ('Citações', 'Intimações', 'Urgentes', 'Outras comunicações (XYZ)')]
        self.assertEqual(posicoes, sorted(posicoes))
        self.assertEqual(html.count('x-data="{ aberta: false }"'), 4)
        self.assertNotIn('x-data="{ aberta: true }"', html)
        self.assertContains(resp, '· <span class="font-semibold text-red-700 dark:text-red-400">1 urgente</span>')
        self.assertContains(resp, '5 avisos pendentes')
        self.assertContains(resp, 'em 2 processos')
        self.assertContains(resp, '(1 processo · 2 avisos)')  # intimações: o mesmo processo, dois avisos
        self.assertContains(resp, 'Movimento do aviso 4')
        self.assertContains(resp, 'Prazo: 5 dias')
        self.assertContains(resp, 'novo\n</span>', count=6)  # 5 avisos recebidos agora; o urgente aparece 2 vezes
        self.assertContains(resp, reverse('sistemas:processo', args=[self.eproc.pk, self.amb.pk, NUMERO]))
        self.assertContains(resp, 'consultado às')

    def test_secoes_abertas_e_aguardando_abertura(self):
        self.informar_senha()
        resp, _ = self.consultar(resposta_avisos(
            aviso_xml('1', 'INT', NUMERO, '2026-11-20T10:00:00-03:00', status='Aberto'),
            aviso_xml('2', 'INT', OUTRO, '2026-11-21T10:00:00-03:00', status='Aguardando Abertura'),
            aviso_xml('3', 'URG', OUTRO, '2026-11-22T10:00:00-03:00', status='Aguardando Abertura'),
        ))
        html = resp.content.decode()
        abertas, aguardando = html.index('id="secao-abertas"'), html.index('id="secao-aguardando"')
        self.assertNotIn('id="secao-audiencia"', html)  # só aparecem quando há aviso
        self.assertNotIn('id="secao-outros"', html)
        self.assertLess(abertas, html.index('Movimento do aviso 1'))
        self.assertLess(html.index('Movimento do aviso 1'), aguardando)
        self.assertLess(aguardando, html.index('Movimento do aviso 2'))
        self.assertLess(html.index('aria-label="Avisos urgentes"'), abertas)  # urgentes no topo, antes das seções
        # Contadores só nas caixas de cada tipo, não no cabeçalho das seções.
        cabecalho = html[aguardando:html.index('</div>', aguardando)]
        self.assertNotIn('processo', cabecalho)
        self.assertContains(resp, '(1 processo · 1 aviso)')  # urgente
        # bloco dos urgentes + intimação aberta + intimação aguardando + grupo do tipo URG na seção
        self.assertContains(resp, '1 processo · 1 aviso', count=4)

    def test_prazo_aberto_mostra_a_data_final(self):
        self.informar_senha()
        resp, _ = self.consultar(resposta_avisos(
            aviso_xml('1', 'INT', NUMERO, '2026-11-26T17:50:55-03:00', status='Aberto',
                      inicio='20261007000000', final='20261207235959'),
            aviso_xml('2', 'INT', OUTRO, '2026-11-26T17:50:55-03:00', status='Aguardando Abertura'),
            aviso_xml('3', 'CIT', OUTRO, '2026-11-26T17:50:55-03:00', status='Aberto'),  # sem finalPrazo
        ))
        self.assertContains(resp, 'Prazo: 5 dias', count=2)  # aguardando abertura e aberto sem a data do tribunal
        # A data final do tribunal (não a disponibilização + 5 dias = 01/12/2026).
        self.assertContains(resp, 'title="Prazo final informado pelo tribunal · início em 07/10/2026">Prazo: 07/12/2026</div>')

    def test_data_certa_nao_aparece(self):
        self.informar_senha()
        resp, _ = self.consultar(resposta_avisos(
            aviso_xml('1', 'IAD', NUMERO, '2026-11-26T17:50:55-03:00').replace('<ns1:tipoPrazo>DIA</ns1:tipoPrazo>',
                                                                               '<ns1:tipoPrazo>DATA_CERTA</ns1:tipoPrazo>'),
        ))
        self.assertContains(resp, 'Movimento do aviso 1')
        self.assertNotContains(resp, 'Data certa')
        self.assertNotContains(resp, 'Prazo:')

    def test_secao_vazia_avisa_que_nao_ha_avisos(self):
        self.informar_senha()
        resp, _ = self.consultar(resposta_avisos(
            aviso_xml('1', 'INT', NUMERO, '2026-11-20T10:00:00-03:00', status='Aguardando Abertura'),
        ))
        html = resp.content.decode()
        self.assertIn('Nenhum aviso', html[html.index('id="secao-abertas"'):html.index('id="secao-aguardando"')])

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

    def test_toggle_todos_os_prazos(self):
        self.informar_senha()
        resp = self.pagina()
        self.assertContains(resp, 'id="todos-prazos"')
        self.assertNotContains(resp, 'class="elo-switch" checked')
        self.assertContains(resp, 'hx-include="#todos-prazos"', count=2)  # consulta automática e botão
        self.assertFalse(avisos_todos_prazos(self.user))

        # Ligado: vai todosPrazos=true e a posição fica guardada para as próximas aberturas do Painel.
        _, tribunal = self.consultar(todos_prazos='true')
        self.assertIn('nome="todosPrazos" valor="true"', tribunal.chamadas[0][1])
        self.assertTrue(avisos_todos_prazos(self.user))
        self.assertContains(self.pagina(), 'class="elo-switch" checked')

        # Desligado: o navegador não envia o campo e vai todosPrazos=false.
        _, tribunal = self.consultar()
        self.assertIn('nome="todosPrazos" valor="false"', tribunal.chamadas[0][1])
        self.assertFalse(avisos_todos_prazos(self.user))

    def test_so_os_avisos_do_usuario(self):
        self.informar_senha()
        self.consultar()
        outro = get_user_model().objects.create_user('bia', email='bia@exemplo.com', password='x')
        definir_ambiente_padrao(outro, self.amb)
        self.client.force_login(outro)
        resp = self.pagina()
        self.assertNotContains(resp, 'Movimento do aviso')


URGENTE_IDC = aviso_xml('7', 'IDC', NUMERO, '2026-11-25T10:00:00-03:00', status='Aguardando Abertura')
COMUM_INT = aviso_xml('8', 'INT', OUTRO, '2026-11-24T10:00:00-03:00', status='Aguardando Abertura')


class UrgentesTests(Base):
    """Urgentes só são reconhecidos com certeza pela consulta com tiposAviso=URG (o tipo vem do evento)."""

    CONSULTA_DE_URGENTES = True

    def consultar_duas(self, urgentes, geral):
        tribunal = Tribunal(consultarAvisosPendentes=[urgentes, geral])
        with mock.patch.object(mni.ClienteMNI, '_enviar_bruto', autospec=True, side_effect=tribunal):
            resp = self.client.get(reverse('painel:avisos'))
        return resp, tribunal

    def test_envelope_pede_so_os_urgentes(self):
        corpo = mni.ClienteMNI300.envelope_avisos_pendentes('123', 'h', tipos=('URG',)).decode()
        # Ordem do XSD: consultante, tiposAviso, outroParametro.
        self.assertRegex(corpo, r'</ns\d:consultante><ns\d:tiposAviso>URG</ns\d:tiposAviso><ns\d:outroParametro ')
        self.assertNotIn('tiposAviso', mni.ClienteMNI300.envelope_avisos_pendentes('123', 'h').decode())

    def test_duas_consultas_em_sequencia_urgentes_primeiro(self):
        self.informar_senha()
        resp, tribunal = self.consultar_duas(resposta_avisos(URGENTE_IDC), resposta_avisos(URGENTE_IDC, COMUM_INT))
        self.assertEqual(tribunal.operacoes, ['consultarAvisosPendentes'] * 2)
        (_, primeira), (_, segunda) = tribunal.chamadas
        self.assertIn('tiposAviso>URG<', primeira)
        self.assertNotIn('tiposAviso', segunda)
        # O aviso veio como IDC, mas estava na consulta de urgentes: é urgente.
        self.assertEqual(dict(AvisoPendente.objects.values_list('id_aviso', 'urgente')), {'7': True, '8': False})
        self.assertEqual(sorted(ConsultaAvisos.objects.values_list('tipos_aviso', flat=True)), ['', 'URG'])
        self.assertEqual(AvisoPendente.objects.count(), 2)  # o devolvido nas duas não é duplicado

        html = resp.content.decode()
        bloco = html[html.index('aria-label="Avisos urgentes"'):html.index('id="secao-abertas"')]
        self.assertIn('Movimento do aviso 7', bloco)
        self.assertIn('Intimação de decisão', bloco)  # no bloco, o tipo de cada urgente
        self.assertNotIn('Movimento do aviso 8', bloco)
        self.assertContains(resp, '1 urgente</span>')
        secoes = html[html.index('id="secao-abertas"'):]
        self.assertIn('urgente\n</span>', secoes)  # etiqueta no grupo do tipo (Intimações de decisão)
        self.assertContains(self.client.get(reverse('processos:lista')), 'urgente\n</span>', count=1)

    def test_reconhece_como_urgente_aviso_ja_guardado(self):
        self.informar_senha()
        self.consultar_duas(resposta_avisos(), resposta_avisos(URGENTE_IDC))
        self.assertFalse(AvisoPendente.objects.get(id_aviso='7').urgente)
        self.consultar_duas(resposta_avisos(URGENTE_IDC), resposta_avisos(URGENTE_IDC))
        self.assertTrue(AvisoPendente.objects.get(id_aviso='7').urgente)

    def test_tipo_urg_na_consulta_geral_tambem_e_urgente(self):
        self.informar_senha()
        self.consultar_duas(resposta_avisos(), resposta_avisos(aviso_xml('9', 'URG', NUMERO, '2026-11-25T10:00:00-03:00')))
        self.assertTrue(AvisoPendente.objects.get(id_aviso='9').urgente)

    def test_falha_na_consulta_de_urgentes_nao_faz_a_geral(self):
        self.informar_senha()
        recusada = RESPOSTA_FALHA_AUTH.replace(b'respostaConsultarProcesso', b'respostaConsultarAvisosPendentes')
        resp, tribunal = self.consultar_duas(recusada, resposta_avisos(COMUM_INT))
        self.assertEqual(tribunal.operacoes, ['consultarAvisosPendentes'])
        self.assertContains(resp, 'A consulta dos avisos pendentes começa assim que você informar a senha.')

    def test_erro_na_consulta_geral_mantem_os_urgentes(self):
        self.informar_senha()
        resp, _ = self.consultar_duas(resposta_avisos(URGENTE_IDC), mni.ErroMNI('Não foi possível conectar ao tribunal.'))
        self.assertContains(resp, 'Não foi possível conectar ao tribunal.')
        self.assertContains(resp, 'aria-label="Avisos urgentes"')
        self.assertTrue(AvisoPendente.objects.get(id_aviso='7').urgente)
