"""TPU guardada no banco e atualizada a partir do SGT do CNJ (tpu/docs/0001)."""

from datetime import date
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from judicial.http import Resposta
from tpu import arvore, sgt, sincronizacao
from tpu.models import Complemento, Item, Sincronizacao

NS = 'https://sgt.cloud.cnj.jus.br/api/v1/soap'


def envelope(operacao, corpo):
    return (f'<?xml version="1.0" encoding="UTF-8"?><SOAP-ENV:Envelope '
            f'xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" xmlns:ns1="{NS}" '
            'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
            'xmlns:SOAP-ENC="http://schemas.xmlsoap.org/soap/encoding/"><SOAP-ENV:Body>'
            f'<ns1:{operacao}Response>{corpo}</ns1:{operacao}Response></SOAP-ENV:Body></SOAP-ENV:Envelope>').encode()


def versao(texto='05/11/2026'):
    return envelope('getDataUltimaVersao', f'<return>{texto}</return>')


def itens(*linhas):
    """linhas: (código, pai, nome, glossário em HTML já escapado como o SGT manda)."""
    corpo = ''.join(f'<ns1:Item><cod_item>{c}</cod_item><cod_item_pai>{p or ""}</cod_item_pai><nome>{n}</nome>'
                    f'<dscGlossario>{g}</dscGlossario></ns1:Item>' for c, p, n, g in linhas)
    return envelope('pesquisarItemPublicoWS', f'<return>{corpo}</return>')


def ficha_xml(codigo, pai, nome, **extras):
    campos = {'movimento': f'{nome} de #{{nome_da_parte}}', 'dispositivo_legal': 'CPP', 'artigo': '28-A, § 6º',
              'situacao': 'A', 'cod_item': codigo, 'cod_item_pai': pai, 'nome': nome, 'dat_versao': '2026-04-09',
              'dscGlossario': '', **extras}
    corpo = ''.join(f'<item><key>{k}</key><value>{v}</value></item>' for k, v in campos.items())
    return envelope('getArrayDetalhesItemPublicoWS', f'<return>{corpo}</return>')


COMPLEMENTOS = envelope('getComplementoMovimentoWS', (
    '<return><ns1:ComplementoMovimento><seqComplemento>191</seqComplemento><seqTipoComplemento>11'
    '</seqTipoComplemento><seqComplMov xsi:nil="true"/><dscComplemento>ato_publicado</dscComplemento>'
    '<dscObservacao></dscObservacao><arrayValoresTabelados><SOAP-ENC:Struct><seqComplementoTabelado>7'
    '</seqComplementoTabelado><dscComplementoTabelado>Despacho</dscComplementoTabelado></SOAP-ENC:Struct>'
    '</arrayValoresTabelados><arrayMovimentosVinculados><SOAP-ENC:Struct><movimento>Publicado #{ato_publicado} em '
    '#{data}.</movimento><dispositivo_legal></dispositivo_legal><artigo></artigo><situacao>A</situacao>'
    '<glossario>&lt;p&gt;Publica&amp;ccedil;&amp;atilde;o dos expedientes.&lt;/p&gt;</glossario>'
    '<cod_item>92</cod_item><cod_item_pai>60</cod_item_pai><nome>Publicação</nome></SOAP-ENC:Struct>'
    '</arrayMovimentosVinculados></ns1:ComplementoMovimento></return>'))

MOVIMENTOS = itens((1, None, 'Magistrado', ''), (60, 1, 'Expedição', ''), (92, 60, 'Publicação', ''),
                   (12733, 1, 'Homologação do Acordo de Não Persecução Penal',
                    '&lt;p&gt;Acordo do art. 28-A&amp;nbsp;do CPP.&lt;/p&gt;&lt;p&gt;Segundo par&amp;aacute;grafo&lt;/p&gt;'))
CLASSES = itens((2, None, 'Processo Criminal', ''), (283, 2, 'Ação Penal - Procedimento Ordinário', ''))
ASSUNTOS = itens((287, None, 'DIREITO PENAL', ''), (3370, 287, 'Estelionato', ''))


class SGT:
    """Simula o SGT por operação (SOAPAction) e registra as chamadas, na ordem."""

    def __init__(self, **respostas):
        self.respostas = respostas
        self.chamadas = []

    def __call__(self, url, *, dados, cabecalhos, timeout, limite):
        operacao = cabecalhos['SOAPAction'].strip('"').rsplit('#', 1)[-1]
        corpo = dados.decode()
        if operacao == 'pesquisarItemPublicoWS':
            operacao += ':' + corpo.split('<tipoTabela>')[1][0]
        self.chamadas.append(operacao)
        resposta = self.respostas[operacao]
        if isinstance(resposta, list):
            resposta = resposta.pop(0)
        if isinstance(resposta, Exception):
            raise resposta
        return Resposta(resposta, 'text/xml', 200)


