"""Sincronização dos processos (judicial/docs/0001): leitura completa, consultarAlteracao, gravação por conjunto."""

from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from judicial import mni, sincronizacao, wsdl
from judicial import models_processos as m
from judicial.models import SistemaJudicial
from judicial.tasks import capturar_hashes

from . import sem_consulta_de_urgentes
from .test_avisos import RESPOSTA_FALHA_AUTH, WSDL, _Resposta

DADOS = Path(__file__).parent / 'dados'
RESPOSTA_COMPLETA = (DADOS / 'processo_eproc_completo.xml').read_bytes()
NUMERO = '00012341420248272729'

_ENVELOPE = ('<?xml version="1.0"?><SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" '
             'xmlns:ns1="http://www.cnj.jus.br/mni/v300/intercomunicacao" '
             'xmlns:ns2="http://www.cnj.jus.br/mni/v300/tipos-servico-intercomunicacao" '
             'xmlns:ns3="http://www.cnj.jus.br/mni/v300/"><SOAP-ENV:Body>{}</SOAP-ENV:Body></SOAP-ENV:Envelope>')
_RECIBO = ('<ns2:recibo><ns1:sucesso>{}</ns1:sucesso><ns1:mensagens><ns1:descritivo>{}</ns1:descritivo>'
           '<ns1:codigo>0</ns1:codigo><ns1:codigoUnico/><ns1:tipo>INFORMACAO</ns1:tipo></ns1:mensagens></ns2:recibo>')


def alteracao(cabecalho='c1', movimentos='m1', documentos='d1'):
    hashes = ''.join(
        f'<ns2:{nome}><ns1:hash>{valor}</ns1:hash><ns1:algoritmo>SHA-1</ns1:algoritmo></ns2:{nome}>'
        for nome, valor in (('hashCabecalho', cabecalho), ('hashMovimentacoes', movimentos), ('hashDocumentos', documentos))
    )
    corpo = f'<ns3:respostaConsultarAlteracao>{_RECIBO.format("true", "Consulta realizada com sucesso")}{hashes}</ns3:respostaConsultarAlteracao>'
    return _ENVELOPE.format(corpo).encode()


ALTERACAO_FALHA = _ENVELOPE.format(
    f'<ns3:respostaConsultarAlteracao>{_RECIBO.format("false", "Processo não encontrado. [x]")}</ns3:respostaConsultarAlteracao>'
).encode()

# Resposta com só os movimentos (incluirCabecalho=false): sem dadosBasicos, sem partes, sem documentos.
SO_MOVIMENTOS = _ENVELOPE.format(
    '<ns3:respostaConsultarProcesso>' + _RECIBO.format('true', 'Processo consultado com sucesso')
    + f'<ns2:processo><ns1:numeroProcesso>{NUMERO}</ns1:numeroProcesso>'
    '<ns1:movimento dataHora="2026-11-20T10:00:00-03:00" idMovimento="3"><ns1:complemento>Prazo: 5 dias</ns1:complemento>'
    '<ns1:movimentoLocal codigoMovimento="540400415" codigoPaiNacional="12265" descricao="Intimação Eletrônica - Expedida"/></ns1:movimento>'
    '<ns1:movimento dataHora="2025-10-08T09:15:00-03:00" idMovimento="2"><ns1:movimentoLocal codigoMovimento="241701" codigoPaiNacional="11010" descricao="Despacho - Mero expediente"/>'
    '<ns1:idDocumentoVinculado>771759925656162374261585145934</ns1:idDocumentoVinculado></ns1:movimento>'
    '<ns1:movimento dataHora="2025-10-07T16:12:18-03:00" idMovimento="1"><ns1:movimentoLocal codigoMovimento="30101" codigoPaiNacional="26" descricao="Distribuído por sorteio"/>'
    '<ns1:idDocumentoVinculado>771759836662706288615148912360</ns1:idDocumentoVinculado></ns1:movimento>'
    '</ns2:processo></ns3:respostaConsultarProcesso>'
).encode()

RESPOSTA_ALTERACAO_222 = b'''<?xml version="1.0"?><soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"><soap:Body>
<ns4:consultarAlteracaoResposta xmlns:ns3="http://www.cnj.jus.br/tipos-servico-intercomunicacao-2.2.2" xmlns:ns4="http://www.cnj.jus.br/servico-intercomunicacao-2.2.2/">
<ns3:sucesso>true</ns3:sucesso><ns3:mensagem>Consulta realizada com sucesso</ns3:mensagem>
<ns3:hashCabecalho>aaa</ns3:hashCabecalho><ns3:hashMovimentacoes>bbb</ns3:hashMovimentacoes><ns3:hashDocumentos>ccc</ns3:hashDocumentos>
</ns4:consultarAlteracaoResposta></soap:Body></soap:Envelope>'''


