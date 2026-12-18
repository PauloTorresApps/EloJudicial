"""Tela inicial: processos com avisos pendentes, agrupados por tipo de comunicação."""

from datetime import date, datetime, timezone as tz
from unittest import mock
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from judicial import mni, wsdl
from judicial.avisos import (
    ABERTAS, AGUARDANDO_ABERTURA, AGUARDANDO_AUDIENCIA, OUTROS, PETICOES, agrupar_peticoes, agrupar_por_tipo, agrupar_urgentes, resumir_audiencias, resumir_prazos,
    separar_por_situacao, situacao_de_abertura,
)
from judicial.mni.comum import formatar_numero_processo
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


class GruposPorTipoDePeticaoTests(TestCase):
    TERCEIRO = '00055551220258272729'

    def aviso(self, pk, numero, dia, peticao='', tipo='INT'):
        return AvisoPendente(pk=pk, tipo_codigo=tipo, numero_processo=numero,
                             data_disponibilizacao=datetime(2026, 11, dia, tzinfo=tz.utc),
                             parametros=[['tipoPeticao', peticao]] if peticao else [])

    def test_peticoes_nos_cartoes_das_caixinhas_do_eproc(self):
        avisos = [
            self.aviso(1, NUMERO, 1, 'RELATÓRIO FINAL IPL'), self.aviso(2, OUTRO, 2, 'DILIGÊNCIA CUMPRIDA COTA/MP'),
            self.aviso(3, self.TERCEIRO, 3, 'PEDIDO DE DILAÇÃO DE PRAZO'), self.aviso(4, OUTRO, 4, 'Apreciação MP'),
            self.aviso(5, NUMERO, 5, 'PETIÇÃO NOVA'), self.aviso(6, OUTRO, 6, 'RELATÓRIO FINAL IPL'),
        ]
        grupos = agrupar_peticoes(avisos)
        self.assertEqual([g.titulo for g in grupos], ['Relatório Final - Polícia', 'Pedidos de Dilação de Prazo',
                                                      'Pedidos de Apreciação do MP', 'PETIÇÃO NOVA'])
        self.assertTrue(all(g.por_peticao for g in grupos))
        relatorio = grupos[0]
        self.assertEqual([p.numero for p in relatorio.processos], [OUTRO, NUMERO])  # o aviso mais recente primeiro
        self.assertEqual((relatorio.total_avisos, len(relatorio.processos)), (3, 2))
        self.assertEqual(sum(g.total_avisos for g in grupos), len(avisos))  # cada aviso num grupo só

    def test_peticoes_numa_secao_propria_fora_do_aguardando_abertura(self):
        avisos = [self.aviso(1, NUMERO, 1, 'RELATÓRIO FINAL IPL'), self.aviso(2, OUTRO, 2)]
        for a in avisos:
            a.situacao_tribunal = 'Aguardando Abertura'
        secoes = {s.codigo: s for s in separar_por_situacao(avisos)}
        self.assertEqual([g.titulo for g in secoes[AGUARDANDO_ABERTURA].grupos], ['Intimações'])
        self.assertEqual([g.titulo for g in secoes[PETICOES].grupos], ['Relatório Final - Polícia'])

    def test_todo_aviso_aparece_e_e_contado_uma_vez(self):
        situacoes = ['Aberto', 'Aguardando Abertura', '', 'Outra coisa']
        peticoes = ['', 'RELATÓRIO FINAL IPL', 'APRECIAÇÃO MP', 'QUALQUER']
        avisos = []
        for i in range(1, 41):
            a = self.aviso(i, f'{i % 7:020d}', i % 28 + 1, peticoes[i % 4], tipo=['INT', 'CIT', 'IAD', 'XYZ', ''][i % 5])
            a.situacao_tribunal = situacoes[i % 4]
            a.data_audiencia = datetime(2027, 1, 1, tzinfo=tz.utc) if i % 3 == 0 else None
            avisos.append(a)
        secoes = separar_por_situacao(avisos)
        nos_grupos = [a.pk for s in secoes for g in s.grupos for p in g.processos for a in p.avisos]
        self.assertEqual(sorted(nos_grupos), [a.pk for a in avisos])  # todos, cada um uma vez
        self.assertEqual(sum(s.total_avisos for s in secoes), len(avisos))

    def test_complemento_e_espacos(self):
        self.assertEqual(self.aviso(1, NUMERO, 1, '  PETIÇÃO - complemento ').tipo_peticao, 'PETIÇÃO - complemento')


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
        """Por padrão com o toggle "Todos os prazos" ligado (mostra todas as seções); todos_prazos=None: desligado."""
        params = {k: v for k, v in {'todos_prazos': 'true', **params}.items() if v is not None}
        tribunal = Tribunal(consultarAvisosPendentes=resposta)
        with mock.patch.object(mni.ClienteMNI, '_enviar_bruto', autospec=True, side_effect=tribunal):
            resp = self.client.get(reverse('painel:avisos'), params)
        return resp, tribunal