def sgt_completo(versao_texto='05/11/2026', movimentos=MOVIMENTOS):
    return SGT(**{'getDataUltimaVersao': versao(versao_texto), 'pesquisarItemPublicoWS:A': ASSUNTOS,
                  'pesquisarItemPublicoWS:C': CLASSES, 'pesquisarItemPublicoWS:M': movimentos,
                  'getComplementoMovimentoWS': COMPLEMENTOS})


class Base(TestCase):
    def setUp(self):
        cache.clear()
        arvore.limpar()
        self.addCleanup(arvore.limpar)  # a árvore em memória não pode vazar para outros testes

    def simular(self, sgt_simulado):
        p = mock.patch('tpu.sgt.saida.requisitar', side_effect=sgt_simulado)
        p.start()
        self.addCleanup(p.stop)
        return sgt_simulado


class CargaInicial(Base):
    def test_movimentos_e_classes_dos_arquivos_de_antes(self):
        self.assertEqual(Item.objects.filter(tabela='M').count(), 976)
        self.assertEqual(Item.objects.filter(tabela='C').count(), 849)
        self.assertEqual(Item.objects.get(tabela='M', codigo=12733).codigo_pai, 378)
        self.assertEqual(arvore.ancestrais('movimentos', 12733)[:2], [12733, 378])


class ClienteSGT(Base):
    def test_tabela_inteira_com_o_glossario_em_texto(self):
        self.simular(SGT(**{'pesquisarItemPublicoWS:M': MOVIMENTOS}))
        itens_ = {i.codigo: i for i in sgt.tabela_inteira('M')}
        self.assertEqual(itens_[1].codigo_pai, None)
        self.assertEqual(itens_[92].codigo_pai, 60)
        self.assertEqual(itens_[12733].glossario, 'Acordo do art. 28-A do CPP.\nSegundo parágrafo')

    def test_versao_ficha_e_complementos(self):
        self.simular(SGT(getDataUltimaVersao=versao('09/04/2026'), getComplementoMovimentoWS=COMPLEMENTOS,
                         getArrayDetalhesItemPublicoWS=ficha_xml(12733, 1, 'Homologação do ANPP')))
        self.assertEqual(sgt.data_ultima_versao(), date(2026, 4, 9))
        dados = sgt.ficha('M', 12733)
        self.assertEqual((dados['dispositivo_legal'], dados['artigo']), ('CPP', '28-A, § 6º'))
        [c] = sgt.complementos()
        self.assertEqual((c.seq_complemento, c.descricao, c.valores), (191, 'ato_publicado', [[7, 'Despacho']]))
        self.assertEqual(c.movimentos[0]['cod_item'], '92')

    def test_fault_e_falha_de_conexao_viram_erro_sgt(self):
        fault = (b'<?xml version="1.0"?><SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/">'
                 b'<SOAP-ENV:Body><SOAP-ENV:Fault><faultcode>SOAP-ENV:Server</faultcode><faultstring>Erro interno'
                 b'</faultstring></SOAP-ENV:Fault></SOAP-ENV:Body></SOAP-ENV:Envelope>')
        self.simular(SGT(getDataUltimaVersao=[fault, ConnectionResetError('reset')]))
        with self.assertRaisesMessage(sgt.ErroSGT, 'Erro interno'):
            sgt.data_ultima_versao()
        with self.assertRaisesMessage(sgt.ErroSGT, 'Não foi possível conectar'):
            sgt.data_ultima_versao()

    def test_passa_pelo_limitador_dos_tribunais(self):
        """As requisições ao CNJ saem por judicial.http, uma por vez e espaçadas (regra do projeto)."""
        cache.add('mni:trava:cnj.jus.br', 'outro-processo', 60)
        from judicial import limitador

        with limitador.paciencia(0), mock.patch('urllib.request.urlopen') as urlopen, \
                self.assertRaisesMessage(sgt.ErroSGT, 'atendendo outra consulta'):
            sgt.data_ultima_versao()
        urlopen.assert_not_called()


class TpuPequena(Base):
    def setUp(self):
        super().setUp()
        # Uma TPU pequena no lugar da carga inicial, para o SGT simulado não parecer uma resposta quebrada.
        Item.objects.all().delete()
        Item.objects.bulk_create([
            Item(tabela='M', codigo=1, nome='Magistrado'), Item(tabela='M', codigo=60, codigo_pai=1, nome='Expedição'),
            Item(tabela='M', codigo=92, codigo_pai=60, nome='Publicação antiga'),
            Item(tabela='M', codigo=999, codigo_pai=1, nome='Movimento extinto'),
            Item(tabela='C', codigo=2, nome='Processo Criminal'),
        ])