class LeituraCompletaTests(TestCase):
    """O que o eproc envia de fato (fixture anonimizado de uma resposta real)."""

    def setUp(self):
        self.p = mni.ClienteMNI300.interpretar_processo(RESPOSTA_COMPLETA).processo

    def test_qualificacao_vem_de_fora_do_dados_basicos(self):
        autor = self.p.polos[0].partes[0]
        self.assertEqual((autor.tipo_pessoa, autor.pessoa.qualificacao, autor.tipo_pessoa_descricao), ('FIS', 'FIS', 'Pessoa Física'))

    def test_pessoa_completa_e_nulos_ignorados(self):
        reu = self.p.polos[1].partes[0].pessoa
        self.assertEqual((reu.nome_genitor, reu.nome_genitora, reu.data_nascimento, reu.sexo, reu.nacionalidade),
                         ('PAI EXEMPLO', 'MAE EXEMPLO', date(1998, 2, 12), 'M', 'BR'))
        self.assertEqual([(d.tipo, d.codigo, d.emissor) for d in reu.documentos], [('CMF', '44455566607', 'RFB')])
        self.assertEqual(reu.relacionadas, [])  # <pessoaRelacionada xsi:nil="true"/>

    def test_parte_e_representantes(self):
        autor = self.p.polos[0].partes[0]
        self.assertEqual((autor.situacao, autor.assistencia_judiciaria, autor.relacionamento_processual), ('A', False, 'RP'))
        adv = autor.representantes[0]
        self.assertEqual((adv.documento, adv.intimacao, adv.chave), ('22233344405', True, 'oab:TO0001111A'))
        self.assertEqual(len(adv.enderecos), 2)  # repetidos, como o tribunal envia
        self.assertEqual((adv.enderecos[0].cidade, adv.enderecos[0].uf, adv.enderecos[0].codigo_ibge), ('Palmas', 'TO', '1721000'))

    def test_cabecalho(self):
        p = self.p
        self.assertEqual((p.orgao.codigo, p.orgao.codigo_localidade, p.codigo_localidade), ('TO0000790', '1721000', '2729'))
        self.assertEqual((p.intervencao_mp, p.processo_fisico, p.pedido_liminar_pendente, p.tamanho_bytes),
                         (False, False, True, 17863716))
        self.assertEqual(p.prioridades, [])  # <prioridade/> vazio
        self.assertEqual(p.prioridades_tribunal, ['Antecipação de Tutela - Requerida', 'Justiça Gratuita - Requerida'])
        self.assertEqual(len(p.magistrados), 3)
        self.assertEqual(p.rito, 'Sumário')
        self.assertEqual(p.data_autuacao.isoformat(), '2025-10-07T16:12:18-03:00')
        self.assertEqual([(a.codigo_nacional, a.principal) for a in p.assunto_lista], [(10671, True)])
        # numeroProcesso do histórico vem sem os zeros à esquerda: completado até 20 dígitos
        self.assertEqual([d.numero for d in p.deslocamentos], [NUMERO] * 3)
        self.assertIn('PESSOA AUTORA EXEMPLO', p.xml_cabecalho)

    def test_movimentos_e_documentos(self):
        evento1 = next(mv for mv in self.p.movimentos if mv.id == '1')
        self.assertEqual((evento1.codigo_local, evento1.codigo_pai_nacional), (2147483647, 26))
        inicial = evento1.documentos[0]
        self.assertEqual((inicial.tipo_codigo, inicial.encoding, inicial.algoritmo_hash), (1, 'iso-8859-1', 'SHA-256'))
        self.assertTrue(inicial.hash.startswith('dcff1449'))
        self.assertEqual(len(self.p.documentos), 2)


class EnvelopesTests(TestCase):
    def test_3_0_so_o_conjunto_pedido_vai_com_true(self):
        corpo = mni.ClienteMNI300.envelope_consultar_processo('u', 'h', NUMERO, {mni.MOVIMENTOS}).decode()
        for campo, valor in (('incluirCabecalho', 'false'), ('incluirPartes', 'false'), ('incluirEnderecos', 'false'),
                             ('incluirMovimentos', 'true'), ('incluirDocumentos', 'false')):
            self.assertIn(f'{campo}>{valor}<', corpo)

    def test_3_0_partes_acompanham_o_cabecalho(self):
        corpo = mni.ClienteMNI300.envelope_consultar_processo('u', 'h', NUMERO, {mni.CABECALHO}).decode()
        self.assertIn('incluirCabecalho>true<', corpo)
        self.assertIn('incluirPartes>true<', corpo)
        self.assertIn('incluirMovimentos>false<', corpo)

    def test_3_0_sem_chave_nao_envia_o_parametro(self):
        corpo = mni.ClienteMNI300.envelope_consultar_processo('u', 'h', NUMERO).decode()
        self.assertNotIn('nome="chave"', corpo)

    def test_3_0_chave_do_processo_vai_em_parametros(self):
        corpo = mni.ClienteMNI300.envelope_consultar_processo('u', 'h', NUMERO, chave='111111').decode()
        self.assertRegex(corpo, r'<ns\d:parametros nome="incluirDescricoes" valor="true" />'
                                r'<ns\d:parametros nome="chave" valor="111111" />')

    def test_2_2_2_recusa_a_chave_do_processo(self):
        cliente = mni.ClienteMNI222(None, 'https://exemplo.invalid')
        with mock.patch.object(mni.ClienteMNI222, '_enviar_bruto') as enviar:
            with self.assertRaises(mni.ErroMNI):
                cliente.consultar_processo('u', 'h', NUMERO, chave='111111')
        enviar.assert_not_called()

    def test_2_2_2_campos_da_versao(self):
        corpo = mni.ClienteMNI222.envelope_consultar_processo('u', 'h', NUMERO, {mni.DOCUMENTOS}).decode()
        self.assertIn('movimentos>false<', corpo)
        self.assertIn('incluirCabecalho>false<', corpo)
        self.assertIn('incluirDocumentos>true<', corpo)

    def test_consultar_alteracao(self):
        corpo = mni.ClienteMNI300.envelope_consultar_alteracao('u', 'h', NUMERO).decode()
        self.assertIn('requisicaoConsultarAlteracao', corpo)
        self.assertIn(f'numeroProcesso>{NUMERO}<', corpo)
        self.assertIn('autenticacaoSimples', corpo)
        corpo = mni.ClienteMNI222.envelope_consultar_alteracao('u', 'h', NUMERO).decode()
        self.assertIn('consultarAlteracao', corpo)
        self.assertIn('idConsultante>u<', corpo)

    def test_interpreta_alteracao_nas_duas_versoes(self):
        r = mni.ClienteMNI300.interpretar_alteracao(alteracao('c', 'm', 'd'))
        self.assertTrue(r.sucesso)
        self.assertEqual((r.hashes, r.algoritmo), ({'cabecalho': 'c', 'movimentos': 'm', 'documentos': 'd'}, 'SHA-1'))
        r = mni.ClienteMNI222.interpretar_alteracao(RESPOSTA_ALTERACAO_222)
        self.assertEqual(r.hashes, {'cabecalho': 'aaa', 'movimentos': 'bbb', 'documentos': 'ccc'})
        r = mni.ClienteMNI300.interpretar_alteracao(ALTERACAO_FALHA)
        self.assertEqual((r.sucesso, r.hashes), (False, {}))


