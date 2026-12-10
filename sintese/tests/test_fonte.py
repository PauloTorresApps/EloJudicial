"""Leitura dos dados do processo para a síntese (planos/sintese.md, S1.1)."""
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase

from ingestao.models import ArquivoIngerido, LoteIngestao, PaginaExtraida
from judicial import mni, sincronizacao
from judicial.models import Polo, SistemaJudicial
from sintese import fonte

DADOS = Path(__file__).resolve().parents[2] / 'judicial' / 'tests' / 'dados'
RESPOSTA = (DADOS / 'processo_eproc_completo.xml').read_bytes()
NUMERO = '00012341420248272729'
INICIAL, DECISAO = '771759836662706288615148912360', '771759925656162374261585145934'
Situacao = ArquivoIngerido.Situacao


class Base(TestCase):
    def setUp(self):
        Usuario = get_user_model()
        self.ana = Usuario.objects.create_user('ana', email='ana@exemplo.com', password='x')
        self.beto = Usuario.objects.create_user('beto', email='beto@exemplo.com', password='x')
        self.ambiente = SistemaJudicial.objects.get(nome='EPROC TJTO').ambientes.order_by('ordem').first()
        self.processo = self.gravar(self.ana)

    def gravar(self, usuario):
        resultado = mni.ClienteMNI300.interpretar_processo(RESPOSTA)
        return sincronizacao.gravar(usuario, self.ambiente, NUMERO, resultado)

    def ingerir(self, usuario, id_documento, situacao=Situacao.PRONTO, sha='a' * 64, evento=None, sequencia=None,
                novo_lote=False):
        """Acrescenta o documento ao lote mais recente do usuário, como se tivessem sido marcados juntos; um lote
        novo se pedido ou se o documento já está no lote (a síntese usa os documentos do último lote, 0018)."""
        lote = LoteIngestao.objects.filter(usuario=usuario, ambiente=self.ambiente, numero_processo=NUMERO).first()
        if novo_lote or lote is None or lote.arquivos.filter(id_documento=id_documento).exists():
            lote = LoteIngestao.objects.create(usuario=usuario, ambiente=self.ambiente, numero_processo=NUMERO,
                                               login='x')
        return lote.arquivos.create(id_documento=id_documento, situacao=situacao, sha256=sha, evento=evento,
                                    sequencia=sequencia)


