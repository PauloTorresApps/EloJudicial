"""Limitador das requisições aos tribunais: uma por vez por tribunal e intervalo mínimo entre elas."""

from unittest import mock

from django.conf import settings

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from judicial import limitador, mni, wsdl
from judicial.limitador import TribunalOcupado, chave_tribunal, paciencia, segundo_plano, vez_do_tribunal

URL_1G = 'https://eproc1g-ws.tjto.jus.br/eprocV2_prod_1grau/ws/controlador_ws.php'
URL_HMLG = 'https://eproc2g.hmlg.tjto.jus.br/eproc2g-homolog/ws/controlador_ws.php'


@override_settings(MNI_INTERVALO=2)
class LimitadorTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_hosts_do_mesmo_tribunal_contam_juntos(self):
        self.assertEqual(chave_tribunal(URL_1G), 'tjto.jus.br')
        self.assertEqual(chave_tribunal(URL_HMLG), 'tjto.jus.br')
        self.assertEqual(chave_tribunal('https://pje.tjma.jus.br/pje/ws'), 'tjma.jus.br')

    def test_espera_o_intervalo_desde_o_fim_da_requisicao_anterior(self):
        relogio = iter([100.0, 100.5, 101.0])  # fim da 1ª; consulta antes da 2ª; fim da 2ª
        with mock.patch.object(limitador, 'agora', side_effect=lambda: next(relogio)), \
                mock.patch.object(limitador, 'sleep') as dormir:
            with vez_do_tribunal(URL_1G):
                pass
            dormir.assert_not_called()  # primeira requisição: não espera
            with vez_do_tribunal(URL_HMLG):  # outro host, mesmo tribunal
                pass
        dormir.assert_called_once_with(1.5)

    def test_outro_tribunal_nao_espera(self):
        with mock.patch.object(limitador, 'sleep') as dormir:
            with vez_do_tribunal(URL_1G):
                pass
            with vez_do_tribunal('https://pje.tjma.jus.br/pje/ws'):
                pass
        dormir.assert_not_called()

    def test_tribunal_ocupado_nao_espera_alem_do_limite(self):
        cache.add('mni:trava:tjto.jus.br', 'outro-processo', 60)
        with paciencia(0), self.assertRaises(TribunalOcupado), vez_do_tribunal(URL_1G):
            self.fail('não deveria executar a requisição')
        self.assertEqual(cache.get('mni:trava:tjto.jus.br'), 'outro-processo')  # a trava alheia fica

    def test_tela_esperando_deixa_a_marca_para_o_segundo_plano(self):
        cache.add('mni:trava:tjto.jus.br', 'fila', 60)
        with paciencia(0), self.assertRaises(TribunalOcupado), vez_do_tribunal(URL_1G):
            pass
        self.assertTrue(cache.get('mni:tela_esperando:tjto.jus.br'))

    def test_segundo_plano_cede_a_vez_a_tela_esperando(self):
        cache.set('mni:tela_esperando:tjto.jus.br', True, 60)  # trava livre, mas uma tela está na espera
        with segundo_plano(0), self.assertRaises(TribunalOcupado), vez_do_tribunal(URL_1G):
            self.fail('o segundo plano não deveria passar na frente da tela')
        self.assertIsNone(cache.get('mni:trava:tjto.jus.br'))

    def test_segundo_plano_sem_tela_esperando_segue_normalmente(self):
        with segundo_plano(0), vez_do_tribunal(URL_1G):
            self.assertIsNotNone(cache.get('mni:trava:tjto.jus.br'))

    def test_tela_nao_cede_a_vez(self):
        cache.set('mni:tela_esperando:tjto.jus.br', True, 60)  # outra tela esperando: tela não é segundo plano
        with paciencia(0), vez_do_tribunal(URL_1G):
            pass

    def test_segundo_plano_espera_mais_pela_vez(self):
        cache.add('mni:trava:tjto.jus.br', 'outro', 60)
        relogio = iter([0, 25, 1799, 1801])
        with mock.patch.object(limitador, 'monotonic', side_effect=lambda: next(relogio)), \
                mock.patch.object(limitador, 'sleep') as dormir, \
                segundo_plano(), self.assertRaises(TribunalOcupado), vez_do_tribunal(URL_1G):
            pass
        self.assertEqual(dormir.call_count, 2)  # passou dos 20 s da tela; desistiu só depois de 30 min

    def test_libera_a_trava_mesmo_com_erro_na_requisicao(self):
        with self.assertRaises(ValueError), vez_do_tribunal(URL_1G):
            raise ValueError
        self.assertIsNone(cache.get('mni:trava:tjto.jus.br'))

    def test_mni_e_wsdl_passam_pelo_limitador(self):
        cache.add('mni:trava:tjto.jus.br', 'outro-processo', 60)
        cliente = mni.ClienteMNI300(ambiente=None, endereco=URL_1G)
        with paciencia(0), mock.patch('urllib.request.urlopen') as urlopen:
            with self.assertRaisesMessage(mni.ErroMNI, 'atendendo outras consultas'):
                cliente.consultar_documentos('123', 'h', '00000000000000000000', ['d1', 'd2'])
            with self.assertRaises(wsdl.ErroWSDL):
                wsdl._baixar(URL_1G + '?wsdl')
        urlopen.assert_not_called()