class Tribunal:
    """Simula o tribunal por operação (SOAPAction) e registra cada chamada, em ordem."""

    def __init__(self, **respostas):
        self.respostas = respostas  # operação -> bytes ou lista de bytes/exceções (uma por chamada)
        self.chamadas = []

    def __call__(self, cliente, operacao, corpo, **kwargs):
        self.chamadas.append((operacao, corpo.decode()))
        resposta = self.respostas[operacao]
        if isinstance(resposta, list):
            resposta = resposta.pop(0)
        if isinstance(resposta, Exception):
            raise resposta
        return resposta, 'text/xml'

    @property
    def operacoes(self):
        return [op for op, _ in self.chamadas]


class Base(TestCase):
    def setUp(self):
        cache.clear()
        p = mock.patch.object(wsdl, '_baixar', return_value=WSDL)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(mni.ClienteMNI300, 'descrever_competencia')  # sem consultarCompetencias
        p.start()
        self.addCleanup(p.stop)
        self.user = get_user_model().objects.create_user('ana', email='ana@exemplo.com', password='x')
        self.client.force_login(self.user)
        self.eproc = SistemaJudicial.objects.get(nome='EPROC TJTO')
        self.amb = self.eproc.ambientes.order_by('ordem').first()
        self.client.post(reverse('sistemas:informar_senha', args=[self.eproc.pk]), {'login': '123', 'senha': 's'})

    def acessar(self, tribunal, atualizar=False, executar=True, chave=None):
        """Abre o processo na tela; devolve (resposta, mock do agendamento).

        executar=True: se a tela veio do banco com a verificação no worker (docs/0005), a tarefa roda (Celery eager,
        ao fim do bloco) e a resposta devolvida é a da recarga seguinte da tela, como no navegador; o mock é o da
        captura dos hashes. executar=False: a verificação não roda, e o mock é o do agendamento dela.
        """
        url = reverse('sistemas:processo_dados', args=[self.eproc.pk, self.amb.pk, NUMERO])
        tarefa = 'judicial.tasks.capturar_hashes.apply_async' if executar else 'judicial.tasks.verificar_processo.apply_async'
        with mock.patch.object(mni.ClienteMNI, '_enviar_bruto', autospec=True, side_effect=tribunal), \
                mock.patch(tarefa) as agendar:
            with self.captureOnCommitCallbacks(execute=True):
                if chave is None:
                    resp = self.client.get(url, {'atualizar': '1'} if atualizar else {})
                else:  # a chave vai no corpo do POST, como o formulário da tela (docs/0011)
                    resp = self.client.post(url + ('?atualizar=1' if atualizar else ''), {'chave': chave})
            if executar and resp.context and resp.context.get('verificando'):
                with self.captureOnCommitCallbacks(execute=True):
                    resp = self.client.get(url)
        return resp, agendar

    def registro(self):
        return m.Processo.objects.get(usuario=self.user, ambiente=self.amb, numero=NUMERO)

    def sincronizado(self, hashes=('c1', 'm1', 'd1'), ha=timedelta(hours=2)):
        """Processo já gravado e com os hashes capturados, sincronizado há `ha` (padrão: fora da validade)."""
        self.acessar(Tribunal(consultarProcesso=RESPOSTA_COMPLETA))
        m.Processo.objects.filter(pk=self.registro().pk).update(
            hash_cabecalho=hashes[0], hash_movimentos=hashes[1], hash_documentos=hashes[2], algoritmo_hash='SHA-1',
            sincronizado_em=timezone.now() - ha)

    def vencer_validade(self):
        m.Processo.objects.filter(pk=self.registro().pk).update(sincronizado_em=timezone.now() - timedelta(hours=2))


