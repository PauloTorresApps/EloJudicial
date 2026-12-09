"""Validade de uma hora da sincronização e fila dos processos dos avisos (judicial/docs/0004)."""

from contextlib import contextmanager
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from judicial import mni, sincronizacao
from judicial import models_processos as m

from . import sem_consulta_de_urgentes
from .test_avisos_por_tipo import aviso_xml, resposta_avisos
from .test_sincronizacao import RESPOSTA_COMPLETA, NUMERO, Base, Tribunal, alteracao

OUTRO = '00098761220258272729'
TERCEIRO = '00055551220258272729'
TJTO = 'tjto.jus.br'


@contextmanager
def vez_espionada():
    """Sem rede, registra (segundo plano?, espera máxima) de cada pedido de vez ao tribunal."""
    from judicial import limitador

    pedidos = []
    original = limitador.vez_do_tribunal

    def registrar(url):
        pedidos.append((limitador.em_segundo_plano(), limitador._espera_maxima.get()))
        return original(url)

    with mock.patch('judicial.http.vez_do_tribunal', side_effect=registrar), \
            mock.patch('judicial.http.urllib.request.urlopen', side_effect=OSError('sem rede')):
        yield pedidos


class ValidadeTests(Base):
    def abrir(self, tribunal, atualizar=False):
        return self.acessar(tribunal, atualizar=atualizar)[0]

    def test_sincronizacao_completa_registra_o_horario(self):
        antes = timezone.now()
        self.acessar(Tribunal(consultarProcesso=RESPOSTA_COMPLETA))
        self.assertGreaterEqual(self.registro().sincronizado_em, antes)

    def test_dentro_de_uma_hora_nao_consulta_o_tribunal(self):
        self.sincronizado(ha=timedelta(minutes=59))
        tribunal = Tribunal()
        resp = self.abrir(tribunal)
        self.assertEqual(tribunal.chamadas, [])
        self.assertContains(resp, 'Sincronizado em ')
        self.assertContains(resp, '?atualizar=1')  # o botão Atualizar força a verificação

    def test_depois_de_uma_hora_verifica_e_renova_o_horario(self):
        self.sincronizado(ha=timedelta(minutes=61))
        tribunal = Tribunal(consultarAlteracao=alteracao())
        antes = timezone.now()
        self.abrir(tribunal)
        self.assertEqual(tribunal.operacoes, ['consultarAlteracao'])
        self.assertGreaterEqual(self.registro().sincronizado_em, antes)  # sem mudança também conta

    def test_botao_atualizar_verifica_mesmo_dentro_da_hora(self):
        self.sincronizado(ha=timedelta(minutes=5))
        tribunal = Tribunal(consultarAlteracao=alteracao(movimentos='m2'),
                            consultarProcesso=RESPOSTA_COMPLETA)
        self.abrir(tribunal, atualizar=True)
        self.assertEqual(tribunal.operacoes, ['consultarAlteracao', 'consultarProcesso'])

    def test_atualizar_com_chave_consulta_o_processo_completo_com_a_chave(self):
        self.sincronizado(ha=timedelta(minutes=5))
        tribunal = Tribunal(consultarProcesso=RESPOSTA_COMPLETA)
        resp = self.acessar(tribunal, atualizar=True, chave=' 111111 ')[0]
        # Sem o consultarAlteracao: o que a chave libera não muda os hashes.
        self.assertEqual(tribunal.operacoes, ['consultarProcesso'])
        self.assertRegex(tribunal.chamadas[0][1], r'<ns\d:parametros nome="chave" valor="111111" />')
        self.assertContains(resp, 'name="chave" value="111111"')  # o campo continua preenchido

    def test_abrir_com_a_chave_consulta_mesmo_sem_forcar(self):
        self.sincronizado(ha=timedelta(minutes=5))
        tribunal = Tribunal(consultarProcesso=RESPOSTA_COMPLETA)
        with mock.patch.object(mni.ClienteMNI, '_enviar_bruto', autospec=True, side_effect=tribunal):
            sincronizacao.abrir(self.user, self.amb, '123', 'h', NUMERO, chave='111111')
        self.assertEqual(tribunal.operacoes, ['consultarProcesso'])
        self.assertRegex(tribunal.chamadas[0][1], r'<ns\d:parametros nome="chave" valor="111111" />')

    def test_chave_no_endereco_e_ignorada(self):
        # No endereço, a chave iria para os registros de acesso do nginx e do gunicorn (docs/0011).
        self.sincronizado(ha=timedelta(minutes=5))
        tribunal = Tribunal(consultarAlteracao=alteracao(movimentos='m2'), consultarProcesso=RESPOSTA_COMPLETA)
        url = reverse('sistemas:processo_dados', args=[self.eproc.pk, self.amb.pk, NUMERO])
        with mock.patch.object(mni.ClienteMNI, '_enviar_bruto', autospec=True, side_effect=tribunal), \
                mock.patch('judicial.tasks.capturar_hashes.apply_async'), self.captureOnCommitCallbacks(execute=True):
            resp = self.client.get(url, {'atualizar': '1', 'chave': '111111'})
        self.assertEqual(tribunal.operacoes, ['consultarAlteracao', 'consultarProcesso'])  # Atualizar sem chave
        self.assertNotIn('111111', ''.join(c[1] for c in tribunal.chamadas))  # ...sem a chave
        self.assertNotContains(resp, 'value="111111"')

    def test_formulario_da_chave_envia_por_post(self):
        self.sincronizado(ha=timedelta(minutes=5))
        resp = self.abrir(Tribunal())
        self.assertRegex(resp.content.decode(), r'class="elo-capa-chave" hx-post="[^"]*\?atualizar=1"')
        self.assertContains(resp, 'name="csrfmiddlewaretoken"')

    def test_chave_sem_o_atualizar_nao_vai_ao_tribunal(self):
        self.sincronizado(ha=timedelta(minutes=5))
        tribunal = Tribunal()
        self.acessar(tribunal, chave='111111')
        self.assertEqual(tribunal.chamadas, [])

    def test_atualizar_sem_chave_nao_envia_o_parametro(self):
        self.sincronizado(ha=timedelta(minutes=5))
        tribunal = Tribunal(consultarAlteracao=alteracao(movimentos='m2'), consultarProcesso=RESPOSTA_COMPLETA)
        self.abrir(tribunal, atualizar=True)
        self.assertNotIn('nome="chave"', tribunal.chamadas[-1][1])

    def test_chave_fica_lembrada_no_campo_e_some_ao_atualizar_com_o_campo_vazio(self):
        self.sincronizado(ha=timedelta(minutes=5))
        self.acessar(Tribunal(consultarProcesso=RESPOSTA_COMPLETA), atualizar=True, chave='111111')
        tribunal = Tribunal()
        for _ in range(2):  # recargas sem o "Atualizar" não a esquecem
            self.assertContains(self.abrir(tribunal), 'name="chave" value="111111"')
        self.assertEqual(tribunal.chamadas, [])  # lembrada não é enviada sem o "Atualizar"
        self.acessar(Tribunal(consultarAlteracao=alteracao(), consultarProcesso=RESPOSTA_COMPLETA), atualizar=True, chave='')
        self.assertContains(self.abrir(Tribunal()), 'name="chave" value=""')

    def test_chave_lembrada_vale_so_na_sessao(self):
        self.sincronizado(ha=timedelta(minutes=5))
        self.acessar(Tribunal(consultarProcesso=RESPOSTA_COMPLETA), atualizar=True, chave='111111')
        self.client.logout()
        self.client.force_login(self.user)
        self.client.post(reverse('sistemas:informar_senha', args=[self.eproc.pk]), {'login': '123', 'senha': 's'})
        self.assertContains(self.abrir(Tribunal()), 'name="chave" value=""')

    def test_abrir_documento_leva_a_chave_lembrada(self):
        from .test_documentos import PDF, resposta_base64

        self.sincronizado(ha=timedelta(minutes=5))
        self.acessar(Tribunal(consultarProcesso=RESPOSTA_COMPLETA), atualizar=True, chave='111111')
        tribunal = Tribunal(consultarDocumentosProcesso=resposta_base64(PDF, 'application/pdf'))
        with mock.patch.object(mni.ClienteMNI, '_enviar_bruto', autospec=True, side_effect=tribunal):
            resp = self.client.get(reverse('sistemas:documento', args=[self.eproc.pk, self.amb.pk, NUMERO, 'd1']))
        self.assertEqual(resp.status_code, 200)
        self.assertRegex(tribunal.chamadas[0][1], r'idDocumento>d1</ns\d:idDocumento><ns\d:parametros nome="chave" valor="111111" />')

    def test_processo_so_com_o_registro_leve_sincroniza_por_completo(self):
        m.Processo.objects.create(usuario=self.user, ambiente=self.amb, numero=NUMERO, sincronizado_em=timezone.now())
        tribunal = Tribunal(consultarProcesso=RESPOSTA_COMPLETA)
        self.abrir(tribunal)
        self.assertEqual(tribunal.operacoes, ['consultarProcesso'])
        self.assertIsNotNone(self.registro().cabecalho_sincronizado_em)

    def test_em_sincronizacao_pela_fila_mostra_o_guardado(self):
        self.sincronizado()
        cache.add(sincronizacao._chave_trava_processo(self.user.pk, self.amb.pk, NUMERO), True)
        tribunal = Tribunal()
        with mock.patch.object(mni.ClienteMNI, '_enviar_bruto', autospec=True, side_effect=tribunal):
            acesso = sincronizacao.acessar(self.user, self.amb, '123', 'h', NUMERO, espera=0)
        self.assertEqual(tribunal.chamadas, [])
        self.assertIn('O processo está sendo atualizado em segundo plano.', acesso.aviso)
        self.assertIsNotNone(acesso.resultado.processo)
        self.assertTrue(acesso.em_sincronizacao)  # a tela recarrega quando a fila terminar

    def test_em_sincronizacao_pela_fila_sem_dados_guardados_pede_para_esperar(self):
        cache.add(sincronizacao._chave_trava_processo(self.user.pk, self.amb.pk, NUMERO), True)
        with self.assertRaisesMessage(sincronizacao.EmSincronizacao, 'será exibido assim que terminar'):
            sincronizacao.acessar(self.user, self.amb, '123', 'h', NUMERO, espera=0)

    def test_tela_nao_da_erro_e_recarrega_enquanto_a_fila_sincroniza(self):
        m.Processo.objects.create(usuario=self.user, ambiente=self.amb, numero=NUMERO)  # só o registro leve
        cache.add(sincronizacao._chave_trava_processo(self.user.pk, self.amb.pk, NUMERO), True)
        tribunal = Tribunal()
        relogio = iter(range(0, 10_000, 100))
        with mock.patch.object(sincronizacao, 'monotonic', side_effect=lambda: next(relogio)), \
                mock.patch.object(sincronizacao, 'sleep'):
            resp = self.abrir(tribunal)
        self.assertEqual(tribunal.chamadas, [])
        self.assertContains(resp, 'O processo está sendo sincronizado. Ele será exibido assim que terminar.')
        self.assertContains(resp, 'hx-trigger="load delay:3s"')
        # Terminada a sincronização pela fila, a nova tentativa mostra o processo do banco.
        cache.delete(sincronizacao._chave_trava_processo(self.user.pk, self.amb.pk, NUMERO))
        m.Processo.objects.filter(numero=NUMERO).delete()
        self.sincronizado(ha=timedelta(minutes=1))
        resp = self.abrir(tribunal)
        self.assertEqual(tribunal.chamadas, [])
        self.assertNotContains(resp, 'load delay:3s')
        self.assertContains(resp, 'Sincronizado em ')

    def test_fila_e_captura_cedem_a_vez_a_tela(self):
        from judicial.tasks import capturar_hashes

        self.sincronizado()
        m.Processo.objects.filter(pk=self.registro().pk).update(na_fila_desde=timezone.now())
        sincronizacao.guardar_acesso_da_fila(self.user, self.amb, '123', 'h')
        sincronizacao.agendar_captura(self.registro(), '123', 'h')
        with vez_espionada() as pedidos, mock.patch.object(sincronizacao, 'sleep'), \
                mock.patch('judicial.tasks.sincronizar_fila.apply_async'):
            sincronizacao.processar_fila(TJTO)
            capturar_hashes(self.registro().pk)
        self.assertTrue(pedidos)
        self.assertTrue(all(plano for plano, _ in pedidos))  # todas as requisições da fila e da captura em segundo plano


