"""Retrato, lacunas de cobertura e índice (planos/sintese.md, S1.3, S1.4 e S1.5)."""
from datetime import timedelta

from judicial.models import DocumentoProcesso, Movimento, Pessoa, Processo
from ingestao.models import PaginaExtraida
from sintese import execucao as _execucao
from sintese import fonte
from sintese.comum import RegistroImutavel
from sintese.models import DocumentoAnalisado, Execucao, Sintese
from sintese.tabelas import natureza_do_documento
from sintese.tests.test_fonte import DECISAO, INICIAL, Base

Situacao = DocumentoAnalisado.Situacao


class BaseRetrato(Base):
    def setUp(self):
        super().setUp()
        self.sintese = Sintese.objects.create(usuario=self.ana, processo=self.processo)

    def preparar(self, teto=2):
        return _execucao.preparar(Execucao.objects.create(sintese=self.sintese, teto_sigilo=teto))

    def regras(self, execucao):
        return sorted(a.regra for a in execucao.alertas.all())

    def alerta(self, execucao, regra):
        return execucao.alertas.get(regra=regra)

    def hash_do_tribunal(self, id_documento):
        return self.processo.documentos.get(id_documento=id_documento).hash or 'a' * 64


class Retrato(BaseRetrato):
    def test_todos_os_documentos_na_ordem_do_processo(self):
        arquivo = self.ingerir(self.ana, INICIAL, evento=1, sequencia=1, sha=self.hash_do_tribunal(INICIAL))
        PaginaExtraida.objects.create(arquivo=arquivo, numero=1, situacao='com_texto', qualidade=0.8)
        PaginaExtraida.objects.create(arquivo=arquivo, numero=2, situacao='com_texto', qualidade=0.6)
        e = self.preparar()
        self.assertEqual(e.estado, Execucao.Estado.PREPARADA)
        self.assertEqual(
            [(d.chave_ordem, d.id_documento, d.numero_exibido, d.situacao, d.paginas) for d in e.documentos.all()],
            [(1, INICIAL, '1.1', Situacao.PRONTO, 2), (2, DECISAO, '2.1', Situacao.NAO_INGERIDO, 0)])
        inicial = e.documentos.get(id_documento=INICIAL)
        self.assertAlmostEqual(inicial.qualidade_media, 0.7)
        self.assertEqual((inicial.arquivo_id, inicial.natureza), (arquivo.pk, ''))
        self.assertEqual(e.documentos.get(id_documento=DECISAO).natureza, 'decisao')

    def test_retrato_e_imutavel_e_nao_se_repete(self):
        e = self.preparar()
        d = e.documentos.first()
        d.situacao = Situacao.PRONTO
        with self.assertRaises(RegistroImutavel):
            d.save()
        _execucao.preparar(e)
        self.assertEqual(e.documentos.count(), 2)

    def test_numeracao_gravada_no_arquivo_diferente_da_atual(self):
        self.ingerir(self.ana, DECISAO, evento=1, sequencia=2, sha=self.hash_do_tribunal(DECISAO))
        alerta = self.alerta(self.preparar(), 'numeracao_mudou')
        self.assertEqual(alerta.documentos, [DECISAO])
        self.assertIn('gravado como evento 1.2; a numeração atual é 2.1', alerta.mensagem)

    def test_arquivo_que_nao_confere_com_o_hash_do_tribunal(self):
        self.ingerir(self.ana, INICIAL, evento=1, sequencia=1, sha='f' * 64)
        alerta = self.alerta(self.preparar(), 'integridade_divergente')
        self.assertEqual((alerta.nivel, alerta.documentos), ('erro', [INICIAL]))

    def test_exclusao_de_um_evento_intermediario(self):
        """O tribunal exclui o evento 2: o 3 mantém o número, a citação por id continua certa e os alertas saem."""
        Movimento.objects.create(processo=self.processo, id_movimento='3', descricao='Juntada',
                                 data_hora=self.processo.movimentos.get(id_movimento='2').data_hora + timedelta(days=1))
        DocumentoProcesso.objects.create(processo=self.processo, id_documento='d3', id_movimento='3', rotulo='PET1',
                                         descricao='PETIÇÃO', nivel_sigilo=0)
        antes = self.preparar()
        self.assertEqual(antes.documentos.get(id_documento='d3').numero_exibido, '3.1')

        self.processo.movimentos.filter(id_movimento='2').delete()
        self.processo.documentos.filter(id_documento=DECISAO).delete()
        depois = self.preparar()
        self.assertEqual(depois.documentos.get(id_documento='d3').numero_exibido, '3.1')
        self.assertEqual(self.regras(depois), ['documento_excluido_pelo_tribunal', 'lacuna_na_numeracao'])
        self.assertEqual(self.alerta(depois, 'documento_excluido_pelo_tribunal').documentos, [DECISAO])
        self.assertIn('2', self.alerta(depois, 'lacuna_na_numeracao').mensagem)
        self.assertIn('[doc:d3]', depois.indice)
        self.assertNotIn(DECISAO, depois.indice)