class Sincronizar(TpuPequena):
    def test_versao_nova_grava_as_tabelas_e_os_complementos(self):
        simulado = self.simular(sgt_completo())
        registro = sincronizacao.sincronizar()
        self.assertEqual(registro.situacao, Sincronizacao.Situacao.CONCLUIDA, registro.erro)
        self.assertEqual(simulado.chamadas, ['getDataUltimaVersao', 'pesquisarItemPublicoWS:A',
                                             'pesquisarItemPublicoWS:C', 'pesquisarItemPublicoWS:M',
                                             'getComplementoMovimentoWS'])
        self.assertEqual(registro.versao, date(2026, 11, 5))
        self.assertEqual(sincronizacao.versao_guardada(), date(2026, 11, 5))

    def test_novos_alterados_e_fora_da_tpu(self):
        self.simular(sgt_completo())
        registro = sincronizacao.sincronizar()
        self.assertEqual(registro.contagens['M'], {'total': 4, 'novos': 1, 'alterados': 1, 'removidos': 1})
        self.assertEqual(registro.contagens['A'], {'total': 2, 'novos': 2, 'alterados': 0, 'removidos': 0})
        self.assertEqual(Item.objects.get(tabela='M', codigo=92).nome, 'Publicação')
        extinto = Item.objects.get(tabela='M', codigo=999)
        self.assertIsNotNone(extinto.removido_em)  # fica guardado para os processos antigos
        self.assertEqual(arvore.ancestrais('movimentos', 999), [999, 1])
        self.assertEqual(arvore.ancestrais('assuntos', 3370), [3370, 287])
        self.assertEqual(arvore.nomes('movimentos')[92], 'Publicação')  # a árvore em memória foi renovada

    def test_complementos_e_ficha_dos_movimentos_ligados(self):
        self.simular(sgt_completo())
        sincronizacao.sincronizar()
        c = Complemento.objects.get()
        self.assertEqual((c.descricao, c.valores, c.movimentos), ('ato_publicado', [[7, 'Despacho']], [92]))
        publicacao = Item.objects.get(tabela='M', codigo=92)
        self.assertEqual((publicacao.situacao, publicacao.texto), ('A', 'Publicado #{ato_publicado} em #{data}.'))
        self.assertEqual(publicacao.glossario, 'Publicação dos expedientes.')
        self.assertEqual(publicacao.ficha_versao_tpu, date(2026, 11, 5))

    def test_mesma_versao_nao_baixa_de_novo(self):
        self.simular(sgt_completo())
        sincronizacao.sincronizar()
        simulado = self.simular(sgt_completo())
        registro = sincronizacao.sincronizar()
        self.assertEqual(registro.situacao, Sincronizacao.Situacao.SEM_MUDANCA)
        self.assertEqual(simulado.chamadas, ['getDataUltimaVersao'])
        simulado = self.simular(sgt_completo())
        registro = sincronizacao.sincronizar(forcar=True)
        self.assertEqual(registro.situacao, Sincronizacao.Situacao.CONCLUIDA)
        self.assertEqual(len(simulado.chamadas), 5)

    def test_tabela_muito_menor_que_a_guardada_nao_altera_nada(self):
        Item.objects.bulk_create([Item(tabela='M', codigo=5000 + n, codigo_pai=1, nome=f'M{n}') for n in range(20)])
        self.simular(sgt_completo())
        registro = sincronizacao.sincronizar()
        self.assertEqual(registro.situacao, Sincronizacao.Situacao.FALHA)
        self.assertIn('Nada foi alterado', registro.erro)
        self.assertEqual(Item.objects.get(tabela='M', codigo=92).nome, 'Publicação antiga')
        self.assertFalse(Item.objects.filter(tabela='A').exists())

    def test_falha_no_cnj_registra_o_erro(self):
        self.simular(SGT(getDataUltimaVersao=TimeoutError('lento')))
        registro = sincronizacao.sincronizar()
        self.assertEqual(registro.situacao, Sincronizacao.Situacao.FALHA)
        self.assertIn('demorou demais', registro.erro)
        self.assertIsNone(cache.get(sincronizacao.TRAVA))

    def test_uma_por_vez(self):
        cache.add(sincronizacao.TRAVA, 'outra', 60)
        simulado = self.simular(sgt_completo())
        registro = sincronizacao.sincronizar()
        self.assertEqual(registro.situacao, Sincronizacao.Situacao.FALHA)
        self.assertEqual(simulado.chamadas, [])
        self.assertEqual(cache.get(sincronizacao.TRAVA), 'outra')