class SepararPorSituacaoTests(TestCase):
    def aviso(self, pk, situacao, tipo='INT', audiencia=None):
        return AvisoPendente(pk=pk, tipo_codigo=tipo, numero_processo=f'{pk:020d}', situacao_tribunal=situacao,
                             data_audiencia=audiencia)

    def test_prazo_aberto_em_ordem_de_vencimento(self):
        def aberto(pk, final=None, disponivel='2026-11-20'):
            a = self.aviso(pk, 'Aberto')
            a.parametros = [['finalPrazo', final]] if final else []
            a.data_disponibilizacao = datetime.fromisoformat(f'{disponivel}T10:00:00-03:00')
            return a
        avisos = [aberto(1, '20261220235959'), aberto(2), aberto(3, '20261210235959'),
                  aberto(4, '20261215235959'), aberto(5, disponivel='2026-11-25')]
        abertas = next(s for s in separar_por_situacao(avisos) if s.codigo == ABERTAS)
        # Quem vence primeiro no topo; sem a data do tribunal, no fim, do mais recente ao mais antigo.
        self.assertEqual([p.avisos[0].pk for p in abertas.grupos[0].processos], [3, 4, 1, 5, 2])
        # As demais etapas continuam do aviso mais recente ao mais antigo.
        self.assertEqual([p.avisos[0].pk for p in agrupar_por_tipo(avisos)[0].processos], [5, 1, 2, 3, 4])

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
        # Na ordem do trabalho: ciência → prazo → petição → audiência.
        self.assertEqual([s.codigo for s in secoes], [AGUARDANDO_ABERTURA, ABERTAS])
        self.assertEqual((secoes[1].total_avisos, secoes[1].grupos), (0, []))
        self.assertEqual((secoes[0].total_avisos, secoes[0].total_processos), (2, 2))
        self.assertEqual([g.codigo for g in secoes[0].grupos], ['INT', 'URG'])
        secoes = separar_por_situacao([self.aviso(1, ''), self.aviso(2, '', 'IAD', datetime(2026, 12, 9, tzinfo=tz.utc))])
        self.assertEqual([s.codigo for s in secoes], [AGUARDANDO_ABERTURA, ABERTAS, AGUARDANDO_AUDIENCIA, OUTROS])
        self.assertEqual([s.titulo for s in secoes[2:]], ['Aguardando audiência', 'Outros avisos'])


class ResumoDePrazosTests(TestCase):
    def aviso(self, final=None):
        return AvisoPendente(parametros=[['finalPrazo', final]] if final else [])

    def test_proximo_prazo_final_e_os_que_vencem_logo(self):
        avisos = [self.aviso('20261215120000'), self.aviso('20261209120000'), self.aviso('20261210120000'),
                  self.aviso('20261201120000'), self.aviso()]  # vencido e sem prazo ficam de fora
        resumo = resumir_prazos(avisos, date(2026, 12, 8))
        self.assertEqual((resumo.proximo, resumo.dias, resumo.em_breve), (date(2026, 12, 9), 1, 2))

    def test_sem_prazo_final(self):
        resumo = resumir_prazos([self.aviso()], date(2026, 12, 8))
        self.assertEqual((resumo.proximo, resumo.dias, resumo.em_breve), (None, None, 0))


