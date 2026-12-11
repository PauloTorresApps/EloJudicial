"""Perspectiva pelo polo (sintese/docs/0015), sem banco."""
from django.test import SimpleTestCase

from sintese import perspectiva
from sintese.fonte import OUTROS_PARTICIPANTES, SEM_CODIGO, ParteDoProcesso

PARTES = [
    ParteDoProcesso('ANA', 'AT', 'AUTOR'),
    ParteDoProcesso('BETO', 'PA', 'RÉU'),
    ParteDoProcesso('CAIO', 'AT', 'AUTOR'),
    ParteDoProcesso('DORA', 'TC', 'Terceiro'),
    ParteDoProcesso('EVA', SEM_CODIGO, OUTROS_PARTICIPANTES),
]


class Polos(SimpleTestCase):
    def test_um_por_polo_na_ordem_do_processo_com_as_partes(self):
        self.assertEqual([(p.codigo, p.partes) for p in perspectiva.polos(PARTES)],
                         [('AT', ('ANA', 'CAIO')), ('PA', ('BETO',)), ('TC', ('DORA',)), (SEM_CODIGO, ('EVA',))])

    def test_partes_gravadas_na_execucao_dao_os_mesmos_polos(self):
        gravadas = [{'nome': p.nome, 'polo': p.polo, 'polo_descricao': p.polo_descricao} for p in PARTES]
        self.assertEqual(perspectiva.polos(gravadas), perspectiva.polos(PARTES))

    def test_opcoes_mostram_o_nome_do_polo_e_nunca_o_codigo(self):
        self.assertEqual(perspectiva.opcoes(PARTES), [
            {'valor': 'AT', 'nome': 'AUTOR (polo ativo)', 'partes': ('ANA', 'CAIO')},
            {'valor': 'PA', 'nome': 'RÉU (polo passivo)', 'partes': ('BETO',)},
            {'valor': 'TC', 'nome': 'Terceiro', 'partes': ('DORA',)},
            {'valor': SEM_CODIGO, 'nome': OUTROS_PARTICIPANTES, 'partes': ('EVA',)},
        ])


class Escolha(SimpleTestCase):
    def test_escolher_o_polo_ou_a_neutra(self):
        self.assertEqual(perspectiva.escolher(PARTES, 'AT'), {'polo': 'AT', 'polo_descricao': 'AUTOR'})
        self.assertEqual(perspectiva.escolher(PARTES, perspectiva.NEUTRA), {})
        with self.assertRaises(perspectiva.PerspectivaInvalida):
            perspectiva.escolher(PARTES, 'VI')
        with self.assertRaises(perspectiva.PerspectivaInvalida):
            perspectiva.escolher(PARTES, 'AT|ANA')  # o valor da tela antiga, por parte

    def test_chave_e_rotulo(self):
        autor = perspectiva.escolher(PARTES, 'AT')
        self.assertEqual((perspectiva.chave(autor), perspectiva.rotulo(autor)), ('AT', 'AUTOR (polo ativo)'))
        self.assertEqual((perspectiva.chave({}), perspectiva.rotulo({})), ('neutra', 'visão neutra (nenhum polo)'))

    def test_perspectiva_de_uma_parte_vale_como_o_polo_dela(self):
        antiga = {'nome': 'CAIO', 'polo': 'AT', 'polo_descricao': 'AUTOR'}  # anterior à 0015
        self.assertEqual(perspectiva.chave(antiga), 'AT')
        self.assertEqual(perspectiva.rotulo(antiga), 'CAIO (autor)')  # o registro mostra a parte escolhida então
        self.assertIn('polo "AT · AUTOR"', perspectiva.instrucao(antiga))
        self.assertNotIn('CAIO', perspectiva.instrucao(antiga))


class Instrucao(SimpleTestCase):
    def test_fala_do_polo_sem_nomes_e_sem_mudar_os_fatos(self):
        texto = perspectiva.instrucao(perspectiva.escolher(PARTES, 'AT'))
        self.assertTrue(texto.startswith('PERSPECTIVA DA SÍNTESE'))
        self.assertIn('polo "AT · AUTOR"', texto)
        self.assertIn('qualquer que seja o número de partes e de representantes', texto)
        self.assertIn('não aconselhe', texto)
        for nome in ('ANA', 'CAIO'):
            self.assertNotIn(nome, texto)
        self.assertEqual(perspectiva.instrucao({}), '')


class NomeSemDescricao(SimpleTestCase):
    def test_polo_sem_descricao_usa_o_nome_do_mni(self):
        self.assertEqual(perspectiva.nome_do_polo({'polo': 'TC', 'polo_descricao': ''}), 'Terceiro')
        self.assertEqual(perspectiva.nome_do_polo({'polo': 'CI', 'polo_descricao': ' '}), 'Outros participantes')