class PrimeiraSincronizacaoTests(Base):
    def test_consulta_completa_grava_tudo_e_agenda_a_captura_em_5_segundos(self):
        tribunal = Tribunal(consultarProcesso=RESPOSTA_COMPLETA)
        resp, agendar = self.acessar(tribunal)
        self.assertEqual(tribunal.operacoes, ['consultarProcesso'])  # nada de consultarAlteracao em seguida
        corpo = tribunal.chamadas[0][1]
        for campo in ('incluirCabecalho', 'incluirPartes', 'incluirMovimentos', 'incluirDocumentos'):
            self.assertIn(f'{campo}>true<', corpo)
        registro = self.registro()
        agendar.assert_called_once_with((registro.pk,), countdown=5)
        self.assertEqual(registro.hashes, {'cabecalho': '', 'movimentos': '', 'documentos': ''})
        self.assertIsNotNone(registro.cabecalho_sincronizado_em)
        self.assertEqual(registro.versao_mni, '3.0')
        self.assertContains(resp, 'PESSOA AUTORA EXEMPLO')
        self.assertContains(resp, 'DECDESPA1')

    def test_tabelas_do_cabecalho(self):
        self.acessar(Tribunal(consultarProcesso=RESPOSTA_COMPLETA))
        r = self.registro()
        self.assertEqual((r.classe_codigo, r.competencia, r.orgao_julgador.codigo, r.rito, r.tamanho_bytes),
                         ('436', '24', 'TO0000790', 'Sumário', 17863716))
        self.assertEqual(str(r.valor_causa), '15000.00')
        self.assertEqual(list(r.polos.values_list('codigo', flat=True)), ['AT', 'PA'])
        self.assertEqual(m.Parte.objects.filter(polo__processo=r).count(), 3)
        # o mesmo advogado em duas partes é um representante, com duas representações
        self.assertEqual(sorted(m.Representante.objects.filter(processo=r).values_list('chave', flat=True)),
                         ['oab:TO0001111A', 'oab:TO0002222A'])
        adv = m.Representante.objects.get(processo=r, chave='oab:TO0001111A')
        self.assertEqual(sorted(adv.representacoes.values_list('intimacao', flat=True)), [False, True])
        self.assertEqual(adv.enderecos.count(), 2)
        reu = m.Pessoa.objects.get(processo=r, documento_principal='44455566607')
        self.assertEqual((reu.qualificacao, reu.nome_genitora, reu.documentos.get().tipo), ('FIS', 'MAE EXEMPLO', 'CMF'))
        self.assertEqual(r.deslocamentos.count(), 3)  # repetidos, como vieram
        self.assertEqual(r.parametros.filter(nome='prioridade').count(), 2)
        self.assertEqual(r.movimentos.count(), 2)
        self.assertEqual(r.documentos.get(id_documento='771759836662706288615148912360').hash[:8], 'dcff1449')

    def test_captura_grava_os_tres_hashes(self):
        tribunal = Tribunal(consultarProcesso=RESPOSTA_COMPLETA)
        self.acessar(tribunal)
        registro = self.registro()
        with mock.patch.object(mni.ClienteMNI, '_enviar_bruto', autospec=True,
                               side_effect=Tribunal(consultarAlteracao=alteracao('c', 'm', 'd'))):
            capturar_hashes(registro.pk)
        registro.refresh_from_db()
        self.assertEqual((registro.hashes, registro.algoritmo_hash),
                         ({'cabecalho': 'c', 'movimentos': 'm', 'documentos': 'd'}, 'SHA-1'))
        self.assertIsNotNone(registro.verificado_em)
        self.assertIsNone(sincronizacao.acesso_da_captura(registro.pk))  # a chave com a senha foi apagada

    def test_captura_sem_hashes_nao_grava(self):
        self.acessar(Tribunal(consultarProcesso=RESPOSTA_COMPLETA))
        registro = self.registro()
        with mock.patch.object(mni.ClienteMNI, '_enviar_bruto', autospec=True,
                               side_effect=Tribunal(consultarAlteracao=ALTERACAO_FALHA)):
            capturar_hashes(registro.pk)
        registro.refresh_from_db()
        self.assertEqual(registro.hash_cabecalho, '')

    def test_sem_hashes_o_proximo_acesso_sincroniza_por_completo_de_novo(self):
        self.acessar(Tribunal(consultarProcesso=RESPOSTA_COMPLETA))
        self.vencer_validade()
        tribunal = Tribunal(consultarProcesso=RESPOSTA_COMPLETA)
        _, agendar = self.acessar(tribunal)
        self.assertEqual(tribunal.operacoes, ['consultarProcesso'])
        agendar.assert_called_once()
        self.assertEqual(m.Processo.objects.count(), 1)
        self.assertEqual(m.Parte.objects.count(), 3)  # substituídas, não duplicadas

    def test_senha_recusada_nao_grava(self):
        resp, agendar = self.acessar(Tribunal(consultarProcesso=RESPOSTA_FALHA_AUTH))
        self.assertContains(resp, 'senha recusada pelo tribunal')
        self.assertFalse(m.Processo.objects.exists())
        agendar.assert_not_called()

    def test_cada_usuario_tem_a_sua_copia(self):
        self.sincronizado()
        outro = get_user_model().objects.create_user('bia', email='bia@exemplo.com', password='x')
        self.client.force_login(outro)
        self.client.post(reverse('sistemas:informar_senha', args=[self.eproc.pk]), {'login': '456', 'senha': 's'})
        tribunal = Tribunal(consultarProcesso=RESPOSTA_COMPLETA)
        self.acessar(tribunal)
        self.assertEqual(tribunal.operacoes, ['consultarProcesso'])  # não aproveita os dados da Ana
        self.assertEqual(m.Processo.objects.filter(numero=NUMERO).count(), 2)


class AcessoDeProcessoGravadoTests(Base):
    def test_sem_mudanca_so_consulta_alteracao_e_exibe_do_banco(self):
        self.sincronizado()
        tribunal = Tribunal(consultarAlteracao=alteracao())
        resp, agendar = self.acessar(tribunal)
        self.assertEqual(tribunal.operacoes, ['consultarAlteracao'])
        agendar.assert_not_called()
        self.assertContains(resp, 'PESSOA AUTORA EXEMPLO')
        self.assertContains(resp, 'Despacho - Mero expediente')
        self.assertIsNotNone(self.registro().verificado_em)

    def test_so_movimentos_mudaram_pede_so_os_movimentos(self):
        self.sincronizado()
        partes_antes = m.Parte.objects.count()
        tribunal = Tribunal(consultarAlteracao=alteracao(movimentos='m2'), consultarProcesso=SO_MOVIMENTOS)
        resp, _ = self.acessar(tribunal)
        self.assertEqual(tribunal.operacoes, ['consultarAlteracao', 'consultarProcesso'])
        corpo = tribunal.chamadas[1][1]
        for campo, valor in (('incluirCabecalho', 'false'), ('incluirPartes', 'false'), ('incluirMovimentos', 'true'),
                             ('incluirDocumentos', 'false')):
            self.assertIn(f'{campo}>{valor}<', corpo)
        registro = self.registro()
        self.assertEqual(registro.hashes, {'cabecalho': 'c1', 'movimentos': 'm2', 'documentos': 'd1'})
        self.assertEqual(registro.movimentos.count(), 3)
        # a resposta não trazia partes nem documentos: os guardados continuam
        self.assertEqual(m.Parte.objects.count(), partes_antes)
        self.assertEqual(registro.documentos.count(), 2)
        self.assertContains(resp, 'Intimação Eletrônica - Expedida')
        self.assertContains(resp, 'PESSOA AUTORA EXEMPLO')
        self.assertContains(resp, 'DECDESPA1')  # documento guardado, associado ao movimento novo pelo id

    def test_cabecalho_e_documentos_mudaram(self):
        self.sincronizado()
        tribunal = Tribunal(consultarAlteracao=alteracao(cabecalho='c2', documentos='d2'), consultarProcesso=RESPOSTA_COMPLETA)
        self.acessar(tribunal)
        corpo = tribunal.chamadas[1][1]
        for campo, valor in (('incluirCabecalho', 'true'), ('incluirPartes', 'true'), ('incluirMovimentos', 'false'),
                             ('incluirDocumentos', 'true')):
            self.assertIn(f'{campo}>{valor}<', corpo)
        self.assertEqual(self.registro().hashes, {'cabecalho': 'c2', 'movimentos': 'm1', 'documentos': 'd2'})

    def test_tribunal_fora_do_ar_mostra_os_dados_guardados_com_aviso(self):
        self.sincronizado()
        tribunal = Tribunal(consultarAlteracao=mni.ErroMNI('Não foi possível conectar ao tribunal.'))
        resp, _ = self.acessar(tribunal)
        self.assertContains(resp, 'Não foi possível verificar atualizações no tribunal')
        self.assertContains(resp, 'Exibindo os dados guardados em')
        self.assertContains(resp, 'PESSOA AUTORA EXEMPLO')

    def test_senha_recusada_na_verificacao_pede_a_senha(self):
        self.sincronizado()
        resp, _ = self.acessar(Tribunal(consultarAlteracao=RESPOSTA_FALHA_AUTH.replace(
            b'respostaConsultarProcesso', b'respostaConsultarAlteracao')))
        self.assertContains(resp, 'senha recusada pelo tribunal')
        self.assertNotContains(resp, 'PESSOA AUTORA EXEMPLO')

    def test_alteracao_recusada_cai_na_consulta_completa(self):
        """No eproc, processo sem procurador ativo faz o consultarAlteracao falhar."""
        self.sincronizado()
        tribunal = Tribunal(consultarAlteracao=ALTERACAO_FALHA, consultarProcesso=RESPOSTA_COMPLETA)
        resp, agendar = self.acessar(tribunal)
        self.assertEqual(tribunal.operacoes, ['consultarAlteracao', 'consultarProcesso'])
        agendar.assert_not_called()
        self.assertContains(resp, 'PESSOA AUTORA EXEMPLO')

    def test_recusa_na_consulta_nao_altera_o_guardado(self):
        self.sincronizado()
        nao_encontrado = _ENVELOPE.format('<ns3:respostaConsultarProcesso>' + _RECIBO.format('false', 'Sem acesso ao processo')
                                          + '</ns3:respostaConsultarProcesso>').encode()
        tribunal = Tribunal(consultarAlteracao=alteracao(cabecalho='c2'), consultarProcesso=nao_encontrado)
        resp, _ = self.acessar(tribunal)
        self.assertContains(resp, 'Sem acesso ao processo')
        self.assertEqual(self.registro().hash_cabecalho, 'c1')
        self.assertEqual(m.Parte.objects.count(), 3)


