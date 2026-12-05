"""Minimização do texto antes do provedor (planos/sintese.md, S3.4)."""
from django.test import SimpleTestCase

from sintese.fonte import DadosSensiveis
from sintese.minimizacao import minimizar

SENSIVEIS = DadosSensiveis(documentos=frozenset({'11144477735', '1234567'}), filiacao=frozenset({'Maria da Silva'}),
                           enderecos=frozenset({'Rua das Flores'}), ceps=frozenset({'77000000'}))


class Minimizar(SimpleTestCase):
    def test_dados_do_processo(self):
        texto = ('O réu, CPF 111.444.777-35, RG 1.234.567 SSP/TO, filho de MARIA DA  SILVA, residente na '
                 'rua das flores, CEP 77000-000.')
        self.assertEqual(minimizar(texto, SENSIVEIS),
                         'O réu, CPF [DOCUMENTO], RG [DOCUMENTO] SSP/TO, filho de [FILIAÇÃO], residente na '
                         '[ENDEREÇO], CEP [CEP].')

    def test_padroes_genericos(self):
        texto = ('CPF 529.982.247-25 ou 52998224725; CNPJ 01.786.078/0001-46; CEP 77.001-002; '
                 'fulano@exemplo.com.br; (63) 99999-1234.')
        self.assertEqual(minimizar(texto),
                         'CPF [CPF] ou [CPF]; CNPJ [CNPJ]; CEP [CEP]; [E-MAIL]; [TELEFONE].')

    def test_nao_estraga_o_que_importa(self):
        texto = ('Processo 0013563-11.2026.8.27.2722, evento 24, em 05/12/2026, prazo de 15 dias, '
                 'Lei 8.069/1990, valor R$ 1.234,56, protocolo 12345678901.')
        self.assertEqual(minimizar(texto, SENSIVEIS), texto)

    def test_vazio(self):
        self.assertEqual(minimizar('', SENSIVEIS), '')