@override_settings(MNI_INTERVALO=2, MNI_RITMO_ADAPTATIVO=True, MNI_INTERVALO_MAXIMO=120)
class RitmoAdaptativoTests(SimpleTestCase):
    """judicial/docs/0006: sinais de sobrecarga dobram o intervalo; respostas normais o trazem de volta aos poucos."""

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def requisitar(self, efeito):
        from judicial import http

        with mock.patch('judicial.http.urllib.request.urlopen', side_effect=efeito), \
                mock.patch.object(limitador, 'sleep'), segundo_plano():  # espera o intervalo (sleep simulado)
            return http.requisitar(URL_1G, timeout=1, limite=100)

    def erro_http(self, codigo, retry_after=None):
        import urllib.error
        from email.message import Message

        cabecalhos = Message()
        if retry_after is not None:
            cabecalhos['Retry-After'] = str(retry_after)
        return urllib.error.HTTPError(URL_1G, codigo, 'erro', cabecalhos, None)

    def ok(self):
        resposta = mock.MagicMock(status=200)
        resposta.__enter__.return_value = resposta
        resposta.read.return_value = b'<ok/>'
        return resposta

    def test_sem_sinais_o_intervalo_e_o_normal(self):
        self.requisitar([self.ok()])
        self.assertEqual(limitador.intervalo_atual('tjto.jus.br'), 2)

    def test_timeout_e_falha_de_conexao_dobram_o_intervalo(self):
        with self.assertRaises(TimeoutError):
            self.requisitar(TimeoutError('lento'))
        self.assertEqual(limitador.intervalo_atual('tjto.jus.br'), 4)
        with self.assertRaises(OSError):
            self.requisitar(ConnectionResetError('reset'))
        self.assertEqual(limitador.intervalo_atual('tjto.jus.br'), 8)
        self.assertEqual(limitador.intervalo_atual('tjma.jus.br'), 2)  # cada tribunal com o seu ritmo

    def test_http_de_sobrecarga_dobra_e_respeita_o_retry_after(self):
        resposta = self.requisitar(self.erro_http(503))
        self.assertEqual(resposta.status, 503)
        self.assertEqual(limitador.intervalo_atual('tjto.jus.br'), 4)
        self.requisitar(self.erro_http(429, retry_after=300))
        self.assertEqual(limitador.intervalo_atual('tjto.jus.br'), 300)

    def test_soap_fault_nao_e_sobrecarga(self):
        self.requisitar(self.erro_http(500))  # o SOAP Fault vem com HTTP 500
        self.assertEqual(limitador.intervalo_atual('tjto.jus.br'), 2)

    def test_teto_do_intervalo(self):
        for _ in range(10):
            self.requisitar(self.erro_http(503))
        self.assertEqual(limitador.intervalo_atual('tjto.jus.br'), 120)

    def test_respostas_normais_trazem_o_intervalo_de_volta_aos_poucos(self):
        for _ in range(3):
            self.requisitar(self.erro_http(503))
        self.assertEqual(limitador.intervalo_atual('tjto.jus.br'), 16)
        for _ in range(limitador.SUCESSOS_PARA_ACELERAR - 1):
            self.requisitar([self.ok()])
        self.assertEqual(limitador.intervalo_atual('tjto.jus.br'), 16)  # ainda não
        self.requisitar([self.ok()])
        self.assertEqual(limitador.intervalo_atual('tjto.jus.br'), 12)
        self.requisitar(self.erro_http(503))  # novo sinal zera a contagem e dobra de novo
        self.assertEqual(limitador.intervalo_atual('tjto.jus.br'), 24)
        for _ in range(limitador.SUCESSOS_PARA_ACELERAR * 20):
            self.requisitar([self.ok()])
        self.assertEqual(limitador.intervalo_atual('tjto.jus.br'), 2)
        self.assertIsNone(cache.get('mni:ritmo:tjto.jus.br'))

    def test_vez_do_tribunal_usa_o_intervalo_reduzido(self):
        cache.set('mni:ritmo:tjto.jus.br', 30, 60)
        relogio = iter([100.0, 101.0, 140.0])
        with mock.patch.object(limitador, 'agora', side_effect=lambda: next(relogio)), \
                mock.patch.object(limitador, 'sleep') as dormir, segundo_plano():
            with vez_do_tribunal(URL_1G):
                pass
            with vez_do_tribunal(URL_1G):
                pass
        dormir.assert_called_once_with(29.0)

    def test_tela_nao_fica_presa_no_ritmo_reduzido(self):
        cache.set('mni:ritmo:tjto.jus.br', 60, 60)
        cache.set('mni:ultima:tjto.jus.br', limitador.agora(), 60)
        with mock.patch.object(limitador, 'sleep') as dormir, \
                self.assertRaisesMessage(TribunalOcupado, 'reduziu o ritmo'), vez_do_tribunal(URL_1G):
            self.fail('a tela não deveria esperar 60 s')
        dormir.assert_not_called()
        self.assertIsNone(cache.get('mni:trava:tjto.jus.br'))  # a trava foi liberada

    def test_espera_longa_renova_a_trava(self):
        """O intervalo pedido pelo tribunal pode passar da validade da trava: ela é renovada durante a espera."""
        cache.set('mni:ritmo:tjto.jus.br', 900, 60)
        cache.set('mni:ultima:tjto.jus.br', limitador.agora(), 60)

        def dormir(_segundos):
            self.assertIsNotNone(cache.get('mni:trava:tjto.jus.br'))  # dorme com a trava

        with mock.patch.object(limitador, 'sleep', side_effect=dormir) as sono, \
                mock.patch.object(limitador.cache, 'touch', wraps=cache.touch) as renova, segundo_plano():
            with vez_do_tribunal(URL_1G):
                pass
        trechos = [chamada.args[0] for chamada in sono.call_args_list]
        self.assertTrue(all(t <= limitador.RENOVAR_TRAVA for t in trechos))
        self.assertAlmostEqual(sum(trechos), 900, delta=1)
        self.assertGreaterEqual(renova.call_count, len(trechos))  # renovou antes de cada trecho

    def test_trava_perdida_na_espera_nao_requisita(self):
        cache.set('mni:ritmo:tjto.jus.br', 900, 60)
        cache.set('mni:ultima:tjto.jus.br', limitador.agora(), 60)

        def outro_processo_pega_a_trava(_segundos):
            cache.set('mni:trava:tjto.jus.br', 'outro-processo', 60)

        with mock.patch.object(limitador, 'sleep', side_effect=outro_processo_pega_a_trava), segundo_plano(), \
                self.assertRaises(TribunalOcupado), vez_do_tribunal(URL_1G):
            self.fail('não deveria requisitar junto com o outro processo')
        self.assertEqual(cache.get('mni:trava:tjto.jus.br'), 'outro-processo')  # a trava alheia fica

    def test_marca_da_ultima_dura_mais_que_o_retry_after(self):
        """Com Retry-After de 900 s, a marca da última requisição não pode sumir antes: a próxima teria de esperar."""
        with mock.patch.object(limitador.cache, 'set', wraps=cache.set) as gravar:
            self.requisitar(self.erro_http(503, retry_after=900))
        self.assertEqual(limitador.intervalo_atual('tjto.jus.br'), 900)
        validade = next(c.args[2] for c in gravar.call_args_list if c.args[0] == 'mni:ultima:tjto.jus.br')
        self.assertGreater(validade, 900)

    def test_desligado_nao_muda_o_ritmo(self):
        with override_settings(MNI_RITMO_ADAPTATIVO=False):
            self.requisitar(self.erro_http(503))
            self.assertEqual(limitador.intervalo_atual('tjto.jus.br'), 2)