class TelaNaoEsperaOTribunalTests(Base):
    """Processo com dados guardados e fora da validade: a tela vem do banco e o worker verifica (docs/0005)."""

    def abrir_sem_executar(self, tribunal):
        """Abre a tela sem rodar a verificação agendada (devolve a resposta e o mock do agendamento)."""
        return self.acessar(tribunal, executar=False)

    def verificar(self, tribunal):
        with mock.patch.object(mni.ClienteMNI, '_enviar_bruto', autospec=True, side_effect=tribunal), \
                mock.patch('judicial.tasks.capturar_hashes.apply_async'):
            sincronizacao.verificar(self.registro().pk)

    def test_vencido_vem_do_banco_na_hora_e_agenda_a_verificacao(self):
        self.sincronizado()
        tribunal = Tribunal()
        resp, agendar = self.abrir_sem_executar(tribunal)
        self.assertEqual(tribunal.chamadas, [])  # a tela não falou com o tribunal
        self.assertContains(resp, 'PESSOA AUTORA EXEMPLO')
        self.assertContains(resp, 'Verificando atualizações no tribunal')
        self.assertContains(resp, 'hx-trigger="load delay:3s"')
        agendar.assert_called_once_with((self.registro().pk,))

    def test_recargas_e_outras_abas_nao_agendam_outra_verificacao(self):
        self.sincronizado()
        _, agendar = self.abrir_sem_executar(Tribunal())
        _, outra = self.abrir_sem_executar(Tribunal())
        agendar.assert_called_once()
        outra.assert_not_called()

    def test_verificacao_atualiza_e_a_recarga_para(self):
        self.sincronizado()
        self.abrir_sem_executar(Tribunal())
        tribunal = Tribunal(consultarAlteracao=alteracao(movimentos='m2'), consultarProcesso=RESPOSTA_COMPLETA)
        self.verificar(tribunal)
        self.assertEqual(tribunal.operacoes, ['consultarAlteracao', 'consultarProcesso'])
        resp, agendar = self.abrir_sem_executar(Tribunal())
        agendar.assert_not_called()
        self.assertNotContains(resp, 'load delay:3s')
        self.assertNotContains(resp, 'Verificando atualizações')

    def test_falha_vira_aviso_sem_nova_tentativa_sozinha(self):
        self.sincronizado()
        self.abrir_sem_executar(Tribunal())
        self.verificar(Tribunal(consultarAlteracao=mni.ErroMNI('Não foi possível conectar ao tribunal.')))
        resp, agendar = self.abrir_sem_executar(Tribunal())
        agendar.assert_not_called()
        self.assertContains(resp, 'Não foi possível verificar atualizações no tribunal')
        self.assertContains(resp, 'Exibindo os dados guardados em')
        self.assertNotContains(resp, 'load delay:3s')

    def test_senha_recusada_pede_a_senha_e_depois_verifica_de_novo(self):
        from .test_avisos import RESPOSTA_FALHA_AUTH

        self.sincronizado()
        self.abrir_sem_executar(Tribunal())
        self.verificar(Tribunal(consultarAlteracao=RESPOSTA_FALHA_AUTH.replace(
            b'respostaConsultarAvisosPendentes', b'respostaConsultarAlteracao')))
        resp, _ = self.abrir_sem_executar(Tribunal())
        self.assertContains(resp, 'senha recusada pelo tribunal')
        self.client.post(reverse('sistemas:informar_senha', args=[self.eproc.pk]), {'login': '123', 'senha': 's'})
        _, agendar = self.abrir_sem_executar(Tribunal())
        agendar.assert_called_once()

    def test_com_a_fila_no_processo_nao_agenda(self):
        self.sincronizado()
        cache.add(sincronizacao._chave_trava_processo(self.user.pk, self.amb.pk, NUMERO), True)
        resp, agendar = self.abrir_sem_executar(Tribunal())
        agendar.assert_not_called()
        self.assertContains(resp, 'O processo está sendo atualizado em segundo plano.')
        self.assertContains(resp, 'hx-trigger="load delay:3s"')

    def test_botao_atualizar_continua_esperando_o_tribunal(self):
        self.sincronizado()
        tribunal = Tribunal(consultarAlteracao=alteracao())
        _, agendar = self.acessar(tribunal, atualizar=True, executar=False)
        self.assertEqual(tribunal.operacoes, ['consultarAlteracao'])
        agendar.assert_not_called()

    def test_verificacao_tem_a_prioridade_da_tela(self):
        self.sincronizado()
        self.abrir_sem_executar(Tribunal())
        with vez_espionada() as pedidos:
            sincronizacao.verificar(self.registro().pk)
        self.assertTrue(pedidos)  # a fila cede a vez a ela, que espera mais que uma tela
        self.assertEqual(set(pedidos), {(False, sincronizacao.ESPERA_VERIFICACAO)})