class Fonte(Base):
    def test_documentos_na_ordem_do_processo_com_metadados(self):
        f = fonte.ler(self.ana, self.processo.pk)
        self.assertTrue(f.numeracao_oficial)
        self.assertEqual([(m.numero, m.ids_documentos) for m in f.movimentos], [(1, (INICIAL,)), (2, (DECISAO,))])
        self.assertEqual([(d.id_documento, d.evento, d.sequencia, d.rotulo) for d in f.documentos],
                         [(INICIAL, 1, 1, 'INIC1'), (DECISAO, 2, 1, 'DECDESPA1')])
        self.assertEqual(f.documento(INICIAL).nivel_sigilo, 1)

    def test_dados_basicos_so_nomes_e_polos(self):
        dados = fonte.ler(self.ana, self.processo.pk).dados
        self.assertEqual(dados.numero, NUMERO)
        self.assertTrue(dados.partes)
        for parte in dados.partes:
            self.assertEqual(set(vars(parte)), {'nome', 'polo', 'polo_descricao'})

    def test_polo_sem_descricao_ou_sem_codigo(self):
        """O tribunal manda polos sem descrição (TC) e de código fora do MNI (CI); o 2.2.2 deixa o código opcional."""
        polos = {p.codigo: p for p in Polo.objects.filter(processo=self.processo)}
        Polo.objects.filter(pk=polos['AT'].pk).update(codigo='CI', descricao='')
        Polo.objects.filter(pk=polos['PA'].pk).update(codigo='', descricao='')
        partes = fonte.partes(self.ana, self.processo.pk)
        self.assertEqual(sorted({(p.polo, p.polo_descricao) for p in partes}),
                         [('CI', fonte.OUTROS_PARTICIPANTES), (fonte.SEM_CODIGO, fonte.OUTROS_PARTICIPANTES)])
        Polo.objects.filter(pk=polos['AT'].pk).update(codigo='TC')
        self.assertIn(('TC', 'Terceiro'), {(p.polo, p.polo_descricao) for p in fonte.partes(self.ana, self.processo.pk)})

    def test_documento_nao_ingerido_fica_so_com_metadados(self):
        f = fonte.ler(self.ana, self.processo.pk)
        self.assertIsNone(f.documento(DECISAO).ocorrencia)

    def test_mesmo_documento_em_dois_lotes_usa_o_mais_recente_com_texto(self):
        antigo = self.ingerir(self.ana, INICIAL, sha='1' * 64, evento=1, sequencia=1)
        recente = self.ingerir(self.ana, INICIAL, sha='2' * 64, evento=1, sequencia=1)
        self.ingerir(self.ana, INICIAL, situacao=Situacao.SEM_TEXTO, sha='3' * 64)  # mais novo, mas sem texto
        self.ingerir(self.ana, INICIAL, situacao=Situacao.ERRO, sha='4' * 64)  # não concluído
        ocorrencia = fonte.ler(self.ana, self.processo.pk).documento(INICIAL).ocorrencia
        self.assertEqual((ocorrencia.arquivo_id, ocorrencia.sha256), (recente.pk, '2' * 64))
        self.assertNotEqual(ocorrencia.arquivo_id, antigo.pk)

    def test_documento_desmarcado_na_ultima_ingestao_sai(self):
        """Ingeriu a inicial e a decisão; depois, só a inicial: a decisão sai da síntese (0018)."""
        self.ingerir(self.ana, INICIAL)
        self.ingerir(self.ana, DECISAO)
        self.assertEqual(set(fonte.arquivos_ingeridos(self.ana, self.processo.pk)), {INICIAL, DECISAO})
        recente = self.ingerir(self.ana, INICIAL, sha='2' * 64, novo_lote=True)
        self.assertEqual(fonte.arquivos_ingeridos(self.ana, self.processo.pk), {INICIAL: recente.pk})
        self.assertIsNone(fonte.ler(self.ana, self.processo.pk).documento(DECISAO).ocorrencia)

    def test_lote_em_andamento_nao_muda_os_documentos(self):
        """Enquanto o lote novo baixa ou passa pelo OCR, valem os documentos do último lote terminado."""
        anterior = self.ingerir(self.ana, INICIAL)
        self.ingerir(self.ana, DECISAO)
        for situacao in (Situacao.PENDENTE, Situacao.BAIXANDO, Situacao.RECONHECENDO):
            with self.subTest(situacao=situacao):
                self.ingerir(self.ana, INICIAL, situacao=situacao, novo_lote=True)
                self.assertEqual(fonte.arquivos_ingeridos(self.ana, self.processo.pk)[INICIAL], anterior.pk)
                self.assertIn(DECISAO, fonte.arquivos_ingeridos(self.ana, self.processo.pk))

    def test_falha_no_ultimo_lote_reaproveita_o_arquivo_anterior(self):
        """O documento marcado de novo que falhou no último lote usa o arquivo que já tinha vindo bem."""
        anterior = self.ingerir(self.ana, INICIAL)
        self.ingerir(self.ana, INICIAL, situacao=Situacao.ERRO, novo_lote=True)
        self.assertEqual(fonte.arquivos_ingeridos(self.ana, self.processo.pk), {INICIAL: anterior.pk})

    def test_primeiro_lote_ainda_em_andamento(self):
        """Sem lote terminado, vale o mais recente: os arquivos já concluídos dele entram."""
        pronto = self.ingerir(self.ana, INICIAL)
        self.ingerir(self.ana, DECISAO, situacao=Situacao.BAIXANDO)
        self.assertEqual(fonte.arquivos_ingeridos(self.ana, self.processo.pk), {INICIAL: pronto.pk})

    def test_so_sem_texto_ainda_conta_como_ingerido(self):
        arquivo = self.ingerir(self.ana, INICIAL, situacao=Situacao.SEM_TEXTO)
        ocorrencia = fonte.ler(self.ana, self.processo.pk).documento(INICIAL).ocorrencia
        self.assertEqual((ocorrencia.arquivo_id, ocorrencia.situacao), (arquivo.pk, Situacao.SEM_TEXTO))

    def test_numeracao_gravada_no_arquivo_e_preservada(self):
        """Lote antigo, numerado pela regra da época: a fonte mostra as duas numerações."""
        self.ingerir(self.ana, DECISAO, evento=7, sequencia=3)
        d = fonte.ler(self.ana, self.processo.pk).documento(DECISAO)
        self.assertEqual((d.evento, d.sequencia, d.ocorrencia.evento, d.ocorrencia.sequencia), (2, 1, 7, 3))

    def test_paginas_em_ordem(self):
        arquivo = self.ingerir(self.ana, INICIAL)
        for n in (2, 1):
            PaginaExtraida.objects.create(arquivo=arquivo, numero=n, situacao=PaginaExtraida.Situacao.COM_TEXTO, texto=f'página {n}')
        self.assertEqual([(p.numero, p.texto) for p in fonte.paginas(self.ana, arquivo.pk)],
                         [(1, 'página 1'), (2, 'página 2')])


class Isolamento(Base):
    def test_processo_de_outro_usuario(self):
        with self.assertRaises(fonte.NaoEncontrado):
            fonte.ler(self.beto, self.processo.pk)

    def test_arquivo_de_outro_usuario(self):
        arquivo = self.ingerir(self.ana, INICIAL)
        with self.assertRaises(fonte.NaoEncontrado):
            fonte.paginas(self.beto, arquivo.pk)

    def test_lote_de_outro_usuario_nao_entra(self):
        """Beto tem o mesmo processo e ingeriu o documento; para Ana, ele continua não ingerido."""
        self.gravar(self.beto)
        self.ingerir(self.beto, INICIAL)
        self.assertIsNone(fonte.ler(self.ana, self.processo.pk).documento(INICIAL).ocorrencia)
