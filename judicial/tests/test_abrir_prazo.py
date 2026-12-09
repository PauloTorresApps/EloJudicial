"""Abertura de prazo pelo Painel (consultarTeorComunicacao): dá ciência no tribunal de um aviso ou de
todos os avisos do processo."""

from datetime import datetime
from unittest import mock
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.urls import reverse

from judicial import mni, senhas
from judicial.mni.v300 import ClienteMNI300
from judicial.models import AvisoPendente, ConsultaTeor

from .test_avisos_por_tipo import NUMERO, OUTRO, Base, aviso_xml, resposta_avisos
from .test_sincronizacao import _ENVELOPE, _RECIBO, Tribunal

BRASILIA = ZoneInfo('America/Sao_Paulo')
ID_AVISO = '123456789012345'  # o eproc exige 15 caracteres
ID_MESMO_PROCESSO = '123456789012346'  # outro aviso aguardando abertura no mesmo processo
ID_OUTRO_PROCESSO = '123456789012347'  # aguardando abertura, em outro processo
ID_ABERTO = '999999999999999'


def comunicacao_xml(id_aviso=ID_AVISO, final='2026-12-15T23:59:59-03:00', inicio='2026-12-01T10:30:00-03:00'):
    return (
        f'<ns2:comunicacoes><ns1:id>{id_aviso}</ns1:id><ns1:tipoComunicacao>INT</ns1:tipoComunicacao>'
        '<ns1:tipoPrazo>DIA</ns1:tipoPrazo>'
        f'<ns1:dataReferencia>{final or "2026-11-20T10:00:00-03:00"}</ns1:dataReferencia><ns1:prazo>5</ns1:prazo>'
        + (f'<ns1:dataPrazoCalculado>{final}</ns1:dataPrazoCalculado>' if final else '')
        + '<ns1:teor>Fica Vossa Senhoria intimado(a).</ns1:teor>'
        + (f'<ns1:parametro nome="dataInicioPrazo" valor="{inicio}"/>' if inicio else '')
        + '</ns2:comunicacoes>'
    )


def resposta_teor(sucesso=True, mensagem='Consulta de teor realizada com sucesso', final='2026-12-15T23:59:59-03:00',
                  inicio='2026-12-01T10:30:00-03:00', id_aviso=ID_AVISO, comunicacoes=None):
    if comunicacoes is None:
        comunicacoes = comunicacao_xml(id_aviso, final, inicio) if sucesso else ''
    corpo = (f'<ns3:respostaConsultarTeorComunicacao>{_RECIBO.format(str(sucesso).lower(), mensagem)}'
             f'{comunicacoes}</ns3:respostaConsultarTeorComunicacao>')
    return _ENVELOPE.format(corpo).encode()


class EnvelopeTests(Base):
    def test_pede_so_o_aviso_pelo_identificador(self):
        corpo = ClienteMNI300.envelope_consultar_teor('123', 'hash', ID_AVISO).decode()
        self.assertIn('requisicaoConsultarTeorComunicacao', corpo)
        self.assertIn(f'identificadorAviso>{ID_AVISO}<', corpo)
        self.assertIn('usuario>123</', corpo)
        # Com o número do processo, o tribunal daria ciência de todas as comunicações do processo.
        self.assertNotIn('numeroProcesso', corpo)

    def test_pede_todos_os_avisos_pelo_numero_do_processo(self):
        corpo = ClienteMNI300.envelope_consultar_teor('123', 'hash', numero_processo=NUMERO).decode()
        self.assertIn(f'numeroProcesso>{NUMERO}<', corpo)
        self.assertNotIn('identificadorAviso', corpo)

    def test_exige_o_aviso_ou_o_processo_e_so_um(self):
        cliente = ClienteMNI300(self.amb, 'https://exemplo/ws')
        for pedido in ({}, {'id_aviso': ID_AVISO, 'numero_processo': NUMERO}):
            with self.subTest(pedido=pedido), self.assertRaises(ValueError):
                cliente.consultar_teor_comunicacao('123', 'hash', **pedido)

    def test_interpreta_o_prazo_calculado_e_o_teor(self):
        resultado = ClienteMNI300.interpretar_teor(resposta_teor())
        self.assertTrue(resultado.sucesso)
        comunicacao = resultado.comunicacao(ID_AVISO)
        self.assertEqual(comunicacao.data_prazo_calculado, datetime(2026, 12, 15, 23, 59, 59, tzinfo=BRASILIA))
        self.assertEqual(comunicacao.inicio_prazo, datetime(2026, 12, 1, 10, 30, tzinfo=BRASILIA))
        self.assertEqual(comunicacao.teor, 'Fica Vossa Senhoria intimado(a).')
        self.assertEqual(comunicacao.prazo, 5)

    def test_falha_sem_comunicacoes(self):
        resultado = ClienteMNI300.interpretar_teor(resposta_teor(False, f'IdAviso {ID_AVISO} não localizado.'))
        self.assertFalse(resultado.sucesso)
        self.assertEqual(resultado.mensagens, [f'IdAviso {ID_AVISO} não localizado.'])
        self.assertIsNone(resultado.comunicacao(ID_AVISO))