class FilaBase(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch('judicial.tasks.sincronizar_fila.apply_async')
        self.disparo = p.start()
        self.addCleanup(p.stop)

    def leve(self, numero):
        return m.Processo.objects.create(usuario=self.user, ambiente=self.amb, numero=numero)

    def enfileirar(self, *numeros):
        with self.captureOnCommitCallbacks(execute=True):
            return sincronizacao.enfileirar(self.user, self.amb, numeros, '123', 'hash')

    def consultar_avisos(self, *avisos):
        """Consulta de avisos pelo Painel; devolve o tribunal simulado."""
        tribunal = Tribunal(consultarAvisosPendentes=resposta_avisos(*avisos))
        with mock.patch.object(mni.ClienteMNI, '_enviar_bruto', autospec=True, side_effect=tribunal), \
                self.captureOnCommitCallbacks(execute=True):
            self.client.get(reverse('painel:avisos'))
        return tribunal

    def na_fila(self):
        return set(m.Processo.objects.filter(na_fila_desde__isnull=False).values_list('numero', flat=True))


class EnfileirarTests(FilaBase):
    def test_entram_os_leves_e_os_vencidos_e_dispara_a_fila(self):
        self.leve(OUTRO)
        self.sincronizado(ha=timedelta(hours=2))
        self.leve(TERCEIRO).__class__.objects.filter(numero=TERCEIRO).update(
            cabecalho_sincronizado_em=timezone.now(), sincronizado_em=timezone.now() - timedelta(minutes=10))
        self.assertEqual(self.enfileirar(NUMERO, OUTRO, TERCEIRO, '0001234-14.2024.8.27.2729'), 2)
        self.assertEqual(self.na_fila(), {NUMERO, OUTRO})  # o sincronizado há 10 minutos fica de fora
        self.disparo.assert_called_once_with((TJTO,), countdown=0)
        self.assertEqual(sincronizacao.acesso_da_fila(self.user.pk, self.amb.pk), ('123', 'hash'))

    def test_ja_na_fila_nao_entra_de_novo(self):
        self.leve(OUTRO)
        self.enfileirar(OUTRO)
        desde = m.Processo.objects.get(numero=OUTRO).na_fila_desde
        self.assertEqual(self.enfileirar(OUTRO), 0)
        self.assertEqual(m.Processo.objects.get(numero=OUTRO).na_fila_desde, desde)  # mantém a ordem

    def test_sem_nada_na_fila_nao_dispara(self):
        self.sincronizado(ha=timedelta(minutes=1))
        self.assertEqual(self.enfileirar(NUMERO), 0)
        self.disparo.assert_not_called()

    def test_consulta_de_avisos_poe_os_processos_na_fila(self):
        sem_consulta_de_urgentes(self)
        self.client.get(reverse('sistemas:selecionar_ambiente', args=[self.eproc.pk, self.amb.pk]))
        tribunal = self.consultar_avisos(aviso_xml('1', 'INT', NUMERO, '2026-11-20T10:00:00-03:00'),
                                         aviso_xml('2', 'INT', OUTRO, '2026-11-21T10:00:00-03:00'))
        self.assertEqual(tribunal.operacoes, ['consultarAvisosPendentes'])  # nada além dos avisos na tela
        self.assertEqual(self.na_fila(), {NUMERO, OUTRO})
        self.disparo.assert_called_once()

    def test_processo_do_aviso_que_saiu_entra_na_fila_mesmo_sincronizado(self):
        # O aviso deixou de vir: algo mudou no eproc depois da última sincronização (judicial/docs/0012).
        sem_consulta_de_urgentes(self)
        self.client.get(reverse('sistemas:selecionar_ambiente', args=[self.eproc.pk, self.amb.pk]))
        self.consultar_avisos(aviso_xml('1', 'INT', NUMERO, '2026-11-20T10:00:00-03:00'),
                              aviso_xml('2', 'INT', OUTRO, '2026-11-21T10:00:00-03:00'))
        agora = timezone.now()
        m.Processo.objects.update(na_fila_desde=None, cabecalho_sincronizado_em=agora, sincronizado_em=agora)
        self.consultar_avisos(aviso_xml('2', 'INT', OUTRO, '2026-11-21T10:00:00-03:00'))
        # O do aviso que saiu perde a validade e entra; o do aviso que continua, sincronizado agora, fica de fora.
        self.assertEqual(self.na_fila(), {NUMERO})
        self.assertIsNone(m.Processo.objects.get(numero=NUMERO).sincronizado_em)

    def test_sair_e_encerrar_o_acesso_apagam_o_acesso_da_fila(self):
        self.leve(OUTRO)
        self.enfileirar(OUTRO)
        self.client.post(reverse('sistemas:esquecer_senha', args=[self.eproc.pk]))
        self.assertIsNone(sincronizacao.acesso_da_fila(self.user.pk, self.amb.pk))
        self.enfileirar(OUTRO)
        self.client.post(reverse('logout'))
        self.assertIsNone(sincronizacao.acesso_da_fila(self.user.pk, self.amb.pk))


class ProcessarFilaTests(FilaBase):
    def processar(self, tribunal):
        with mock.patch.object(mni.ClienteMNI, '_enviar_bruto', autospec=True, side_effect=tribunal), \
                mock.patch('judicial.tasks.capturar_hashes.apply_async'), \
                mock.patch.object(sincronizacao, 'sleep') as pausa, \
                self.captureOnCommitCallbacks(execute=True):
            sincronizacao.processar_fila(TJTO)
        return pausa

    @override_settings(MNI_FILA_INTERVALO=10)
    def test_um_processo_por_vez_na_ordem_com_intervalo(self):
        self.leve(OUTRO)
        self.leve(NUMERO)
        self.enfileirar(OUTRO)
        self.enfileirar(NUMERO)
        tribunal = Tribunal(consultarProcesso=RESPOSTA_COMPLETA)
        pausa = self.processar(tribunal)
        chamadas = [corpo for op, corpo in tribunal.chamadas]
        self.assertEqual(tribunal.operacoes, ['consultarProcesso', 'consultarProcesso'])
        self.assertIn(OUTRO, chamadas[0])  # quem entrou primeiro sai primeiro
        self.assertIn(NUMERO, chamadas[1])
        self.assertEqual(pausa.call_args_list, [mock.call(10), mock.call(10)])
        self.assertEqual(self.na_fila(), set())
        for numero in (NUMERO, OUTRO):
            registro = m.Processo.objects.get(numero=numero)
            self.assertIsNotNone(registro.sincronizado_em)
            self.assertTrue(registro.polos.exists())  # as partes agora estão na base local

    def test_sincronizado_vencido_so_verifica_alteracoes(self):
        self.sincronizado(ha=timedelta(hours=2))
        self.enfileirar(NUMERO)
        tribunal = Tribunal(consultarAlteracao=alteracao())
        self.processar(tribunal)
        self.assertEqual(tribunal.operacoes, ['consultarAlteracao'])

    def test_sincronizado_depois_de_entrar_na_fila_e_pulado(self):
        self.leve(OUTRO)
        self.enfileirar(OUTRO)
        m.Processo.objects.filter(numero=OUTRO).update(cabecalho_sincronizado_em=timezone.now(),
                                                      sincronizado_em=timezone.now())
        tribunal = Tribunal()
        pausa = self.processar(tribunal)
        self.assertEqual(tribunal.chamadas, [])
        pausa.assert_not_called()
        self.assertEqual(self.na_fila(), set())

    def test_sem_o_acesso_para_e_os_processos_ficam_na_fila(self):
        self.leve(OUTRO)
        self.enfileirar(OUTRO)
        sincronizacao.esquecer_acesso_da_fila(self.user.pk)
        tribunal = Tribunal()
        self.processar(tribunal)
        self.assertEqual(tribunal.chamadas, [])
        self.assertEqual(self.na_fila(), {OUTRO})

    def test_senha_recusada_para_a_fila_e_esquece_o_acesso(self):
        from .test_avisos import RESPOSTA_FALHA_AUTH

        self.leve(OUTRO)
        self.leve(TERCEIRO)
        self.enfileirar(OUTRO, TERCEIRO)
        falha = RESPOSTA_FALHA_AUTH.replace(b'respostaConsultarAvisosPendentes', b'respostaConsultarProcesso')
        tribunal = Tribunal(consultarProcesso=falha)
        self.processar(tribunal)
        self.assertEqual(len(tribunal.chamadas), 1)
        self.assertIsNone(sincronizacao.acesso_da_fila(self.user.pk, self.amb.pk))
        self.assertEqual(len(self.na_fila()), 1)  # o outro continua para a próxima consulta de avisos

    def test_erro_num_processo_nao_para_a_fila(self):
        self.leve(OUTRO)
        self.leve(TERCEIRO)
        self.enfileirar(OUTRO, TERCEIRO)
        tribunal = Tribunal(consultarProcesso=[mni.ErroMNI('fora do ar'), RESPOSTA_COMPLETA])
        self.processar(tribunal)
        self.assertEqual(len(tribunal.chamadas), 2)
        self.assertEqual(self.na_fila(), set())

    def test_outra_execucao_da_mesma_fila_sai_na_hora(self):
        self.leve(OUTRO)
        self.enfileirar(OUTRO)
        cache.add(f'mni:fila:trava:{TJTO}', True)
        tribunal = Tribunal()
        self.processar(tribunal)
        self.assertEqual(tribunal.chamadas, [])
        self.assertEqual(self.na_fila(), {OUTRO})

    def test_rodizio_entre_os_usuarios(self):
        from django.contrib.auth import get_user_model

        bia = get_user_model().objects.create_user('bia', email='bia@exemplo.com', password='x')
        for numero in (NUMERO, OUTRO, TERCEIRO):
            self.leve(numero)
        self.enfileirar(NUMERO, OUTRO, TERCEIRO)  # a Ana chegou primeiro, com 3 processos
        m.Processo.objects.create(usuario=bia, ambiente=self.amb, numero='00077771220258272729')
        with self.captureOnCommitCallbacks(execute=True):
            sincronizacao.enfileirar(bia, self.amb, ['00077771220258272729'], '456', 'hash-bia')
        tribunal = Tribunal(consultarProcesso=RESPOSTA_COMPLETA)
        self.processar(tribunal)
        ordem = [next(n for n in (NUMERO, OUTRO, TERCEIRO, '00077771220258272729') if n in corpo)
                 for _, corpo in tribunal.chamadas]
        # A Bia não espera os 3 processos da Ana: é atendida logo depois do primeiro.
        self.assertEqual(ordem[:2], [NUMERO, '00077771220258272729'])
        self.assertEqual(len(ordem), 4)
        self.assertIn('usuario>456</', tribunal.chamadas[1][1])  # com o acesso da própria Bia

    def test_cada_tribunal_tem_a_sua_fila(self):
        from judicial.models import Ambiente

        outro_tribunal = Ambiente.objects.exclude(url_servico__contains='tjto').first()
        self.assertNotEqual(sincronizacao.tribunal_do_ambiente(outro_tribunal), TJTO)
        m.Processo.objects.create(usuario=self.user, ambiente=outro_tribunal, numero=OUTRO)
        with self.captureOnCommitCallbacks(execute=True):
            sincronizacao.enfileirar(self.user, outro_tribunal, [OUTRO], '123', 'hash')
        self.disparo.assert_called_once_with((sincronizacao.tribunal_do_ambiente(outro_tribunal),), countdown=0)
        self.leve(NUMERO)
        self.enfileirar(NUMERO)
        tribunal = Tribunal(consultarProcesso=RESPOSTA_COMPLETA)
        self.processar(tribunal)  # a fila do TJTO não toca o processo do outro tribunal
        self.assertEqual(len(tribunal.chamadas), 1)
        self.assertIn(NUMERO, tribunal.chamadas[0][1])
        self.assertEqual(self.na_fila(), {OUTRO})

    def test_lista_de_processos_mostra_quem_esta_na_fila(self):
        self.leve(OUTRO)
        self.enfileirar(OUTRO)
        self.client.get(reverse('sistemas:selecionar_ambiente', args=[self.eproc.pk, self.amb.pk]))
        self.assertContains(self.client.get(reverse('processos:lista')), 'Na fila de sincronização')