class CarregarTests(Base):
    def test_o_que_volta_do_banco_e_o_que_veio_do_tribunal(self):
        self.sincronizado()
        original = mni.ClienteMNI300.interpretar_processo(RESPOSTA_COMPLETA).processo
        carregado = sincronizacao.carregar(self.registro())
        for campo in ('numero', 'classe', 'competencia', 'codigo_localidade', 'situacao', 'rito', 'prioridades',
                      'prioridades_tribunal', 'orgao_julgador', 'data_ajuizamento', 'data_autuacao', 'valor_causa',
                      'nivel_sigilo', 'outros_numeros', 'assuntos', 'magistrados', 'parametros', 'parametros_simples',
                      'intervencao_mp', 'processo_fisico', 'pedido_liminar_pendente', 'tamanho_bytes', 'orgao',
                      'deslocamentos', 'xml_cabecalho'):
            self.assertEqual(getattr(carregado, campo), getattr(original, campo), campo)
        # O representante é um só no processo: os endereços que vieram na 1ª parte valem também na 2ª.
        segunda = carregado.polos[0].partes[1].representantes[0]
        self.assertEqual((segunda.chave, len(segunda.enderecos), segunda.intimacao), ('oab:TO0001111A', 2, False))
        for polos in (carregado.polos, original.polos):
            for polo in polos:
                for parte in polo.partes:
                    for rep in parte.representantes:
                        rep.enderecos = []
        self.assertEqual(carregado.polos, original.polos)
        self.assertEqual([(mv.numero, mv.descricao, mv.complementos, [d.id for d in mv.documentos]) for mv in carregado.movimentos],
                         [(mv.numero, mv.descricao, mv.complementos, [d.id for d in mv.documentos]) for mv in original.movimentos])
        self.assertEqual(carregado.documentos, original.documentos)


AVISOS_3_0 = (DADOS / 'avisos_detalhados.xml').read_bytes()
AVISOS_2_2_2 = (DADOS / 'avisos_222.xml').read_bytes()