class FichaSobDemanda(TpuPequena):
    def test_consulta_uma_vez_por_versao(self):
        self.simular(sgt_completo())
        sincronizacao.sincronizar()
        item = Item.objects.get(tabela='M', codigo=12733)
        simulado = self.simular(SGT(getArrayDetalhesItemPublicoWS=ficha_xml(12733, 1, 'Homologação do ANPP')))
        sincronizacao.consultar_ficha(item)
        sincronizacao.consultar_ficha(item)
        self.assertEqual(simulado.chamadas, ['getArrayDetalhesItemPublicoWS'])
        item.refresh_from_db()
        self.assertEqual((item.situacao, item.dispositivo_legal, item.artigo), ('A', 'CPP', '28-A, § 6º'))
        self.assertEqual(item.ficha['dat_versao'], '2026-04-09')
        # Versão nova da TPU: a ficha guardada fica velha e é consultada de novo.
        self.simular(sgt_completo('01/02/2027'))
        sincronizacao.sincronizar()
        simulado = self.simular(SGT(getArrayDetalhesItemPublicoWS=ficha_xml(12733, 1, 'Homologação do ANPP')))
        sincronizacao.consultar_ficha(Item.objects.get(pk=item.pk))
        self.assertEqual(simulado.chamadas, ['getArrayDetalhesItemPublicoWS'])

    def test_ficha_inexistente(self):
        item = Item.objects.get(tabela='M', codigo=60)
        self.simular(SGT(getArrayDetalhesItemPublicoWS=envelope('getArrayDetalhesItemPublicoWS', '<return/>')))
        with self.assertRaisesMessage(sgt.ErroSGT, 'não tem a ficha'):
            sincronizacao.consultar_ficha(item)


class Admin(Base):
    def setUp(self):
        super().setUp()
        self.admin = get_user_model().objects.create_superuser('admin', 'admin@exemplo.com', 'x')
        self.client.force_login(self.admin)

    def test_telas_de_consulta(self):
        item = Item.objects.get(tabela='M', codigo=12733)
        for url in (reverse('admin:tpu_item_changelist'), reverse('admin:tpu_item_change', args=[item.pk]),
                    reverse('admin:tpu_sincronizacao_changelist'), reverse('admin:tpu_complemento_changelist'),
                    reverse('admin:tpu_item_changelist') + '?q=12733'):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)
        self.assertContains(self.client.get(reverse('admin:tpu_item_change', args=[item.pk])),
                            'Homologação do Acordo de Não Persecução Penal (12733)')

    def test_atualizar_tpu_pelo_admin(self):
        Item.objects.filter(tabela='M').exclude(codigo__in=[1, 60, 92, 12733]).delete()
        Item.objects.filter(tabela='C').exclude(codigo__in=[2, 283]).delete()
        self.simular(sgt_completo())
        with self.captureOnCommitCallbacks(execute=True):
            resposta = self.client.get(reverse('admin:tpu_item_atualizar_tpu'))
        self.assertRedirects(resposta, reverse('admin:tpu_sincronizacao_changelist'), fetch_redirect_response=False)
        registro = Sincronizacao.objects.get()
        self.assertEqual((registro.situacao, registro.usuario), (Sincronizacao.Situacao.CONCLUIDA, self.admin))
        self.assertTrue(Item.objects.filter(tabela='A', codigo=3370).exists())

    def test_em_andamento_nao_inicia_outra(self):
        Sincronizacao.objects.create()
        with self.captureOnCommitCallbacks(execute=True):
            self.client.get(reverse('admin:tpu_item_atualizar_tpu'))
        self.assertEqual(Sincronizacao.objects.count(), 1)

    def test_consultar_ficha_pelo_admin(self):
        item = Item.objects.get(tabela='M', codigo=12733)
        self.simular(SGT(getArrayDetalhesItemPublicoWS=ficha_xml(12733, 378, 'Homologação do ANPP')))
        self.client.get(reverse('admin:tpu_item_consultar_ficha', args=[item.pk]))
        item.refresh_from_db()
        self.assertEqual(item.dispositivo_legal, 'CPP')

    def test_quem_nao_e_administrador_nao_consulta_o_cnj(self):
        from django.contrib.auth.models import Permission

        equipe = get_user_model().objects.create_user('equipe', 'equipe@exemplo.com', 'x', is_staff=True)
        equipe.user_permissions.add(*Permission.objects.filter(content_type__app_label='tpu', codename__startswith='view'))
        self.client.force_login(equipe)
        simulado = self.simular(sgt_completo())
        self.assertEqual(self.client.get(reverse('admin:tpu_item_changelist')).status_code, 200)
        self.client.get(reverse('admin:tpu_item_atualizar_tpu'))
        self.assertFalse(Sincronizacao.objects.exists())
        self.assertEqual(simulado.chamadas, [])