class SaidaUnicaTests(SimpleTestCase):
    def test_so_judicial_http_chama_o_tribunal(self):
        """Só duas saídas HTTP: judicial.http.requisitar (tribunais, com o limitador) e openrouter.cliente."""
        chamadores = sorted(
            str(arquivo.relative_to(settings.BASE_DIR))
            for pasta in settings.BASE_DIR.iterdir() if (pasta / '__init__.py').exists()
            for arquivo in pasta.rglob('*.py')
            if 'tests' not in arquivo.parts and 'urlopen(' in arquivo.read_text(encoding='utf-8')
        )
        self.assertEqual(chamadores, ['judicial/http.py', 'openrouter/cliente.py'])


class RespostaCortadaTests(SimpleTestCase):
    """O tribunal fecha a conexão no meio da resposta (IncompleteRead): vira ErroMNI e conta como sobrecarga."""

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    @override_settings(MNI_INTERVALO=2, MNI_RITMO_ADAPTATIVO=True, MNI_INTERVALO_MAXIMO=120)
    def test_incomplete_read_vira_erro_mni_e_reduz_o_ritmo(self):
        import http.client

        resposta = mock.MagicMock(status=200)
        resposta.__enter__.return_value = resposta
        resposta.read.side_effect = http.client.IncompleteRead(b'<parcial', 100)
        cliente = mni.ClienteMNI300(ambiente=None, endereco=URL_1G)
        with mock.patch('judicial.http.urllib.request.urlopen', return_value=resposta), \
                mock.patch.object(limitador, 'sleep'), \
                self.assertRaisesMessage(mni.ErroMNI, 'Não foi possível conectar ao tribunal'):
            cliente.consultar_alteracao('123', 'h', '00000000000000000000')
        self.assertEqual(limitador.intervalo_atual('tjto.jus.br'), 4)