class EntradaPelosAvisosTests(Base):
    """Os processos dos avisos pendentes entram com um registro leve, sem requisição a mais."""

    def setUp(self):
        super().setUp()
        sem_consulta_de_urgentes(self)

    def receber_avisos(self, tribunal):
        from judicial import avisos

        with mock.patch.object(mni.ClienteMNI, '_enviar_bruto', autospec=True, side_effect=tribunal):
            return avisos.consultar_e_registrar(self.user, self.amb, '123', 'h')

    def test_cabecalho_leve_vem_no_aviso_nas_duas_versoes(self):
        p = mni.ClienteMNI300.interpretar_avisos_pendentes(AVISOS_3_0).avisos[0].processo
        self.assertEqual((p.numero, p.classe, p.orgao.codigo, p.rito, p.situacao), (NUMERO, '436', 'TO0000790', 'Sumário', 'MOVIMENTO'))
        self.assertEqual(p.data_autuacao.isoformat(), '2025-10-07T16:12:18-03:00')
        self.assertEqual(p.polos, [])  # o 3.0 não traz partes no aviso
        processos = [a.processo for a in mni.ClienteMNI222.interpretar_avisos_pendentes(AVISOS_2_2_2).avisos]
        p = next(p for p in processos if p.competencia)  # o fixture tem um aviso só com número e classe
        self.assertEqual((p.numero, p.classe, p.competencia, p.codigo_localidade), (NUMERO, '7', '1', '2729'))

    def test_registra_o_processo_e_liga_os_avisos_sem_consultar_o_processo(self):
        tribunal = Tribunal(consultarAvisosPendentes=AVISOS_3_0)
        self.receber_avisos(tribunal)
        self.assertEqual(tribunal.operacoes, ['consultarAvisosPendentes'])
        registro = self.registro()
        self.assertEqual((registro.classe_codigo, registro.orgao_julgador.codigo, registro.rito, registro.situacao),
                         ('436', 'TO0000790', 'Sumário', 'MOVIMENTO'))
        # nada sincronizado, nenhum hash: o primeiro acesso faz a sincronização completa
        self.assertIsNone(registro.cabecalho_sincronizado_em)
        self.assertEqual(set(registro.hashes.values()), {''})
        self.assertEqual(registro.avisos.count(), m.Processo.objects.get().avisos.count())
        self.assertTrue(registro.avisos.exists())
        self.assertFalse(registro.avisos.model.objects.filter(processo__isnull=True).exists())

    def test_primeiro_acesso_depois_do_aviso_sincroniza_por_completo(self):
        self.receber_avisos(Tribunal(consultarAvisosPendentes=AVISOS_3_0))
        tribunal = Tribunal(consultarProcesso=RESPOSTA_COMPLETA)
        resp, agendar = self.acessar(tribunal)
        self.assertEqual(tribunal.operacoes, ['consultarProcesso'])
        agendar.assert_called_once()
        self.assertContains(resp, 'PESSOA AUTORA EXEMPLO')
        self.assertEqual(m.Processo.objects.count(), 1)

    def test_falha_no_primeiro_acesso_nao_mostra_o_registro_leve_como_dados_guardados(self):
        self.receber_avisos(Tribunal(consultarAvisosPendentes=AVISOS_3_0))
        resp, _ = self.acessar(Tribunal(consultarProcesso=mni.ErroMNI('Não foi possível conectar ao tribunal.')))
        self.assertContains(resp, 'Não foi possível conectar ao tribunal.')
        self.assertNotContains(resp, 'Exibindo os dados guardados')

    def test_aviso_nao_altera_processo_ja_sincronizado(self):
        self.sincronizado()
        m.Processo.objects.filter(pk=self.registro().pk).update(situacao='BAIXADO')
        self.receber_avisos(Tribunal(consultarAvisosPendentes=AVISOS_3_0))
        registro = self.registro()
        self.assertEqual(registro.situacao, 'BAIXADO')
        self.assertTrue(registro.avisos.exists())

    def test_falha_ao_registrar_o_processo_nao_custa_os_avisos(self):
        from judicial.models import AvisoPendente

        with mock.patch.object(sincronizacao, 'registrar_do_aviso', side_effect=RuntimeError('x')):
            self.receber_avisos(Tribunal(consultarAvisosPendentes=AVISOS_3_0))
        self.assertEqual(AvisoPendente.objects.filter(usuario=self.user).count(), 2)
        self.assertFalse(m.Processo.objects.exists())

    def test_aviso_antigo_e_ligado_quando_o_processo_e_gravado(self):
        from judicial.models import AvisoPendente

        with mock.patch.object(sincronizacao, 'registrar_do_aviso', return_value=None):
            self.receber_avisos(Tribunal(consultarAvisosPendentes=AVISOS_3_0))
        self.assertTrue(AvisoPendente.objects.filter(processo__isnull=True).exists())  # antes: soltos
        self.acessar(Tribunal(consultarProcesso=RESPOSTA_COMPLETA))
        self.assertFalse(AvisoPendente.objects.filter(processo__isnull=True).exists())
        self.assertTrue(AvisoPendente.objects.filter(processo=self.registro()).exists())

    def test_aviso_de_outro_usuario_nao_apaga_o_colegiado_nem_o_nome(self):
        """O órgão julgador é do ambiente: o aviso, com o órgão parcial, só completa o que falta."""
        self.sincronizado()
        orgao = self.registro().orgao_julgador
        colegiado = m.OrgaoJulgador.objects.create(ambiente=self.amb, codigo='COLEG1', nome='Câmara Exemplo')
        m.OrgaoJulgador.objects.filter(pk=orgao.pk).update(colegiado=colegiado, nome='Nome completo do órgão')
        from judicial import avisos

        bia = get_user_model().objects.create_user('bia', email='bia@exemplo.com', password='x')
        with mock.patch.object(mni.ClienteMNI, '_enviar_bruto', autospec=True,
                               side_effect=Tribunal(consultarAvisosPendentes=AVISOS_3_0)):
            avisos.consultar_e_registrar(bia, self.amb, '456', 'h')
        orgao.refresh_from_db()
        self.assertEqual((orgao.colegiado, orgao.nome), (colegiado, 'Nome completo do órgão'))
        self.assertEqual(m.Processo.objects.get(usuario=bia, numero=NUMERO).orgao_julgador, orgao)

    def test_registro_leve_nao_desfaz_a_sincronizacao_que_terminou_antes(self):
        """O aviso leu o processo ainda leve, mas a fila gravou antes dele: nada da sincronização é desfeito."""
        self.receber_avisos(Tribunal(consultarAvisosPendentes=AVISOS_3_0))
        leve = self.registro()  # a cópia que o aviso teria lido
        self.acessar(Tribunal(consultarProcesso=RESPOSTA_COMPLETA))  # a "fila" sincroniza
        m.Processo.objects.filter(pk=leve.pk).update(hash_cabecalho='c1')
        p = mni.ClienteMNI300.interpretar_avisos_pendentes(AVISOS_3_0).avisos[0].processo
        with mock.patch.object(m.Processo.objects, 'get_or_create', return_value=(leve, False)):
            sincronizacao.registrar_do_aviso(self.user, self.amb, p)
        registro = self.registro()
        self.assertIsNotNone(registro.cabecalho_sincronizado_em)
        self.assertEqual(registro.hash_cabecalho, 'c1')