class ResumoDeAudienciasTests(TestCase):
    def aviso(self, pk, numero, quando):
        return AvisoPendente(pk=pk, numero_processo=numero, data_audiencia=quando)

    def test_audiencias_de_hoje_em_ordem_e_a_proxima(self):
        brasilia = ZoneInfo('America/Sao_Paulo')
        avisos = [
            self.aviso(1, NUMERO, datetime(2026, 12, 9, 15, 30, tzinfo=brasilia)),
            self.aviso(2, OUTRO, datetime(2026, 12, 9, 9, 0, tzinfo=brasilia)),
            self.aviso(3, NUMERO, datetime(2026, 12, 9, 15, 30, tzinfo=brasilia)),  # a mesma audiência: conta uma vez
            self.aviso(4, OUTRO, datetime(2026, 12, 11, 14, 0, tzinfo=brasilia)),
            self.aviso(5, OUTRO, datetime(2026, 12, 8, 14, 0, tzinfo=brasilia)),  # já passou
            AvisoPendente(pk=6, numero_processo=NUMERO),  # sem audiência
        ]
        with timezone.override(brasilia):
            resumo = resumir_audiencias(avisos, date(2026, 12, 9))
            self.assertEqual([(a.horario.strftime('%H:%M'), a.aviso.pk) for a in resumo.hoje], [('09:00', 2), ('15:30', 1)])
            self.assertEqual(resumo.proxima, datetime(2026, 12, 11, 14, 0, tzinfo=brasilia))

    def test_sem_audiencias(self):
        resumo = resumir_audiencias([AvisoPendente(pk=1)], date(2026, 12, 9))
        self.assertEqual((resumo.hoje, resumo.proxima), ([], None))


class PainelDoDiaTests(Base):
    """Atenção (urgentes e prazos), audiências de hoje e a Fila de trabalho por etapa (docs/0014)."""

    def test_atencao_e_audiencias_lado_a_lado_antes_da_fila(self):
        self.informar_senha()
        resp, _ = self.consultar(resposta_avisos(
            aviso_xml('1', 'INT', NUMERO, '2026-11-20T10:00:00-03:00', status='Aguardando Abertura')))
        html = resp.content.decode()
        hoje = html[html.index('class="elo-hoje"'):html.index('id="fila-de-trabalho"')]
        self.assertLess(hoje.index('>Precisa da sua atenção<'), hoje.index('>Audiências de hoje<'))
        self.assertIn('Nenhum aviso urgente e nenhum prazo em curso.', hoje)
        self.assertIn('Nenhuma audiência hoje.', hoje)
        self.assertNotIn('id="aba-audiencia"', html)  # a etapa só aparece quando há aviso

    def test_audiencias_de_hoje_na_pauta(self):
        self.informar_senha()
        hoje = timezone.localdate()
        audiencia = (aviso_xml('1', 'IAD', NUMERO, '2026-11-20T10:00:00-03:00')
                     .replace('</ns2:avisos>', f'<ns1:outroParametro nome="dataAudiencia" valor="{hoje:%Y%m%d}143000"/>'
                                               '<ns1:outroParametro nome="statusAudiencia" valor="DESIGNADA"/></ns2:avisos>'))
        resp, _ = self.consultar(resposta_avisos(audiencia))
        self.assertContains(resp, '1 no total')
        self.assertContains(resp, '<span class="elo-pauta-hora">14:30</span>', html=False)
        self.assertContains(resp, 'Audiência designada')
        self.assertContains(resp, f'aria-label="Abrir o processo {formatar_numero_processo(NUMERO)}"')
        self.assertContains(resp, 'id="aba-audiencia"')  # e a etapa na Fila de trabalho

    def test_etapas_com_os_totais_e_os_prazos_que_vencem_logo(self):
        self.informar_senha()
        respostas = resposta_avisos(
            aviso_xml('1', 'INT', NUMERO, '2026-11-20T10:00:00-03:00', status='Aberto', final='20261209120000'),
            aviso_xml('2', 'CIT', OUTRO, '2026-11-21T10:00:00-03:00', status='Aguardando Abertura'),
            aviso_xml('3', 'INT', OUTRO, '2026-11-22T10:00:00-03:00', status='Aguardando Abertura'),
        )
        with mock.patch('django.utils.timezone.localdate', return_value=date(2026, 12, 8)):
            resp, _ = self.consultar(respostas)
        html = resp.content.decode()
        self.assertContains(resp, '2 processos com 3 avisos pendentes')
        # Cada aba leva à lista da sua etapa; abre na primeira etapa com avisos.
        self.assertLess(html.index('id="aba-aguardando"'), html.index('id="aba-abertas"'))
        self.assertContains(resp, 'aria-controls="secao-abertas"')
        self.assertContains(resp, "x-on:click=\"etapa = 'abertas'\"", count=2)  # a aba e o "Ver prazos"
        self.assertContains(resp, "etapa: 'aguardando'")
        self.assertContains(resp, 'processo · 2 avisos')  # aguardando: o mesmo processo
        self.assertContains(resp, 'class="elo-atencao-item elo-atencao-prazo"')  # sempre âmbar, como no canvas
        self.assertContains(resp, '1 prazo vence nos próximos 5 dias')
        self.assertContains(resp, 'O primeiro vence <strong>amanhã, 09/12/2026</strong>', html=False)

    def test_nota_dos_urgentes_no_plural(self):
        self.informar_senha()
        resp, _ = self.consultar(resposta_avisos(
            aviso_xml('1', 'URG', NUMERO, '2026-11-20T10:00:00-03:00', status='Aguardando Abertura'),
            aviso_xml('2', 'URG', NUMERO, '2026-11-21T10:00:00-03:00', status='Aguardando Abertura'),
            aviso_xml('3', 'URG', OUTRO, '2026-11-22T10:00:00-03:00', status='Aguardando Abertura'),
        ))
        self.assertContains(resp, '2 processos com urgentes</span>', html=False)

    def test_filtro_todos_os_prazos_acompanha_o_resumo_redesenhado(self):
        self.informar_senha()
        resp, _ = self.consultar(SEM_AVISOS, todos_prazos='true')
        self.assertContains(resp, 'id="todos-prazos" name="todos_prazos" value="true" class="elo-switch" checked')
        self.assertContains(resp, 'Nenhum aviso pendente guardado')


