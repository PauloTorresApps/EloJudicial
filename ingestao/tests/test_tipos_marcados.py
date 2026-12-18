"""A regra dos tipos marcados fica em ingestao/dados/tipos_marcados.toml e vale a cada migrate (ingestao/docs/0026)."""

import io
import tempfile
from pathlib import Path

from django.core.management import call_command
from django.test import TestCase

from ingestao import tipos_marcados
from ingestao.models import TipoMarcadoAplicado
from judicial.models import SistemaJudicial, TipoDocumentoMarcado


class ArquivoDaRegra(TestCase):
    def test_arquivo_le_e_todo_sistema_dele_existe_no_cadastro(self):
        regra = tipos_marcados.ler()
        self.assertIn('EPROC TJTO', regra)
        self.assertEqual(tipos_marcados.aplicar().sem_cadastro, [])

    def test_oficio_marcado_e_fatura_nao(self):
        tjto = tipos_marcados.ler()['EPROC TJTO']
        self.assertEqual(tjto['43'], 'OFÍCIO')  # judicial/docs/0025
        self.assertNotIn('174', tjto)  # FATURA

    def test_banco_novo_ja_vem_com_a_lista_do_arquivo(self):
        # O banco de teste foi criado pelo migrate: o post_migrate aplicou o arquivo.
        sistema = SistemaJudicial.objects.get(nome='EPROC TJTO')
        self.assertEqual(sistema.codigos_marcados(), set(tipos_marcados.ler()['EPROC TJTO']))


class Sincronizacao(TestCase):
    """O arquivo manda no que ele ofereceu; o admin manda nos ajustes locais."""

    def setUp(self):
        self.sistema = SistemaJudicial.objects.create(nome='SISTEMA DE TESTE')
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)

    def aplicar(self, tipos):
        arquivo = Path(self.pasta.name) / 'tipos.toml'
        linhas = ['["EPROC TJTO"]'] + [f'"{c}" = "{d}"' for c, d in tipos_marcados.ler()['EPROC TJTO'].items()]
        linhas += ['["SISTEMA DE TESTE"]'] + [f'"{c}" = "{d}"' for c, d in tipos.items()]
        arquivo.write_text('\n'.join(linhas), encoding='utf-8')
        return tipos_marcados.aplicar(arquivo=arquivo)

    def lista(self):
        return dict(TipoDocumentoMarcado.objects.filter(sistema=self.sistema).values_list('codigo', 'descricao'))

    def test_tipo_novo_no_arquivo_entra_na_lista(self):
        resultado = self.aplicar({'1': 'PETIÇÃO INICIAL', '43': 'OFÍCIO'})
        self.assertEqual(self.lista(), {'1': 'PETIÇÃO INICIAL', '43': 'OFÍCIO'})
        self.assertEqual(resultado.acrescentados, {'SISTEMA DE TESTE': ['1', '43']})
        self.assertFalse(self.aplicar({'1': 'PETIÇÃO INICIAL', '43': 'OFÍCIO'}).mudou)  # aplicar de novo não muda

    def test_tipo_tirado_no_admin_nao_volta(self):
        self.aplicar({'1': 'PETIÇÃO INICIAL', '43': 'OFÍCIO'})
        TipoDocumentoMarcado.objects.filter(sistema=self.sistema, codigo='43').delete()
        self.aplicar({'1': 'PETIÇÃO INICIAL', '43': 'OFÍCIO'})
        self.assertEqual(set(self.lista()), {'1'})

    def test_tipo_retirado_do_arquivo_sai_da_lista(self):
        self.aplicar({'1': 'PETIÇÃO INICIAL', '43': 'OFÍCIO'})
        resultado = self.aplicar({'1': 'PETIÇÃO INICIAL'})
        self.assertEqual(set(self.lista()), {'1'})
        self.assertEqual(resultado.retirados, {'SISTEMA DE TESTE': ['43']})
        self.assertFalse(TipoMarcadoAplicado.objects.filter(sistema=self.sistema, codigo='43').exists())
        self.aplicar({'1': 'PETIÇÃO INICIAL', '43': 'OFÍCIO'})  # se voltar ao arquivo, volta à lista
        self.assertEqual(set(self.lista()), {'1', '43'})

    def test_tipo_posto_no_admin_fica(self):
        TipoDocumentoMarcado.objects.create(sistema=self.sistema, codigo='16', descricao='CERTIDÃO')
        self.aplicar({'1': 'PETIÇÃO INICIAL'})
        self.aplicar({})
        self.assertEqual(set(self.lista()), {'16'})

    def test_tipo_que_ja_estava_na_lista_nao_duplica_nem_muda(self):
        TipoDocumentoMarcado.objects.create(sistema=self.sistema, codigo='1', descricao='descrição local')
        resultado = self.aplicar({'1': 'PETIÇÃO INICIAL'})
        self.assertEqual(self.lista(), {'1': 'descrição local'})
        self.assertEqual(resultado.acrescentados, {})
        # Passou a ser do arquivo: se sair dele, sai da lista.
        self.aplicar({})
        self.assertEqual(self.lista(), {})

    def test_sistema_do_arquivo_sem_cadastro_e_informado(self):
        arquivo = Path(self.pasta.name) / 'tipos.toml'
        arquivo.write_text('["EPROC TJTO"]\n' + '\n'.join(f'"{c}" = "{d}"' for c, d in
                                                           tipos_marcados.ler()['EPROC TJTO'].items())
                           + '\n["SISTEMA INEXISTENTE"]\n"1" = "X"\n', encoding='utf-8')
        self.assertEqual(tipos_marcados.aplicar(arquivo=arquivo).sem_cadastro, ['SISTEMA INEXISTENTE'])

    def test_comando_aplica_e_avisa_quando_nada_muda(self):
        saida = io.StringIO()
        call_command('aplicar_tipos_marcados', stdout=saida)
        self.assertIn('Nada a mudar', saida.getvalue())
        TipoMarcadoAplicado.objects.filter(codigo='43').delete()
        TipoDocumentoMarcado.objects.filter(codigo='43').delete()
        saida = io.StringIO()
        call_command('aplicar_tipos_marcados', stdout=saida)
        self.assertIn('EPROC TJTO: acrescentados 43', saida.getvalue())