class ListaDeProcessosTests(Base):
    def lista(self, ambiente=None, **params):
        ambiente = ambiente or self.amb
        self.client.get(reverse('sistemas:selecionar_ambiente', args=[ambiente.sistema_id, ambiente.pk]))
        return self.client.get(reverse('processos:lista'), params)

    def test_sem_ambiente_escolhido_leva_aos_sistemas(self):
        self.assertRedirects(self.client.get(reverse('processos:lista')), reverse('inicio'))

    def test_sem_processos(self):
        resp = self.lista()
        self.assertContains(resp, 'Nenhum processo ainda')
        self.assertNotContains(resp, 'name="q"')

    def test_lista_o_processo_sincronizado_com_partes_e_link(self):
        self.sincronizado()
        resp = self.lista()
        self.assertContains(resp, '0001234-14.2024.8.27.2729')
        self.assertContains(resp, reverse('sistemas:processo', args=[self.eproc.pk, self.amb.pk, NUMERO]))
        self.assertContains(resp, 'PESSOA AUTORA EXEMPLO e mais 1')  # duas partes no polo ativo
        self.assertContains(resp, '<dd>PESSOA RE EXEMPLO</dd>')
        self.assertContains(resp, '<span class="elo-rotulo">Juízo:</span> Juízo do 2º Juizado Especial Cível de Palmas')
        self.assertContains(resp, '<dt class="elo-rotulo">Polo ativo</dt>')  # o tribunal não deu nome ao polo
        self.assertContains(resp, 'title="Código 436">436</td>')  # sem a descrição (MNI 2.2), o código da classe
        self.assertNotContains(resp, 'ainda não aberto')

    def test_processo_dos_avisos_aparece_como_ainda_nao_aberto(self):
        EntradaPelosAvisosTests.receber_avisos(self, Tribunal(consultarAvisosPendentes=AVISOS_3_0))
        resp = self.lista()
        self.assertContains(resp, 'ainda não aberto')
        self.assertContains(resp, '2 avisos pendentes')
        self.assertContains(resp, 'Abra o processo para ver as partes')

    def test_so_os_processos_do_usuario(self):
        self.sincronizado()
        outro = get_user_model().objects.create_user('bia', email='bia@exemplo.com', password='x')
        self.client.force_login(outro)
        self.assertContains(self.lista(), 'Nenhum processo ainda')

    def test_busca_por_numero_e_por_nome_da_parte(self):
        self.sincronizado()
        for termo in ('0001234-14', 'pessoa re', 'AUTORA'):
            self.assertContains(self.lista(q=termo), '0001234-14.2024.8.27.2729', msg_prefix=termo)
        resp = self.lista(q='ninguem com este nome')
        self.assertContains(resp, 'Nenhum processo encontrado com esses filtros')
        self.assertContains(resp, 'Limpar')

    def test_filtro_dos_ainda_nao_abertos(self):
        self.sincronizado()
        self.assertContains(self.lista(origem='avisos'), 'Nenhum processo encontrado')

    def test_so_os_processos_do_ambiente_escolhido(self):
        self.sincronizado()
        outro_ambiente = self.eproc.ambientes.order_by('ordem')[1]
        self.assertContains(self.lista(), '0001234-14.2024.8.27.2729')
        self.assertContains(self.lista(ambiente=outro_ambiente), 'Nenhum processo ainda')

    def test_paginacao(self):
        self.sincronizado()
        base = self.registro()
        for i in range(30):
            m.Processo.objects.create(usuario=self.user, ambiente=self.amb, numero=f'{i:07d}'.ljust(20, '0'))
        resp = self.lista()
        self.assertContains(resp, '1–25 de 31 processos')
        self.assertContains(resp, 'Página 1 de 2')
        resp = self.lista(pagina=2, q='')
        self.assertContains(resp, '26–31 de 31')
        self.assertIsNotNone(base.pk)

    def test_menu_do_topo(self):
        resp = self.lista()
        self.assertContains(resp, f'href="{reverse("processos:lista")}"')
        self.assertContains(resp, 'aria-current="page"')


class CamposCompletosDosAvisosTests(Base):
    """Todos os dados do aviso guardados, inclusive nos avisos gravados antes das colunas novas."""

    def receber_avisos(self, tribunal):
        return EntradaPelosAvisosTests.receber_avisos(self, tribunal)

    def test_campos_do_aviso_3_0(self):
        a = mni.ClienteMNI300.interpretar_avisos_pendentes(AVISOS_3_0).avisos
        intimacao = next(av for av in a if av.evento == 52)
        self.assertEqual((intimacao.destinatario_documento, intimacao.destinatario_qualificacao), ('00000000000', 'FIS'))
        self.assertEqual((intimacao.orgao_julgador_codigo, intimacao.orgao_julgador_instancia, intimacao.orgao_julgador_localidade),
                         ('TO0000790', 'ORIG', '1721000'))
        self.assertEqual((intimacao.codigo_movimento, intimacao.codigo_movimento_nacional), (540400415, 12265))
        self.assertIn(('status', 'Aguardando Abertura'), intimacao.parametros)

    def test_campos_do_aviso_2_2_2(self):
        a = {av.id: av for av in mni.ClienteMNI222.interpretar_avisos_pendentes(AVISOS_2_2_2).avisos}
        self.assertEqual((a['9001'].destinatario_documento, a['9001'].destinatario_qualificacao), ('04142491000166', 'JUR'))
        self.assertEqual((a['9001'].orgao_julgador_codigo, a['9001'].orgao_julgador_instancia, a['9001'].orgao_julgador_localidade),
                         ('10', 'ORIG', '2927408'))
        self.assertEqual((a['9002'].destinatario_documento, a['9002'].orgao_julgador_codigo), ('', ''))  # interesse público

    def test_colunas_gravadas(self):
        from judicial.models import AvisoPendente

        self.receber_avisos(Tribunal(consultarAvisosPendentes=AVISOS_3_0))
        intimacao = AvisoPendente.objects.get(evento=52)
        self.assertEqual((intimacao.destinatario_documento, intimacao.orgao_julgador_codigo, intimacao.codigo_movimento_nacional),
                         ('00000000000', 'TO0000790', 12265))
        self.assertIn(['codigoMovimento', '540400415'], intimacao.parametros)

    def test_migracao_preenche_os_avisos_guardados_antes(self):
        import importlib

        from django.apps import apps

        from judicial.models import AvisoPendente

        self.receber_avisos(Tribunal(consultarAvisosPendentes=AVISOS_3_0))
        AvisoPendente.objects.update(destinatario_documento='', orgao_julgador_codigo='', codigo_movimento=None,
                                     codigo_movimento_nacional=None, parametros=[])  # como antes da 0018
        migracao = importlib.import_module('judicial.migrations.0018_campos_completos_dos_avisos')
        migracao.preencher(apps, None)
        intimacao = AvisoPendente.objects.get(evento=52)
        self.assertEqual((intimacao.destinatario_documento, intimacao.destinatario_qualificacao, intimacao.orgao_julgador_codigo,
                          intimacao.codigo_movimento, intimacao.codigo_movimento_nacional),
                         ('00000000000', 'FIS', 'TO0000790', 540400415, 12265))
        self.assertIn(['status', 'Aguardando Abertura'], intimacao.parametros)
        # o 2.2.2 também (destinatário em atributos, órgão dentro do processo)
        aviso_222 = mni.ClienteMNI222.interpretar_avisos_pendentes(AVISOS_2_2_2).avisos
        campos = migracao._campos(next(av for av in aviso_222 if av.id == '9001').xml)
        self.assertEqual((campos['destinatario_documento'], campos['destinatario_qualificacao'], campos['orgao_julgador_codigo']),
                         ('04142491000166', 'JUR', '10'))