class GruposPorPeticaoNaTelaTests(Base):
    def test_tipo_de_peticao_em_cartao_proprio(self):
        self.informar_senha()
        com_peticao = aviso_xml('1', 'INT', NUMERO, '2026-11-20T10:00:00-03:00', status='Aguardando Abertura').replace(
            '</ns2:avisos>', '<ns1:outroParametro nome="tipoPeticao" valor="RELATÓRIO FINAL IPL"/></ns2:avisos>')
        resp, _ = self.consultar(resposta_avisos(
            com_peticao, aviso_xml('2', 'INT', OUTRO, '2026-11-21T10:00:00-03:00', status='Aguardando Abertura')))
        html = resp.content.decode()
        aguardando, peticoes = html.index('id="secao-aguardando"'), html.index('id="secao-peticoes"')
        self.assertLess(aguardando, peticoes)
        self.assertNotIn('Relatório Final - Polícia', html[aguardando:peticoes])  # a petição sai do aguardando
        secao = html[peticoes:]
        # Cartão como a caixinha do eproc, com o ícone de petição; em cada aviso, o tipo de petição.
        self.assertIn('description</span>Relatório Final - Polícia', secao)
        self.assertIn('title="Tipo de petição">Relatório final ipl</span>', secao)
        self.assertContains(resp, 'id="aba-peticoes"')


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
        # Urgentes no topo, antes da Fila de trabalho, sempre visíveis, aviso por aviso.
        self.assertLess(html.index('id="avisos-urgentes"'), html.index('id="fila-de-trabalho"'))
        # Sem situação do prazo nem audiência, os avisos ficam em "Outros avisos", depois das demais etapas.
        inicio = html.index('id="secao-outros"')
        self.assertLess(html.index('id="secao-aguardando"'), html.index('id="secao-abertas"'))
        self.assertLess(html.index('id="secao-abertas"'), inicio)
        # Nas etapas, uma linha por tipo, com a lista recolhida (o urgente também aparece no grupo do seu tipo).
        posicoes = [html.index(t, inicio) for t in ('Citações', 'Intimações', 'Urgentes', 'Outras comunicações (XYZ)')]
        self.assertEqual(posicoes, sorted(posicoes))
        self.assertEqual(html.count('x-data="{ aberta: false }"'), 4)
        self.assertNotIn('x-data="{ aberta: true }"', html)
        self.assertContains(resp, '1 processo com urgente</span>', html=False)
        self.assertContains(resp, '2 processos com 5 avisos pendentes')
        # Intimações: o mesmo processo, dois avisos.
        self.assertRegex(html[inicio:], r'(?s)Intimações\s.*?<strong>1</strong></td>\s*<td class="elo-fila-numero">2</td>')
        self.assertContains(resp, 'Movimento do aviso 4')
        self.assertContains(resp, 'Prazo: 5 dias')
        self.assertContains(resp, 'elo-etiqueta--novo">novo</span>', count=6)  # 5 avisos recebidos agora; o urgente aparece 2 vezes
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
        self.assertLess(aguardando, html.index('Movimento do aviso 2'))
        self.assertLess(html.index('Movimento do aviso 2'), abertas)
        self.assertLess(abertas, html.index('Movimento do aviso 1'))
        self.assertLess(html.index('id="avisos-urgentes"'), aguardando)  # urgentes no topo, antes das etapas
        # Nas abas, os totais da etapa: aguardando (1 processo, 2 avisos) e prazo aberto (1 processo, 1 aviso).
        self.assertContains(resp, 'processo · 2 avisos</span>', html=False)
        self.assertContains(resp, 'processo · 1 aviso</span>', html=False)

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
        self.assertIn('Nenhum aviso nesta etapa.', html[html.index('id="secao-abertas"'):])

    def test_avisos_guardados_aparecem_ja_na_pagina(self):
        self.informar_senha()
        self.consultar()
        resp = self.pagina()
        self.assertContains(resp, 'Urgentes')
        self.assertContains(resp, 'Movimento do aviso 1')
        self.assertContains(resp, 'Última consulta em')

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

    def test_toggle_ligado_por_padrao_mesmo_sem_preferencia_gravada(self):
        self.user.preferencia_judicial.delete()
        self.assertTrue(avisos_todos_prazos(self.user))

    def test_toggle_todos_os_prazos_so_filtra_a_exibicao(self):
        self.informar_senha()
        resp = self.pagina()
        self.assertContains(resp, 'id="todos-prazos"')
        self.assertContains(resp, 'class="elo-switch" checked')  # ligado por padrão
        self.assertContains(resp, 'hx-include="#todos-prazos"', count=2)  # consulta automática e botão
        self.assertContains(resp, 'hx-get="/painel/avisos/?so_filtro=1" hx-trigger="change"')
        self.assertTrue(avisos_todos_prazos(self.user))
        respostas = resposta_avisos(
            aviso_xml('1', 'INT', NUMERO, '2026-11-20T10:00:00-03:00', status='Aberto', final='20261209120000'),
            aviso_xml('2', 'INT', OUTRO, '2026-11-21T10:00:00-03:00', status='Aguardando Abertura'),
        )

        # Desligado: a consulta ao tribunal pede todos os prazos mesmo assim; a tela esconde os abertos.
        # O dia fica fixo antes do prazo final do aviso 1 (09/12): o destaque só mostra prazos de hoje em diante.
        with mock.patch('django.utils.timezone.localdate', return_value=date(2026, 12, 8)):
            resp, tribunal = self.consultar(respostas, todos_prazos=None)
        self.assertIn('nome="todosPrazos" valor="true"', tribunal.chamadas[0][1])
        self.assertEqual(AvisoPendente.objects.filter(pendente=True).count(), 2)
        self.assertNotContains(resp, 'id="secao-abertas"')
        self.assertNotContains(resp, 'Movimento do aviso 1')
        self.assertContains(resp, 'Movimento do aviso 2')
        self.assertContains(resp, 'elo-atencao-prazo')  # o próximo prazo final não some com o filtro
        self.assertFalse(avisos_todos_prazos(self.user))
        self.assertNotContains(self.pagina(), 'class="elo-switch" checked')  # a posição fica guardada

        # Ligado pelo toggle: redesenha sem consultar o tribunal e a posição fica guardada.
        with mock.patch.object(mni.ClienteMNI, '_enviar_bruto') as enviar:
            resp = self.client.get(reverse('painel:avisos'), {'so_filtro': '1', 'todos_prazos': 'true'})
        enviar.assert_not_called()
        self.assertContains(resp, 'id="secao-abertas"')
        self.assertContains(resp, 'Movimento do aviso 1')
        self.assertContains(resp, 'class="elo-switch" checked')
        self.assertTrue(avisos_todos_prazos(self.user))
        self.assertContains(self.pagina(), 'class="elo-switch" checked')

        # Ligado também numa consulta: o envelope continua igual.
        _, tribunal = self.consultar(respostas)
        self.assertIn('nome="todosPrazos" valor="true"', tribunal.chamadas[0][1])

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
            resp = self.client.get(reverse('painel:avisos'), {'todos_prazos': 'true'})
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
        bloco = html[html.index('id="avisos-urgentes"'):html.index('id="fila-de-trabalho"')]
        self.assertIn('Movimento do aviso 7', bloco)
        self.assertIn('Intimação de decisão', bloco)  # no bloco, o tipo de cada urgente
        self.assertNotIn('Movimento do aviso 8', bloco)
        self.assertContains(resp, '1 processo com urgente</span>', html=False)
        secoes = html[html.index('id="fila-de-trabalho"'):]
        self.assertIn('elo-etiqueta--urgente">urgente</span>', secoes)  # etiqueta no grupo do tipo (Intimações de decisão)
        self.assertContains(self.client.get(reverse('processos:lista')), 'elo-etiqueta--urgente">urgente</span>', count=1)

    def test_reconhece_como_urgente_aviso_ja_guardado(self):
        self.informar_senha()
        self.consultar_duas(resposta_avisos(), resposta_avisos(URGENTE_IDC))
        self.assertFalse(AvisoPendente.objects.get(id_aviso='7').urgente)
        self.consultar_duas(resposta_avisos(URGENTE_IDC), resposta_avisos(URGENTE_IDC))
        self.assertTrue(AvisoPendente.objects.get(id_aviso='7').urgente)

    def test_deixa_de_ser_urgente_quando_sai_da_consulta_de_urgentes(self):
        self.informar_senha()
        self.consultar_duas(resposta_avisos(URGENTE_IDC), resposta_avisos(URGENTE_IDC))
        self.assertTrue(AvisoPendente.objects.get(id_aviso='7').urgente)
        resp, _ = self.consultar_duas(resposta_avisos(), resposta_avisos(URGENTE_IDC))
        self.assertFalse(AvisoPendente.objects.get(id_aviso='7').urgente)
        self.assertNotContains(resp, 'aria-label="Avisos urgentes"')
        self.assertContains(resp, '0 novos, 1 atualizado, 0 saíram')

    def test_urgente_que_sai_do_tribunal_sai_do_painel(self):
        self.informar_senha()
        self.consultar_duas(resposta_avisos(URGENTE_IDC), resposta_avisos(URGENTE_IDC, COMUM_INT))
        resp, _ = self.consultar_duas(resposta_avisos(), resposta_avisos(COMUM_INT))
        self.assertFalse(AvisoPendente.objects.get(id_aviso='7').pendente)
        self.assertNotContains(resp, 'Movimento do aviso 7')
        self.assertNotContains(resp, 'aria-label="Avisos urgentes"')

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

    def test_urgente_sem_identificador_continua_urgente(self):
        self.informar_senha()
        sem_id = URGENTE_IDC.replace('<ns1:idAviso>7</ns1:idAviso>', '<ns1:idAviso></ns1:idAviso>')
        self.consultar_duas(resposta_avisos(sem_id), resposta_avisos(sem_id, COMUM_INT))
        self.assertTrue(AvisoPendente.objects.get(id_aviso='').urgente)
        self.assertEqual(AvisoPendente.objects.count(), 2)

    def test_falha_ao_gravar_os_urgentes_nao_esconde_o_erro_da_consulta_geral(self):
        self.informar_senha()
        with mock.patch('judicial.avisos._sincronizar', side_effect=RuntimeError('banco')):
            resp, _ = self.consultar_duas(resposta_avisos(URGENTE_IDC), mni.ErroMNI('Não foi possível conectar ao tribunal.'))
        self.assertContains(resp, 'Não foi possível conectar ao tribunal.')

    def test_erro_na_consulta_geral_mantem_os_urgentes(self):
        self.informar_senha()
        resp, _ = self.consultar_duas(resposta_avisos(URGENTE_IDC), mni.ErroMNI('Não foi possível conectar ao tribunal.'))
        self.assertContains(resp, 'Não foi possível conectar ao tribunal.')
        self.assertContains(resp, 'elo-atencao-item is-urgente')
        self.assertTrue(AvisoPendente.objects.get(id_aviso='7').urgente)