class AbrirPrazoTests(Base):
    def setUp(self):
        super().setUp()
        self.informar_senha()
        self.consultar(resposta_avisos(
            aviso_xml(ID_AVISO, 'INT', NUMERO, '2026-11-20T10:00:00-03:00', status='Aguardando Abertura'),
            aviso_xml(ID_MESMO_PROCESSO, 'CIT', NUMERO, '2026-11-19T10:00:00-03:00', status='Aguardando Abertura'),
            aviso_xml(ID_OUTRO_PROCESSO, 'INT', OUTRO, '2026-11-18T10:00:00-03:00', status='Aguardando Abertura'),
            aviso_xml(ID_ABERTO, 'INT', OUTRO, '2026-11-21T10:00:00-03:00', status='Aberto',
                      inicio='20261107000000', final='20261207235959'),
        ))
        self.aviso = AvisoPendente.objects.get(id_aviso=ID_AVISO)
        self.mesmo_processo = AvisoPendente.objects.get(id_aviso=ID_MESMO_PROCESSO)
        self.outro_processo = AvisoPendente.objects.get(id_aviso=ID_OUTRO_PROCESSO)
        self.aberto = AvisoPendente.objects.get(id_aviso=ID_ABERTO)

    def url(self, aviso):
        return reverse('painel:abrir_prazo', args=[aviso.pk])

    def abrir(self, resposta=None, aviso=None, escopo=None):
        tribunal = Tribunal(consultarTeorComunicacao=resposta if resposta is not None else resposta_teor())
        dados = {'escopo': escopo} if escopo else {}
        with mock.patch.object(mni.ClienteMNI, '_enviar_bruto', autospec=True, side_effect=tribunal):
            resp = self.client.post(self.url(aviso or self.aviso), dados, follow=True)
        return resp, tribunal

    def test_botao_so_nos_avisos_aguardando_abertura(self):
        resp = self.pagina()
        self.assertContains(resp, 'timer</span>Abrir prazo', count=3)
        self.assertContains(resp, self.url(self.aviso))
        self.assertNotContains(resp, self.url(self.aberto))
        # Quantos avisos do processo aguardam abertura (para o diálogo oferecer "todos os avisos do processo").
        self.assertContains(resp, 'data-aguardando="2" data-por-processo="1"', count=2)
        self.assertContains(resp, 'data-aguardando="1" data-por-processo="1"', count=1)
        self.assertContains(resp, 'Somente este aviso')
        self.assertContains(resp, 'Todos os avisos do processo')
        self.assertContains(resp, 'name="escopo" value="aviso"')
        self.assertContains(resp, 'name="escopo" value="processo"')
        # O diálogo avisa que é ciência da intimação e que não se desfaz.
        self.assertContains(resp, 'ciência da intimação')
        self.assertContains(resp, 'prazo começará a contar a partir deste momento')
        self.assertContains(resp, 'Esta operação não poderá ser desfeita.')

    def test_abre_o_prazo_e_mostra_a_data_final(self):
        resp, tribunal = self.abrir()
        self.assertEqual(tribunal.operacoes, ['consultarTeorComunicacao'])
        self.assertIn(f'identificadorAviso>{ID_AVISO}<', tribunal.chamadas[0][1])
        self.aviso.refresh_from_db()
        self.assertIsNotNone(self.aviso.ciencia_em)
        self.assertTrue(self.aviso.prazo_aberto)
        self.assertEqual(self.aviso.data_final_prazo, datetime(2026, 12, 15, 23, 59, 59, tzinfo=BRASILIA))
        self.assertEqual(self.aviso.inicio_prazo, datetime(2026, 12, 1, 10, 30, tzinfo=BRASILIA))
        # Resposta bruta guardada: traz o teor e o tribunal não a entrega de novo.
        consulta = ConsultaTeor.objects.get()
        self.assertEqual(bytes(consulta.resposta), resposta_teor())
        self.assertEqual((consulta.aviso, consulta.usuario, consulta.login, consulta.sucesso), (self.aviso, self.user, '123', True))
        # De volta ao Painel: mensagem, aviso na seção dos prazos abertos e sem o botão.
        self.assertRedirects(resp, reverse('painel:index'))
        self.assertContains(resp, 'Prazo aberto no processo 0001234-14.2024.8.27.2729. Prazo final: 15/12/2026.')
        self.assertNotContains(resp, self.url(self.aviso))
        # Só este aviso: o outro do mesmo processo continua aguardando, com o botão.
        self.assertContains(resp, self.url(self.mesmo_processo))
        self.mesmo_processo.refresh_from_db()
        self.assertIsNone(self.mesmo_processo.ciencia_em)
        html = resp.content.decode()
        # Saiu do "Aguardando abertura" e foi para o "Prazo aberto" (a etapa seguinte na Fila de trabalho).
        self.assertNotIn(f'Movimento do aviso {ID_AVISO}', html[html.index('id="secao-aguardando"'):html.index('id="secao-abertas"')])
        self.assertIn(f'Movimento do aviso {ID_AVISO}', html[html.index('id="secao-abertas"'):])
        self.assertIn('Prazo: 15/12/2026', html)

    def test_sem_prazo_calculado_registra_so_a_ciencia(self):
        # Ex.: usuário de serviço do eproc configurado para não abrir prazo na consulta do teor.
        resp, _ = self.abrir(resposta_teor(final='', inicio=''))
        self.aviso.refresh_from_db()
        self.assertIsNotNone(self.aviso.ciencia_em)
        self.assertFalse(self.aviso.prazo_aberto)
        self.assertContains(resp, 'o tribunal não informou o prazo final')
        self.assertContains(resp, 'Ciência em ')
        self.assertNotContains(resp, self.url(self.aviso))  # o aviso foi consumido no tribunal: não se pede de novo

    def test_tribunal_recusa(self):
        resp, _ = self.abrir(resposta_teor(False, f'IdAviso {ID_AVISO} não localizado.'))
        self.aviso.refresh_from_db()
        self.assertIsNone(self.aviso.ciencia_em)
        self.assertFalse(self.aviso.prazo_aberto)
        self.assertContains(resp, f'O tribunal não abriu o prazo do processo 0001234-14.2024.8.27.2729: IdAviso {ID_AVISO} não localizado.')
        self.assertIs(ConsultaTeor.objects.get().sucesso, False)
        self.assertContains(resp, self.url(self.aviso))

    def test_todos_os_avisos_do_processo(self):
        resp, tribunal = self.abrir(resposta_teor(comunicacoes=(
            comunicacao_xml(ID_AVISO) + comunicacao_xml(ID_MESMO_PROCESSO, final='2026-12-22T23:59:59-03:00')
        )), escopo='processo')
        self.assertEqual(tribunal.operacoes, ['consultarTeorComunicacao'])
        self.assertIn(f'numeroProcesso>{NUMERO}<', tribunal.chamadas[0][1])
        self.assertNotIn('identificadorAviso', tribunal.chamadas[0][1])
        for aviso, final in ((self.aviso, 15), (self.mesmo_processo, 22)):
            aviso.refresh_from_db()
            self.assertIsNotNone(aviso.ciencia_em)
            self.assertTrue(aviso.prazo_aberto)
            self.assertEqual(aviso.data_final_prazo, datetime(2026, 12, final, 23, 59, 59, tzinfo=BRASILIA))
        self.outro_processo.refresh_from_db()  # outro processo: intocado
        self.assertIsNone(self.outro_processo.ciencia_em)
        self.assertEqual(ConsultaTeor.objects.get().aviso, self.aviso)
        self.assertContains(resp, 'Prazo aberto em 2 avisos no processo 0001234-14.2024.8.27.2729. '
                                  'Prazo final: 15/12/2026, 22/12/2026.')
        self.assertContains(resp, 'timer</span>Abrir prazo', count=1)  # só o do outro processo
        self.assertContains(resp, self.url(self.outro_processo))

    def test_todos_do_processo_sem_a_comunicacao_de_um_aviso_registra_a_ciencia_mesmo_assim(self):
        # O tribunal consome todos os avisos pendentes do processo: o que não veio na resposta também
        # não pode ser aberto de novo.
        resp, _ = self.abrir(resposta_teor(), escopo='processo')
        self.mesmo_processo.refresh_from_db()
        self.assertIsNotNone(self.mesmo_processo.ciencia_em)
        self.assertFalse(self.mesmo_processo.prazo_aberto)
        self.assertContains(resp, 'Prazo aberto no processo 0001234-14.2024.8.27.2729. Prazo final: 15/12/2026.')
        self.assertContains(resp, 'o tribunal não informou o prazo final para 1 aviso.')

    def test_escopo_desconhecido_vale_so_o_aviso(self):
        _, tribunal = self.abrir(escopo='tudo')
        self.assertIn('identificadorAviso', tribunal.chamadas[0][1])

    def test_senha_recusada_pede_de_novo(self):
        resp, _ = self.abrir(resposta_teor(False, 'Falha na autenticação do usuário 123 [Senha ou usuário Inválidos]'))
        self.assertContains(resp, 'O tribunal recusou a senha')
        self.assertIsNone(senhas.obter(resp.wsgi_request, self.eproc))
        self.aviso.refresh_from_db()
        self.assertIsNone(self.aviso.ciencia_em)

    def test_erro_de_conexao(self):
        resp, _ = self.abrir([mni.ErroMNI('Não foi possível conectar ao tribunal.')])
        self.assertContains(resp, 'não foi aberto: Não foi possível conectar ao tribunal.')
        self.aviso.refresh_from_db()
        self.assertIsNone(self.aviso.ciencia_em)
        self.assertFalse(ConsultaTeor.objects.exists())
        self.assertIsNone(cache.get(f'abrir-prazo:{self.user.pk}:{self.amb.pk}:{NUMERO}'))  # a trava não fica presa

    def test_aviso_ja_aberto_nao_consulta_o_tribunal(self):
        resp, tribunal = self.abrir(aviso=self.aberto)
        self.assertEqual(tribunal.chamadas, [])
        self.assertContains(resp, 'já foi aberto ou ele não aguarda abertura')

    def test_abertura_em_andamento_nao_repete_a_chamada(self):
        cache.add(f'abrir-prazo:{self.user.pk}:{self.amb.pk}:{NUMERO}', True)
        for escopo in ('aviso', 'processo'):
            resp, tribunal = self.abrir(aviso=self.mesmo_processo, escopo=escopo)  # mesma trava para o processo
            self.assertEqual(tribunal.chamadas, [])
            self.assertContains(resp, 'Já há uma abertura de prazo em andamento neste processo.')

    def test_sem_senha_nao_consulta(self):
        senhas.esquecer(self.client.get(reverse('painel:index')).wsgi_request, self.eproc)
        resp, tribunal = self.abrir()
        self.assertEqual(tribunal.chamadas, [])
        self.assertContains(resp, 'Informe a senha do EPROC TJTO para abrir o prazo.')

    def test_so_por_post(self):
        resp = self.client.get(reverse('painel:abrir_prazo', args=[self.aviso.pk]))
        self.assertEqual(resp.status_code, 405)

    def test_aviso_de_outro_usuario(self):
        outro = get_user_model().objects.create_user('bia', email='bia@exemplo.com', password='x')
        self.client.force_login(outro)
        resp, tribunal = self.abrir()
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(tribunal.chamadas, [])
