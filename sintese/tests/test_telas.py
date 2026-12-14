"""Telas, estimativa e confirmação do dono (planos/sintese.md, S9), com o cliente do OpenRouter simulado."""
from django.template import Context, Template
from django.test import RequestFactory
from django.urls import reverse

from sintese import execucao as fluxo
from sintese import fonte, llm, perspectiva, progresso
from sintese.models import DecisaoGate, Execucao, VersaoSintese
from sintese.tests.test_consolidacao import TEXTO_DECISAO, BaseConsolidacao, delta, item, narrativa
from sintese.tests.test_fonte import DECISAO, NUMERO
from sintese.tests.test_fundacao import sintese
from sintese.tests.test_vinculos import peca, residuo

Estado = Execucao.Estado
NEUTRA = {'perspectiva': 'neutra'}


@sintese(HABILITADO=True)
class Telas(BaseConsolidacao):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.ana)

    def url(self, nome, e):
        return reverse(f'sintese:{nome}', args=[e.pk])

    def gerar_pela_tela(self, perspectiva='neutra'):
        with self.captureOnCommitCallbacks(execute=True):
            resposta = self.client.post(reverse('sintese:gerar', args=[self.ambiente.pk, NUMERO]),
                                        {'perspectiva': perspectiva})
        e = Execucao.objects.order_by('-pk').first()
        self.assertRedirects(resposta, self.url('execucao', e))
        e.refresh_from_db()
        return e

    def aprovar_e_gerar(self, perspectiva='neutra'):
        """Gera pela tela, aprova a estimativa e roda o pipeline com as respostas simuladas."""
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        self.simulado = self.simular(peca('decisao', resultado='deferido', trecho=TEXTO_DECISAO), residuo('sem_vinculo'),
                                     delta([item(situacao='deferido')]), narrativa())
        e = self.gerar_pela_tela(perspectiva)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.url('aprovar', e))
        e.refresh_from_db()
        return e

    def decidir(self, e, decisao, **dados):
        return self.client.post(self.url('decidir', e), {'decisao': decisao, **dados}, follow=True)

    # --- gerar e estimar ---------------------------------------------------------------------------

    def test_gerar_prepara_e_mostra_a_estimativa_antes_de_gastar(self):
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        simulado = self.simular()
        e = self.gerar_pela_tela()
        self.assertEqual(e.estado, Estado.PREPARADA)
        simulado.assert_not_called()
        pagina = self.client.get(self.url('execucao', e))
        self.assertContains(pagina, 'Estimativa de custo')
        self.assertContains(pagina, 'Aprovar e gerar')

    # --- perspectiva pelo polo (sintese/docs/0012 e 0015) -------------------------------------------

    def partes_do_polo(self, codigo):
        return [p.nome for p in fonte.partes(self.ana, self.processo.pk) if p.polo == codigo]

    def test_gerar_sempre_pede_a_perspectiva_pelo_polo(self):
        url = reverse('sintese:gerar', args=[self.ambiente.pk, NUMERO])
        pagina = self.client.get(url, {'voltar_para': '/processo/'})
        self.assertContains(pagina, 'Sob a perspectiva de qual polo?')
        self.assertContains(pagina, 'value="AT"', count=1)  # um só, com as duas partes do polo
        self.assertContains(pagina, 'value="PA"', count=1)
        self.assertContains(pagina, '; '.join(self.partes_do_polo('AT')))
        self.assertContains(pagina, 'Polo ativo')
        self.assertContains(pagina, 'value="neutra"')
        resposta = self.client.post(url, {'voltar_para': '/processo/'})  # sem escolher
        self.assertRedirects(resposta, f'{url}?voltar_para=%2Fprocesso%2F', fetch_redirect_response=False)
        self.assertFalse(Execucao.objects.exists())

    def test_voltar_para_outro_site_e_ignorado(self):
        resposta = self.client.post(reverse('sintese:gerar', args=[self.ambiente.pk, '00000000000000000000']),
                                    {'voltar_para': 'https://exemplo.com/'})
        self.assertRedirects(resposta, reverse('sintese:sinteses'), fetch_redirect_response=False)

    def test_polo_que_nao_existe_e_recusado(self):
        url = reverse('sintese:gerar', args=[self.ambiente.pk, NUMERO])
        resposta = self.client.post(url, {'perspectiva': 'VI'}, follow=True)
        self.assertContains(resposta, 'Escolha a perspectiva da síntese entre os polos do processo.')
        self.assertFalse(Execucao.objects.exists())

    def test_perspectiva_do_polo_orienta_a_narrativa_e_aparece_na_sintese(self):
        e = self.aprovar_e_gerar('AT')
        self.assertEqual(e.perspectiva, {'polo': 'AT', 'polo_descricao': 'Polo ativo'})
        mensagens = [m['content'] for m in self.simulado.call_args_list[-1].args[0]['messages']]
        [instrucao] = [m for m in mensagens if m.startswith('PERSPECTIVA DA SÍNTESE')]
        self.assertIn('polo "AT · Polo ativo"', instrucao)
        for nome in self.partes_do_polo('AT'):  # a instrução não traz nomes (sigilo): o índice já os relaciona ao polo
            self.assertNotIn(nome, instrucao)
        for chamada in self.simulado.call_args_list[:-1]:  # análise, vínculo e estado continuam neutros
            self.assertNotIn('PERSPECTIVA DA SÍNTESE', str(chamada.args[0]['messages']))
        self.assertIn('- Perspectiva: Polo ativo', e.versoes.get().markdown)
        self.assertContains(self.client.get(self.url('execucao', e)), 'perspectiva: Polo ativo')

    def test_visao_neutra_nao_manda_instrucao(self):
        e = self.aprovar_e_gerar()
        self.assertEqual(e.perspectiva, {})
        self.assertNotIn('PERSPECTIVA DA SÍNTESE', str(self.simulado.call_args_list[-1].args[0]['messages']))
        self.assertIn('- Perspectiva: visão neutra (nenhum polo)', e.versoes.get().markdown)

    def test_outra_perspectiva_refaz_a_preparada(self):
        e = self.gerar_pela_tela()
        nova = self.gerar_pela_tela('PA')
        self.assertNotEqual(nova.pk, e.pk)
        e.refresh_from_db()
        self.assertEqual(e.estado, Estado.DESCARTADA)
        self.assertEqual(e.transicoes.get(para=Estado.DESCARTADA).motivo, 'outra perspectiva escolhida; preparada de novo')
        self.assertEqual(nova.perspectiva['polo'], 'PA')

    def test_preparada_com_a_parte_de_um_polo_vale_como_o_polo(self):
        """Execução anterior à 0015, com uma parte: escolher o polo dela não refaz a preparação."""
        e = self.gerar_pela_tela('AT')
        nome = self.partes_do_polo('AT')[1]
        Execucao.objects.filter(pk=e.pk).update(perspectiva={'nome': nome, 'polo': 'AT', 'polo_descricao': 'Polo ativo'})
        self.assertEqual(self.gerar_pela_tela('AT').pk, e.pk)
        e.refresh_from_db()
        self.assertEqual(e.estado, Estado.PREPARADA)
        self.assertContains(self.client.get(self.url('execucao', e)), f'perspectiva: {nome} (polo ativo)')

    def test_outra_perspectiva_com_a_execucao_em_andamento_avisa(self):
        e = self.gerar_pela_tela()
        Execucao.objects.filter(pk=e.pk).update(estado=Estado.MAPEANDO)  # já aprovada: o custo começou
        resposta = self.client.post(reverse('sintese:gerar', args=[self.ambiente.pk, NUMERO]),
                                    {'perspectiva': 'AT'}, follow=True)
        self.assertEqual(Execucao.objects.count(), 1)
        self.assertContains(resposta, 'Descarte-a para gerar com outra.')
        e.refresh_from_db()
        self.assertEqual(e.perspectiva, {})

    def test_gerar_de_novo_reaproveita_a_execucao_em_andamento(self):
        e = self.gerar_pela_tela()
        self.client.post(reverse('sintese:gerar', args=[self.ambiente.pk, NUMERO]), NEUTRA)
        self.assertEqual(Execucao.objects.count(), 1)
        self.assertEqual(e.estado, Estado.PREPARADA)

    def test_desmarcar_na_nova_ingestao_tambem_conta_como_mudanca(self):
        """Ingeriu a decisão, preparou; ingeriu de novo sem ela: a preparação ficou velha e a nova não a usa (0018)."""
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        e = self.gerar_pela_tela()
        self.assertTrue(e.documentos.filter(id_documento=DECISAO).exclude(arquivo=None).exists())
        self.assertNotContains(self.client.get(self.url('execucao', e)), 'Há documentos ingeridos depois')

        outro = self.processo.documentos.exclude(id_documento=DECISAO).first().id_documento
        self.ingerir(self.ana, outro, novo_lote=True)
        self.assertContains(self.client.get(self.url('execucao', e)), 'Há documentos ingeridos depois desta preparação.')
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('sintese:gerar', args=[self.ambiente.pk, NUMERO]), NEUTRA)
        nova = Execucao.objects.order_by('-pk').first()
        self.assertNotEqual(nova.pk, e.pk)
        self.assertFalse(nova.documentos.filter(id_documento=DECISAO).exclude(arquivo=None).exists())

    def test_ingerir_depois_da_preparacao_prepara_de_novo(self):
        e = self.gerar_pela_tela()  # a decisão ainda não foi ingerida
        self.assertTrue(e.alertas.filter(regra='decisao_nao_ingerida').exists())
        self.assertNotContains(self.client.get(self.url('execucao', e)), 'Preparar de novo')

        self.com_paginas(DECISAO, TEXTO_DECISAO)
        pagina = self.client.get(self.url('execucao', e))
        self.assertContains(pagina, 'Há documentos ingeridos depois desta preparação.')
        self.assertNotContains(pagina, 'Decisões não ingeridas')

        with self.captureOnCommitCallbacks(execute=True):
            resposta = self.client.post(reverse('sintese:gerar', args=[self.ambiente.pk, NUMERO]), NEUTRA)
        nova = Execucao.objects.order_by('-pk').first()
        self.assertRedirects(resposta, self.url('execucao', nova))
        e.refresh_from_db()
        self.assertEqual((e.estado, nova.estado), (Estado.DESCARTADA, Estado.PREPARADA))
        self.assertFalse(nova.alertas.filter(regra='decisao_nao_ingerida').exists())
        self.assertNotContains(self.client.get(self.url('execucao', nova)), 'Preparar de novo')

    def test_processo_nao_consultado(self):
        resposta = self.client.post(reverse('sintese:gerar', args=[self.ambiente.pk, '00000000000000000000']), follow=True)
        self.assertContains(resposta, 'Consulte o processo antes')
        self.assertFalse(Execucao.objects.exists())

    def test_estimativa_desconta_o_que_esta_no_cache(self):
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        e = self.gerar_pela_tela()
        antes = llm.estimar_execucao(e)
        self.assertEqual((antes.unidades, antes.no_cache, antes.fases), (1, 0, 1))
        self.assertGreater(antes.total, 0)
        u = e.unidades.get()
        from sintese.esquemas import VERSAO_EXTRACAO_PECA
        from sintese.models import Extracao
        Extracao.objects.create(usuario=self.ana, unidade_sha256=u.sha256, resultado={}, versao_esquema=VERSAO_EXTRACAO_PECA,
                                retrato_hash=llm.hash_do_retrato(e.perfis['mapear']))
        depois = llm.estimar_execucao(e)
        self.assertEqual((depois.unidades, depois.no_cache, depois.mapear), (0, 1, 0))

    # --- revisar e decidir -------------------------------------------------------------------------

    def test_aprovar_gera_e_a_revisao_mostra_a_sintese_com_citacoes_clicaveis(self):
        e = self.aprovar_e_gerar()
        self.assertEqual(e.estado, Estado.CONSOLIDADA)
        self.assertEqual(e.transicoes.get(para=Estado.MAPEANDO).autor, self.ana)
        pagina = self.client.get(self.url('execucao', e))
        arquivo = e.documentos.get(id_documento=DECISAO).arquivo_id
        self.assertContains(pagina, f'href="{reverse("ingestao:texto", args=[arquivo])}"')
        self.assertContains(pagina, 'evento 2.1, 0002_001_DECDESPA1</a>]')
        self.assertNotContains(pagina, DECISAO)
        self.assertContains(pagina, 'Confirmar')

    def test_confirmar(self):
        e = self.aprovar_e_gerar()
        self.decidir(e, 'confirmar', versao=1)
        e.refresh_from_db()
        self.assertEqual(e.estado, Estado.CONFIRMADA)
        d = DecisaoGate.objects.get(execucao=e)
        self.assertEqual((d.usuario, d.versao_resultante.numero, d.escore), (self.ana, 1, e.escore))
        self.assertEqual(fluxo.sintese_confirmada(self.ana, self.processo), e.versoes.get())

    def test_confirmar_disponibiliza_o_documento_em_md_e_pdf(self):
        e = self.aprovar_e_gerar()
        self.assertEqual(self.client.get(reverse('sintese:baixar', args=[e.pk, 'pdf'])).status_code, 404)
        pagina = self.decidir(e, 'confirmar', versao=1)
        self.assertContains(pagina, 'O documento está disponível em PDF e Markdown.')
        self.assertContains(pagina, reverse('sintese:baixar', args=[e.pk, 'pdf']))

        md = self.client.get(reverse('sintese:baixar', args=[e.pk, 'md']))
        self.assertEqual(md['Content-Type'], 'text/markdown; charset=utf-8')
        self.assertEqual(md['Content-Disposition'], f'attachment; filename="sintese-{NUMERO}-v1.md"')
        texto = md.content.decode()
        self.assertIn('[evento 2.1, 0002_001_DECDESPA1]', texto)
        self.assertNotIn(DECISAO, texto)
        self.assertIn('## Confirmação', texto)
        self.assertIn('Versão 1 (gerada)', texto)

        pdf = self.client.get(reverse('sintese:baixar', args=[e.pk, 'pdf']))
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        self.assertTrue(pdf.content.startswith(b'%PDF-'))
        self.assertEqual(self.client.get(reverse('sintese:baixar', args=[e.pk, 'txt'])).status_code, 404)

    def test_documento_e_da_versao_editada_e_confirmada(self):
        e = self.aprovar_e_gerar()
        self.decidir(e, 'editar', versao=1, texto='# Texto revisto\n\n- **item** com “aspas” e travessão — ok')
        self.decidir(e, 'confirmar', versao=2)
        md = self.client.get(reverse('sintese:baixar', args=[e.pk, 'md'])).content.decode()
        self.assertTrue(md.startswith('# Texto revisto'))
        self.assertIn('Versão 2 (editada pelo usuário)', md)
        self.assertTrue(self.client.get(reverse('sintese:baixar', args=[e.pk, 'pdf'])).content.startswith(b'%PDF-'))

    def test_documento_de_outro_usuario(self):
        e = self.aprovar_e_gerar()
        self.decidir(e, 'confirmar', versao=1)
        self.client.force_login(self.beto)
        self.assertEqual(self.client.get(reverse('sintese:baixar', args=[e.pk, 'md'])).status_code, 404)

    def test_versao_desatualizada_e_recusada(self):
        e = self.aprovar_e_gerar()
        self.decidir(e, 'editar', versao=1, texto='# Outro texto')
        resposta = self.decidir(e, 'confirmar', versao=1)
        self.assertContains(resposta, 'A síntese mudou desde que você abriu a tela')
        e.refresh_from_db()
        self.assertEqual(e.estado, Estado.CONSOLIDADA)

    def test_editar_cria_versao_com_diff_e_ainda_pede_confirmacao(self):
        e = self.aprovar_e_gerar()
        original = e.versoes.get().markdown
        self.decidir(e, 'editar', versao=1, texto=original + '\nObservação do revisor.')
        nova = VersaoSintese.objects.get(execucao=e, numero=2)
        self.assertEqual((nova.origem, nova.versao_base.numero), (VersaoSintese.Origem.EDITADA, 1))
        pagina = self.client.get(self.url('execucao', e))
        self.assertContains(pagina, 'Diferenças para a versão 1')
        self.assertContains(pagina, '+ Observação do revisor.')
        self.decidir(e, 'confirmar', versao=2)
        self.assertEqual(fluxo.sintese_confirmada(self.ana, self.processo), nova)

    def test_rejeitar_exige_comentario(self):
        e = self.aprovar_e_gerar()
        self.assertContains(self.decidir(e, 'rejeitar', versao=1), 'Diga por que')
        self.decidir(e, 'rejeitar', versao=1, comentario='Faltou a audiência.')
        e.refresh_from_db()
        self.assertEqual(e.estado, Estado.REJEITADA)
        self.assertIsNone(fluxo.sintese_confirmada(self.ana, self.processo))

    def test_descartar_a_estimativa(self):
        e = self.gerar_pela_tela()
        self.decidir(e, 'descartar')
        e.refresh_from_db()
        self.assertEqual(e.estado, Estado.DESCARTADA)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.url('aprovar', e))
        e.refresh_from_db()
        self.assertEqual(e.estado, Estado.DESCARTADA)

    # --- acompanhamento, histórico, isolamento -----------------------------------------------------

    def test_andamento_recarrega_quando_a_etapa_espera_o_usuario(self):
        e = self.gerar_pela_tela()
        self.assertEqual(self.client.get(self.url('andamento', e))['HX-Refresh'], 'true')

    def test_revisao_mostra_as_etapas_concluidas_com_cada_peca_e_fase(self):
        e = self.aprovar_e_gerar()
        pagina = self.client.get(self.url('execucao', e))
        self.assertContains(pagina, 'x-data="etapasDaSintese()"')
        for nome in ('Análise das peças', 'Ligação entre as peças', 'Redação das fases', 'Sua revisão'):
            self.assertContains(pagina, nome)
        self.assertContains(pagina, 'elo-etapa--aguardando')  # a revisão espera o dono
        self.assertContains(pagina, 'class="elo-etapa-item elo-etapa-item--ok"')
        self.assertNotContains(pagina, ' open>')  # nada em curso: as etapas vêm fechadas

    def test_andamento_traz_o_spinner_da_peca_em_processamento(self):
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        e = self.gerar_pela_tela()
        fluxo.iniciar_mapeamento(e)  # aprovada, sem rodar as tarefas
        unidade = e.unidades.get()
        with progresso.processando('unidade', unidade.pk, prazo=60):
            fragmento = self.client.get(self.url('andamento', e))
        self.assertContains(fragmento, 'class="elo-etapa-item elo-etapa-item--processando"')
        self.assertContains(fragmento, 'progress_activity')
        self.assertContains(fragmento, 'em processamento')
        self.assertContains(fragmento, ' open>')  # a etapa em curso vem aberta

    def test_historico_mostra_modelo_e_custo(self):
        e = self.aprovar_e_gerar()
        pagina = self.client.get(reverse('sintese:sintese', args=[e.sintese_id]))
        self.assertContains(pagina, 'qwen/qwen3.7-flash')
        self.assertContains(pagina, 'US$ 0,00')

    def test_execucao_de_outro_usuario(self):
        e = self.gerar_pela_tela()
        self.client.force_login(self.beto)
        for nome in ('execucao', 'andamento'):
            self.assertEqual(self.client.get(self.url(nome, e)).status_code, 404)
        self.assertEqual(self.decidir(e, 'descartar').status_code, 404)

    def test_botao_nas_telas_do_processo_e_do_lote(self):
        request = RequestFactory().get('/processo/')
        request.user = self.ana
        modelo = Template('{% load sintese %}{% botao_sintese ambiente numero %}')
        html = modelo.render(Context({'request': request, 'ambiente': self.ambiente.pk, 'numero': NUMERO}))
        self.assertIn('Gerar síntese', html)
        self.assertIn(reverse('sintese:gerar', args=[self.ambiente.pk, NUMERO]) + '?voltar_para=%2Fprocesso%2F', html)
        # Primeira visita: a tela é montada antes de a consulta guardar o processo; o botão aparece assim mesmo.
        self.assertIn('Gerar síntese', modelo.render(Context({'request': request, 'ambiente': self.ambiente.pk,
                                                              'numero': '00000000000000000000'})))

    @sintese(HABILITADO=False)
    def test_botao_some_com_o_modulo_desligado(self):
        request = RequestFactory().get('/processo/')
        request.user = self.ana
        html = Template('{% load sintese %}{% botao_sintese a n %}').render(
            Context({'request': request, 'a': self.ambiente.pk, 'n': NUMERO}))
        self.assertNotIn('Gerar síntese', html)

    def test_versao_antiga_com_doc_id_nao_mostra_o_id(self):
        e = self.aprovar_e_gerar()
        v = e.versoes.get()
        VersaoSintese.objects.create(execucao=e, numero=2, markdown=f'# Síntese\n\nDecisão [doc:{DECISAO}].\n',
                                     origem=VersaoSintese.Origem.EDITADA, ultimo_documento=v.ultimo_documento)
        pagina = self.client.get(self.url('execucao', e))
        self.assertNotContains(pagina, DECISAO)
        self.assertContains(pagina, 'evento 2.1, 0002_001_DECDESPA1</a>]')
        self.assertContains(pagina, 'Decisão [evento 2.1, 0002_001_DECDESPA1].\n</textarea>')

    def test_execucao_parada_nao_bloqueia_uma_nova(self):
        from datetime import timedelta
        from unittest import mock
        from django.utils import timezone
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        self.simular(peca('decisao', resultado='deferido', trecho=TEXTO_DECISAO))
        e = self.gerar_pela_tela()
        with mock.patch('sintese.tasks.vincular_execucao.delay'), self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.url('aprovar', e))  # o MAP termina e a vinculação nunca roda
        e.refresh_from_db()
        self.assertEqual(e.estado, Estado.MAPEADA)
        self.client.post(reverse('sintese:gerar', args=[self.ambiente.pk, NUMERO]), NEUTRA)
        self.assertEqual(Execucao.objects.count(), 1)  # ainda dentro do prazo: é a mesma
        depois = timezone.now() + fluxo.sem_andamento() + timedelta(minutes=1)
        with mock.patch('django.utils.timezone.now', return_value=depois), self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('sintese:gerar', args=[self.ambiente.pk, NUMERO]), NEUTRA)
        e.refresh_from_db()
        self.assertEqual(e.estado, Estado.FALHOU)
        self.assertIn('Interrompida', e.transicoes.get(para=Estado.FALHOU).motivo)
        self.assertEqual(Execucao.objects.order_by('-pk').first().estado, Estado.PREPARADA)

    def test_preparada_esperando_o_dono_nao_e_interrompida(self):
        from datetime import timedelta
        from django.utils import timezone
        e = self.gerar_pela_tela()
        self.assertFalse(fluxo.interromper_se_parada(e, agora=timezone.now() + timedelta(days=3)))