class LinhaDoProcessoNoPainelTests(Base):
    """Cada processo numa linha compacta: juízo, partes com o nome do polo dado pelo tribunal, classe e assunto."""

    def gravar_processo(self):
        from judicial import models as m
        p = m.Processo.objects.create(usuario=self.user, ambiente=self.amb, numero=NUMERO, classe_descricao='Inquérito Policial',
                                      orgao_julgador_nome='Vara Exemplo')
        for codigo, descricao, nomes in (('AT', 'AUTOR', ['POLÍCIA CIVIL/TO']), ('PA', 'INVESTIGADO', ['A APURAR', 'FULANO'])):
            polo = m.Polo.objects.create(processo=p, codigo=codigo, descricao=descricao)
            for ordem, nome in enumerate(nomes):
                m.Parte.objects.create(polo=polo, ordem=ordem, pessoa=m.Pessoa.objects.create(processo=p, nome=nome))
        m.ProcessoAssunto.objects.create(processo=p, ordem=1, descricao='Furto, Crimes contra o Patrimônio, DIREITO PENAL')
        m.ProcessoAssunto.objects.create(processo=p, ordem=2, principal=True,
                                         descricao='Estelionato, Crimes contra o Patrimônio, DIREITO PENAL')
        return p

    def test_juizo_partes_com_rotulo_classe_e_assunto_principal(self):
        self.gravar_processo()
        self.informar_senha()
        resp, _ = self.consultar(resposta_avisos(aviso_xml('1', 'INT', NUMERO, '2026-11-20T10:00:00-03:00')))
        self.assertContains(resp, '<span class="elo-rotulo">Juízo:</span> Vara Exemplo')
        self.assertContains(resp, '<dt class="elo-rotulo">AUTOR</dt>')
        self.assertContains(resp, '<dd>POLÍCIA CIVIL/TO</dd>')
        self.assertContains(resp, '<dt class="elo-rotulo">INVESTIGADO</dt>')
        self.assertContains(resp, '<dd>A APURAR e mais 1</dd>')
        self.assertContains(resp, 'rowspan="1">Inquérito Policial</td>')
        # O assunto principal, só o primeiro nível; o caminho inteiro no title.
        self.assertContains(resp, 'title="Estelionato, Crimes contra o Patrimônio, DIREITO PENAL">Estelionato</td>')

    def test_sem_o_processo_gravado_mostra_o_destinatario(self):
        self.informar_senha()
        resp, _ = self.consultar(resposta_avisos(aviso_xml('1', 'INT', NUMERO, '2026-11-20T10:00:00-03:00')))
        self.assertContains(resp, '<dt class="elo-rotulo">Destinatário</dt>')
        self.assertContains(resp, '<dd>DESTINATÁRIO EXEMPLO</dd>')
        self.assertContains(resp, '<span class="elo-rotulo">Juízo:</span> Vara Exemplo')  # o órgão vem no próprio aviso

    def test_os_dois_cartoes_do_processo_tem_partes_e_assunto(self):
        self.gravar_processo()
        self.informar_senha()
        resp, _ = self.consultar(resposta_avisos(
            aviso_xml('1', 'INT', NUMERO, '2026-11-20T10:00:00-03:00', status='Aguardando Abertura'),
            aviso_xml('2', 'CIT', NUMERO, '2026-11-21T10:00:00-03:00', status='Aguardando Abertura'),
        ))
        self.assertContains(resp, '<dd>POLÍCIA CIVIL/TO</dd>', count=2)
        self.assertContains(resp, '>Estelionato</td>', count=2)


