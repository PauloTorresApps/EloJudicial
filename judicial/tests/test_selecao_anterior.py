"""A tela do processo marca de novo a última seleção ingerida (judicial/docs/0027)."""
from datetime import datetime, timezone as tz
from unittest import mock

from django.contrib.auth import get_user_model

from ingestao.models import ArquivoIngerido, LoteIngestao
from judicial import mni, selecao_documentos
from judicial.models import TipoDocumentoMarcado
from judicial.tests.test_processos import NUMERO, RESPOSTA_PROCESSO, Base, _Toggles

# No exemplo: d1, d1a e d2 nos eventos 1 e 2 (até 2025-06-01); d3 no evento 3 (2026-11-05). d1 é o único de tipo marcado.
ANTES_DO_EVENTO_3 = datetime(2026, 1, 1, tzinfo=tz.utc)
DEPOIS_DE_TUDO = datetime(2026, 12, 1, tzinfo=tz.utc)


class SelecaoAnteriorTests(Base):
    RESPOSTA = RESPOSTA_PROCESSO.replace(b'<ns1:codigoTipoDocumentoLocal>58<', b'<ns1:codigoTipoDocumentoLocal>1<')

    def ingerido(self, ids, em, usuario=None, numero=NUMERO):
        lote = LoteIngestao.objects.create(usuario=usuario or self.user, ambiente=self.amb1, numero_processo=numero,
                                           login='123')
        LoteIngestao.objects.filter(pk=lote.pk).update(criado_em=em)
        for i in ids:
            ArquivoIngerido.objects.create(lote=lote, id_documento=i)
        return lote

    def abrir(self, **params):
        self.informar_senha()
        resultado = mni.ClienteMNI300.interpretar_processo(self.RESPOSTA)
        with mock.patch.object(mni, 'consultar_processo', return_value=resultado), \
                mock.patch.object(mni, 'descrever_competencia'):
            return self.client.get(self.url_dados(self.amb1), params)

    def marcados(self, resp):
        return {i for i, marcado in _Toggles(resp.content.decode()).marcados.items() if marcado}

    def test_sem_ingestao_fica_a_selecao_pelo_tipo(self):
        resp = self.abrir()
        self.assertEqual(self.marcados(resp), {'d1'})
        self.assertNotContains(resp, 'da sua última ingestão')

    def test_reabre_com_o_que_foi_ingerido(self):
        # d1 (tipo marcado) foi desmarcado e d1a e d2 marcados à mão: é isso que volta.
        self.ingerido(['d1a', 'd2'], DEPOIS_DE_TUDO)
        resp = self.abrir()
        self.assertEqual(self.marcados(resp), {'d1a', 'd2'})
        self.assertContains(resp, 'Marcados os 2 documentos da sua última ingestão')
        self.assertContains(resp, '?marcar=tipo')

    def test_vale_o_lote_mais_recente(self):
        self.ingerido(['d1', 'd2'], ANTES_DO_EVENTO_3)
        self.ingerido(['d2'], DEPOIS_DE_TUDO)
        self.assertEqual(self.marcados(self.abrir()), {'d2'})

    def test_eventos_posteriores_seguem_a_regra_de_sempre(self):
        self.ingerido(['d2'], ANTES_DO_EVENTO_3)
        resp = self.abrir()
        self.assertEqual(self.marcados(resp), {'d2'})  # d3, do evento novo, não é de tipo marcado
        self.assertContains(resp, 'nenhum documento de tipo marcado')
        TipoDocumentoMarcado.objects.create(sistema=self.eproc, codigo='16', descricao='CERTIDÃO')
        resp = self.abrir()
        self.assertEqual(self.marcados(resp), {'d2', 'd3'})
        self.assertContains(resp, 'e 1 de evento posterior a ela, pelo tipo')

    def test_marcar_tipo_ignora_a_ingestao(self):
        self.ingerido(['d2'], DEPOIS_DE_TUDO)
        resp = self.abrir(marcar='tipo')
        self.assertEqual(self.marcados(resp), {'d1'})
        self.assertContains(resp, '?atualizar=1&marcar=tipo')  # o Atualizar mantém a escolha

    def test_ingestao_de_outro_usuario_nao_conta(self):
        beto = get_user_model().objects.create_user('beto', email='beto@exemplo.com', password='x')
        self.ingerido(['d2'], DEPOIS_DE_TUDO, usuario=beto)
        self.assertEqual(self.marcados(self.abrir()), {'d1'})

    def test_lote_sem_documento_da_tabela_fica_pelo_tipo(self):
        self.ingerido(['outro'], DEPOIS_DE_TUDO)
        self.assertEqual(self.marcados(self.abrir()), {'d1'})

    def test_sugestao_da_sintese_prevalece(self):
        self.ingerido(['d1a'], DEPOIS_DE_TUDO)
        self.informar_senha()
        selecao_documentos.sugerir_selecao(self.user, self.amb1, NUMERO, ['d2'], 3)
        self.assertEqual(self.marcados(self.abrir(marcar='sugestao')), {'d2'})