class Cobertura(BaseRetrato):
    def test_decisao_nao_ingerida(self):
        alerta = self.alerta(self.preparar(), 'decisao_nao_ingerida')
        self.assertEqual((alerta.nivel, alerta.documentos), ('aviso', [DECISAO]))

    def test_sentenca_nao_ingerida_e_erro(self):
        self.processo.documentos.filter(id_documento=DECISAO).update(descricao='SENTENÇA')
        self.assertEqual(self.alerta(self.preparar(), 'decisao_nao_ingerida').nivel, 'erro')

    def test_decisao_ingerida_nao_alerta(self):
        self.ingerir(self.ana, DECISAO, evento=2, sequencia=1, sha=self.hash_do_tribunal(DECISAO))
        self.assertNotIn('decisao_nao_ingerida', self.regras(self.preparar()))

    def test_sigilo_acima_do_teto(self):
        """A inicial tem nível 1: com teto 0 (sem perfil ZDR + deny), não vai ao provedor."""
        self.ingerir(self.ana, INICIAL, evento=1, sequencia=1, sha=self.hash_do_tribunal(INICIAL))
        e = self.preparar(teto=0)
        self.assertEqual(e.documentos.get(id_documento=INICIAL).situacao, Situacao.BLOQUEADO)
        self.assertEqual(self.alerta(e, 'bloqueado_por_sigilo').documentos, [INICIAL])
        self.assertEqual(self.preparar(teto=2).documentos.get(id_documento=INICIAL).situacao, Situacao.PRONTO)

    def test_sigilo_nao_informado_e_bloqueado(self):
        self.processo.documentos.filter(id_documento=DECISAO).update(nivel_sigilo=None)
        e = self.preparar()
        self.assertEqual(e.documentos.get(id_documento=DECISAO).situacao, Situacao.BLOQUEADO)
        self.assertEqual(self.alerta(e, 'sigilo_nao_informado').documentos, [DECISAO])
        self.assertNotIn('bloqueado_por_sigilo', self.regras(e))

    def test_tabela_de_tipos_decisorios(self):
        self.assertEqual(natureza_do_documento(' sentença '), ('sentenca', 'erro'))
        self.assertEqual(natureza_do_documento('DECISÃO/DESPACHO'), ('decisao', 'aviso'))
        self.assertEqual(natureza_do_documento('PETIÇÃO INICIAL'), ('', ''))


class Indice(BaseRetrato):
    def test_estavel_byte_a_byte(self):
        a, b = self.preparar(), self.preparar()
        self.assertEqual(a.indice, b.indice)
        self.assertEqual(a.indice_sha256, b.indice_sha256)

    def test_conteudo(self):
        indice = self.preparar().indice
        self.assertTrue(indice.startswith('PROCESSO 0001234-14.2024.8.27.2729\n'))
        self.assertIn('Partes:\n', indice)
        for parte in fonte.partes(self.ana, self.processo.pk):  # com o código do polo (planos/olhadinha.md, E1)
            self.assertIn(f'- {parte.polo} · {parte.polo_descricao}: {parte.nome}\n', indice)
        self.assertIn(f'  1.1 [doc:{INICIAL}] INIC1 — PETIÇÃO INICIAL (não ingerido)', indice)
        self.assertLess(indice.index('Evento 1 —'), indice.index('Evento 2 —'))
        self.assertNotIn('Movimentado por', indice)  # nomes de servidores, advogados e magistrados
        self.assertNotIn('EXEMPLO', indice.split('EVENTOS')[1])

    def test_documento_sigiloso_so_com_o_tipo(self):
        indice = self.preparar(teto=0).indice
        self.assertIn(f'  1.1 [doc:{INICIAL}] PETIÇÃO INICIAL — sigiloso, não enviado', indice)
        self.assertNotIn('INIC1', indice)

    def test_processo_sigiloso_sem_as_partes(self):
        Processo.objects.filter(pk=self.processo.pk).update(nivel_sigilo=3)
        e = self.preparar()
        self.assertIn('Partes: omitidas (processo sigiloso)\nPolos:\n- AT · Polo ativo\n- PA · Polo passivo\n', e.indice)
        for parte in fonte.partes(self.ana, self.processo.pk):  # os polos ficam, os nomes não
            self.assertNotIn(parte.nome, e.indice)
        for parte in ('MINISTÉRIO', 'AUTOR:'):
            self.assertNotIn(parte, e.indice)
        self.assertIn('bloqueado_por_sigilo', self.regras(e))


class PartesNaExecucao(BaseRetrato):
    """As partes ficam na execução desde a preparação (planos/olhadinha.md, E1)."""

    def test_preparacao_grava_as_partes_na_ordem_do_processo(self):
        e = self.preparar()
        esperadas = [{'nome': p.nome, 'polo': p.polo, 'polo_descricao': p.polo_descricao}
                     for p in fonte.partes(self.ana, self.processo.pk)]
        self.assertEqual(e.partes, esperadas)
        self.assertEqual([p['polo'] for p in e.partes], ['AT', 'AT', 'PA'])

    def test_processo_atualizado_depois_nao_muda_as_partes_da_execucao(self):
        e = self.preparar()
        antes = list(e.partes)
        Pessoa.objects.filter(processo=self.processo).update(nome='OUTRO NOME')
        e.refresh_from_db()
        self.assertEqual(e.partes, antes)