class SincronizacaoDosAvisosTests(Base):
    """Os avisos guardados espelham a última consulta completa ao tribunal (judicial/docs/0012)."""

    AGUARDANDO = aviso_xml('1', 'INT', NUMERO, '2026-11-20T10:00:00-03:00', status='Aguardando Abertura')
    OUTRO_AVISO = aviso_xml('2', 'CIT', OUTRO, '2026-11-21T10:00:00-03:00', status='Aguardando Abertura')

    def test_aviso_guardado_recebe_a_situacao_atual_do_tribunal(self):
        self.informar_senha()
        self.consultar(resposta_avisos(self.AGUARDANDO))
        aviso = AvisoPendente.objects.get()
        consulta_de_origem = aviso.consulta_id
        # Movimentado no próprio eproc: o prazo foi aberto lá.
        resp, _ = self.consultar(resposta_avisos(aviso_xml('1', 'INT', NUMERO, '2026-11-20T10:00:00-03:00', status='Aberto',
                                                           inicio='20261201000000', final='20261215235959')))
        aviso.refresh_from_db()
        self.assertEqual(aviso.situacao_tribunal, 'Aberto')
        self.assertIn(['finalPrazo', '20261215235959'], aviso.parametros)
        self.assertEqual(aviso.consulta_id, consulta_de_origem)  # a consulta de origem não muda
        self.assertGreater(aviso.visto_em, aviso.recebido_em)
        self.assertEqual(AvisoPendente.objects.count(), 1)
        html = resp.content.decode()
        self.assertLess(html.index('id="secao-aguardando"'), html.index('id="secao-abertas"'))
        self.assertLess(html.index('id="secao-abertas"'), html.index('Movimento do aviso 1'))
        self.assertContains(resp, '0 novos, 1 atualizado, 0 saíram')

    def test_novos_atualizados_e_os_que_sairam(self):
        self.informar_senha()
        self.consultar(resposta_avisos(self.AGUARDANDO, self.OUTRO_AVISO))
        resp, _ = self.consultar(resposta_avisos(
            self.AGUARDANDO.replace('Movimento do aviso 1', 'Movimento corrigido'),
            aviso_xml('3', 'INT', OUTRO, '2026-11-22T10:00:00-03:00', status='Aguardando Abertura'),
        ))
        self.assertContains(resp, '1 novo, 1 atualizado, 1 saiu')
        self.assertEqual(set(AvisoPendente.objects.filter(pendente=True).values_list('id_aviso', flat=True)), {'1', '3'})
        self.assertContains(resp, 'Movimento corrigido')
        self.assertNotContains(resp, 'Movimento do aviso 2')

    def test_consulta_recusada_nao_retira_nada(self):
        self.informar_senha()
        self.consultar(resposta_avisos(self.AGUARDANDO))
        recusada = resposta_avisos().replace(b'<ns1:sucesso>true', b'<ns1:sucesso>false')
        self.assertIn(b'<ns1:sucesso>false', recusada)
        resp, _ = self.consultar(recusada)
        self.assertTrue(AvisoPendente.objects.get().pendente)
        self.assertContains(resp, 'Movimento do aviso 1')

    def test_resposta_no_limite_do_tribunal_nao_retira_nada(self):
        from judicial import avisos

        self.informar_senha()
        self.consultar(resposta_avisos(self.AGUARDANDO, self.OUTRO_AVISO))
        with mock.patch.object(avisos, 'LIMITE_RETORNO_AVISOS', 1):
            resp, _ = self.consultar(resposta_avisos(self.AGUARDANDO))  # pode ter vindo cortada
        self.assertEqual(AvisoPendente.objects.filter(pendente=True).count(), 2)
        self.assertContains(resp, 'a lista pode estar incompleta')
        self.assertContains(resp, 'Movimento do aviso 2')

    def test_aviso_sem_identificador_e_reconhecido_pelo_processo_tipo_e_data(self):
        self.informar_senha()
        sem_id = aviso_xml('', 'INT', NUMERO, '2026-11-20T10:00:00-03:00', status='Aguardando Abertura')
        self.consultar(resposta_avisos(sem_id))
        resp, _ = self.consultar(resposta_avisos(sem_id))
        self.assertContains(resp, 'sem alterações')
        self.assertEqual(AvisoPendente.objects.count(), 1)
        outro_dia = sem_id.replace('2026-11-20', '2026-11-21')
        resp, _ = self.consultar(resposta_avisos(outro_dia))
        self.assertContains(resp, '1 novo, 0 atualizados, 1 saiu')

    def test_data_sem_fuso_nao_conta_como_alteracao(self):
        self.informar_senha()
        sem_fuso = aviso_xml('1', 'INT', NUMERO, '2026-11-20T10:00:00', status='Aguardando Abertura')
        self.consultar(resposta_avisos(sem_fuso))
        resp, _ = self.consultar(resposta_avisos(sem_fuso))
        self.assertContains(resp, 'sem alterações')

    def test_urgente_com_prazo_aberto_continua_no_topo_com_o_filtro_desligado(self):
        self.informar_senha()
        urgente_aberto = aviso_xml('4', 'URG', OUTRO, '2026-11-23T10:00:00-03:00', status='Aberto',
                                   final='20261209120000')
        # O dia fica fixo antes do prazo final (09/12): o destaque só mostra prazos de hoje em diante.
        with mock.patch('django.utils.timezone.localdate', return_value=date(2026, 12, 8)):
            resp, _ = self.consultar(resposta_avisos(urgente_aberto, self.AGUARDANDO), todos_prazos=None)
        html = resp.content.decode()
        self.assertNotIn('id="secao-abertas"', html)
        self.assertIn('Movimento do aviso 4', html[html.index('id="avisos-urgentes"'):html.index('id="fila-de-trabalho"')])
        self.assertContains(resp, 'elo-atencao-prazo')

    def test_ultima_consulta_e_a_geral_bem_sucedida(self):
        from judicial.avisos import ultima_consulta

        self.informar_senha()
        self.consultar(resposta_avisos(self.AGUARDANDO))
        geral = ConsultaAvisos.objects.get()
        ConsultaAvisos.objects.create(usuario=self.user, ambiente=self.amb, login='123', resposta=b'', sucesso=False)
        ConsultaAvisos.objects.create(usuario=self.user, ambiente=self.amb, login='123', resposta=b'', sucesso=True,
                                      tipos_aviso='URG')
        self.assertEqual(ultima_consulta(self.user, self.amb), geral.realizada_em)