class LimiteDosAvisosTests(Base):
    def test_resposta_maior_que_o_limite_geral_e_aceita(self):
        from judicial.mni import base

        from judicial import avisos

        with mock.patch.object(base, 'TAMANHO_MAXIMO', 1000), \
                mock.patch('urllib.request.urlopen', return_value=_Resposta(AVISOS_3_0)):
            resultado, sinc = avisos.consultar_e_registrar(self.user, self.amb, '123', 'h')
        self.assertGreater(len(AVISOS_3_0), 1000)
        self.assertTrue(resultado.sucesso)
        self.assertEqual(len(sinc.novos), 2)

    def test_acima_do_limite_dos_avisos_grava_a_parte_que_chegou(self):
        from judicial import avisos
        from judicial.mni import base
        from judicial.models import AvisoPendente, ConsultaAvisos

        with mock.patch.object(base, 'TAMANHO_MAXIMO_AVISOS', 1000), \
                mock.patch('urllib.request.urlopen', return_value=_Resposta(AVISOS_3_0)):
            with self.assertRaises(mni.RespostaGrandeDemais):
                avisos.consultar_e_registrar(self.user, self.amb, '123', 'h')
        consulta = ConsultaAvisos.objects.get()
        self.assertEqual(bytes(consulta.resposta), AVISOS_3_0[:1000])
        self.assertIn('acima do tamanho máximo', consulta.mensagens)
        self.assertFalse(AvisoPendente.objects.exists())


class FalhaAoGravarTests(Base):
    def test_falha_ao_gravar_na_verificacao_nao_repete_a_consulta_a_cada_recarga(self):
        self.sincronizado()
        tribunal = Tribunal(consultarAlteracao=ALTERACAO_FALHA, consultarProcesso=RESPOSTA_COMPLETA)
        with mock.patch.object(sincronizacao, 'gravar', side_effect=RuntimeError('banco')):
            self.acessar(tribunal)
        self.assertEqual(tribunal.operacoes, ['consultarAlteracao', 'consultarProcesso'])
        falha = cache.get(sincronizacao._chave_falha_verificacao(self.registro().pk))
        self.assertEqual(falha[0], 'aviso')
        tribunal = Tribunal()
        _, agendar = self.acessar(tribunal, executar=False)  # a próxima recarga não agenda outra verificação
        agendar.assert_not_called()
        self.assertEqual(tribunal.operacoes, [])


class TravaDoProcessoTests(Base):
    def chave(self):
        return sincronizacao._chave_trava_processo(self.user.pk, self.amb.pk, NUMERO)

    def test_trava_e_renovada_enquanto_a_sincronizacao_roda(self):
        import time

        with mock.patch.object(sincronizacao, 'TRAVA_PROCESSO_TTL', 1), \
                mock.patch.object(sincronizacao, 'RENOVAR_TRAVA_PROCESSO', 0.2):
            with sincronizacao._trava_processo(self.user, self.amb, NUMERO, espera=0) as obtida:
                self.assertTrue(obtida)
                time.sleep(1.6)  # mais que a validade: sem renovação, teria expirado
                self.assertIsNotNone(cache.get(self.chave()))
        self.assertIsNone(cache.get(self.chave()))

    def test_nao_apaga_a_trava_de_outro(self):
        with sincronizacao._trava_processo(self.user, self.amb, NUMERO, espera=0):
            cache.set(self.chave(), 'outro', 60)  # a nossa expirou e outro a pegou
        self.assertEqual(cache.get(self.chave()), 'outro')

    def test_chave_com_a_fila_ocupada_avisa_e_nao_fica_lembrada(self):
        from itertools import count

        from django.test import RequestFactory

        from judicial import chaves_processo

        self.sincronizado()
        cache.set(self.chave(), 'fila', 60)
        tribunal = Tribunal()
        with mock.patch.object(sincronizacao, 'monotonic', side_effect=count(0, 100)), \
                mock.patch.object(mni, 'cliente', side_effect=mni.ErroMNI('WSDL fora do cache')) as cliente:
            resp, _ = self.acessar(tribunal, atualizar=True, chave='CHAVE123', executar=False)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(tribunal.operacoes, [])
        cliente.assert_not_called()  # a tela não consulta o WSDL só para saber se a chave é aceita
        self.assertContains(resp, 'A consulta com a chave do processo não foi feita')
        request = RequestFactory().get('/')
        request.user, request.session = self.user, self.client.session
        self.assertEqual(chaves_processo.lembrada(request, self.amb, NUMERO), '')


class CapturaDosHashesTardiaTests(Base):
    def test_hash_capturado_muito_depois_da_gravacao_e_descartado(self):
        self.acessar(Tribunal(consultarProcesso=RESPOSTA_COMPLETA))
        registro = self.registro()
        antes = timezone.now() - timedelta(minutes=20)
        m.Processo.objects.filter(pk=registro.pk).update(
            cabecalho_sincronizado_em=antes, movimentos_sincronizados_em=antes, documentos_sincronizados_em=antes)
        with mock.patch.object(mni.ClienteMNI, '_enviar_bruto', autospec=True,
                               side_effect=Tribunal(consultarAlteracao=alteracao('c', 'm', 'd'))):
            capturar_hashes(registro.pk)
        registro.refresh_from_db()
        self.assertEqual(set(registro.hashes.values()), {''})  # o próximo acesso sincroniza de novo por completo
