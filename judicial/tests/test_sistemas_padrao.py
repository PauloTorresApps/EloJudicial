"""O cadastro de sistemas e ambientes fica em judicial/dados/sistemas.toml e vale a cada migrate (judicial/docs/0026)."""

import io
import tempfile
from pathlib import Path

from django.core.management import call_command
from django.test import TestCase

from judicial import sistemas_padrao
from judicial.models import Ambiente, CadastroAplicado, SistemaJudicial


class ArquivoDoCadastro(TestCase):
    def test_banco_novo_ja_vem_com_os_sistemas_do_arquivo(self):
        regra = sistemas_padrao.ler()
        self.assertEqual(set(SistemaJudicial.objects.values_list('nome', flat=True)), set(regra))
        self.assertEqual(Ambiente.objects.count(), sum(len(s['ambientes']) for s in regra.values()))

    def test_eproc_tjto_com_producao_mni22_e_homologacao(self):
        tjto = {a.descricao: a for a in SistemaJudicial.objects.get(nome='EPROC TJTO').ambientes.all()}
        self.assertIn('intercomunicacao3.0', tjto['1º Grau'].url_servico)
        self.assertIn('intercomunicacao2.2', tjto['2º Grau (MNI 2.2)'].url_servico)
        self.assertTrue(tjto['1º Grau (Homologação)'].homologacao)
        self.assertFalse(tjto['1º Grau'].homologacao)

    def test_projudi_tjam_inativo(self):
        self.assertFalse(SistemaJudicial.objects.get(nome='PROJUDI TJAM').ativo)


class Sincronizacao(TestCase):
    """O arquivo cria o que ainda não ofereceu; o admin manda no cadastro depois disso."""

    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.base = Path(sistemas_padrao.ARQUIVO).read_text(encoding='utf-8')

    def aplicar(self, extra=''):
        arquivo = Path(self.pasta.name) / 'sistemas.toml'
        arquivo.write_text(self.base + '\n' + extra, encoding='utf-8')
        return sistemas_padrao.aplicar(arquivo=arquivo)

    NOVO = '''
["PJE TESTE"]
descricao = "PJe de teste"
ambientes = [
    { ordem = 1, descricao = "1º Grau", url = "https://teste.jus.br/1g?wsdl" },
    { ordem = 2, descricao = "2º Grau", url = "https://teste.jus.br/2g?wsdl", homologacao = true },
]
'''

    def test_sistema_e_ambientes_novos_sao_criados_uma_vez(self):
        resultado = self.aplicar(self.NOVO)
        sistema = SistemaJudicial.objects.get(nome='PJE TESTE')
        self.assertEqual(sistema.descricao, 'PJe de teste')
        self.assertEqual({(a.descricao, a.homologacao) for a in sistema.ambientes.all()},
                         {('1º Grau', False), ('2º Grau', True)})
        self.assertEqual(resultado.criados, ['PJE TESTE', 'PJE TESTE / 1º Grau', 'PJE TESTE / 2º Grau'])
        self.assertFalse(self.aplicar(self.NOVO).mudou)

    def test_correcao_no_admin_nao_e_desfeita(self):
        self.aplicar(self.NOVO)
        Ambiente.objects.filter(sistema__nome='PJE TESTE', descricao='1º Grau').update(url_servico='https://corrigida?wsdl')
        SistemaJudicial.objects.filter(nome='PJE TESTE').update(descricao='descrição local')
        self.aplicar(self.NOVO)
        sistema = SistemaJudicial.objects.get(nome='PJE TESTE')
        self.assertEqual(sistema.descricao, 'descrição local')
        self.assertEqual(sistema.ambientes.get(descricao='1º Grau').url_servico, 'https://corrigida?wsdl')

    def test_apagado_no_admin_nao_volta(self):
        self.aplicar(self.NOVO)
        Ambiente.objects.filter(sistema__nome='PJE TESTE', descricao='2º Grau').delete()
        self.aplicar(self.NOVO)
        self.assertFalse(Ambiente.objects.filter(sistema__nome='PJE TESTE', descricao='2º Grau').exists())
        SistemaJudicial.objects.filter(nome='PJE TESTE').delete()
        self.aplicar(self.NOVO)
        self.assertFalse(SistemaJudicial.objects.filter(nome='PJE TESTE').exists())

    def test_retirado_do_arquivo_e_desativado_nunca_apagado(self):
        self.aplicar(self.NOVO)
        resultado = self.aplicar()
        sistema = SistemaJudicial.objects.get(nome='PJE TESTE')
        self.assertFalse(sistema.ativo)
        self.assertFalse(sistema.ambientes.filter(ativo=True).exists())
        self.assertEqual(sistema.ambientes.count(), 2)
        self.assertEqual(sorted(resultado.desativados), ['PJE TESTE', 'PJE TESTE / 1º Grau', 'PJE TESTE / 2º Grau'])
        self.assertFalse(CadastroAplicado.objects.filter(chave__contains='pje teste').exists())

    def test_existente_com_o_mesmo_nome_nao_e_duplicado(self):
        SistemaJudicial.objects.create(nome='pje teste', descricao='cadastrado à mão')
        self.aplicar(self.NOVO)
        self.assertEqual(SistemaJudicial.objects.filter(nome__iexact='PJE TESTE').count(), 1)
        self.assertEqual(SistemaJudicial.objects.get(nome__iexact='PJE TESTE').descricao, 'cadastrado à mão')

    def test_comando(self):
        saida = io.StringIO()
        call_command('aplicar_sistemas', stdout=saida)
        self.assertIn('Nada a mudar', saida.getvalue())
