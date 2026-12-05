"""Utilidades do módulo (planos/sintese.md, S0.5)."""
from django.db import connection, models
from django.test import TestCase
from django.test.utils import isolate_apps

from sintese.comum import Imutavel, RegistroImutavel, estimar_tokens


@isolate_apps('sintese')
class Imutabilidade(TestCase):
    def setUp(self):
        class Saida(Imutavel):
            chave = models.CharField(max_length=20, unique=True)
            valor = models.CharField(max_length=20)

            class Meta:
                app_label = 'sintese'

        with connection.schema_editor() as editor:
            editor.create_model(Saida)
        self.Saida = Saida

    def test_inclui(self):
        self.Saida.objects.create(chave='a', valor='1')
        self.assertEqual(self.Saida.objects.get().valor, '1')

    def test_nao_altera_pelo_objeto(self):
        s = self.Saida.objects.create(chave='a', valor='1')
        s.valor = '2'
        with self.assertRaises(RegistroImutavel):
            s.save()
        self.assertEqual(self.Saida.objects.get().valor, '1')

    def test_nao_altera_pelo_queryset(self):
        s = self.Saida.objects.create(chave='a', valor='1')
        with self.assertRaises(RegistroImutavel):
            self.Saida.objects.update(valor='2')
        s.valor = '2'
        with self.assertRaises(RegistroImutavel):
            self.Saida.objects.bulk_update([s], ['valor'])

    def test_apaga(self):
        self.Saida.objects.create(chave='a', valor='1').delete()
        self.assertFalse(self.Saida.objects.exists())

    def test_get_or_create_e_idempotente(self):
        """R6: a segunda gravação com a mesma chave devolve a primeira, sem erro e sem alterar."""
        primeira, criada = self.Saida.objects.get_or_create(chave='a', defaults={'valor': '1'})
        segunda, criada_de_novo = self.Saida.objects.get_or_create(chave='a', defaults={'valor': '2'})
        self.assertTrue(criada)
        self.assertFalse(criada_de_novo)
        self.assertEqual((segunda.pk, segunda.valor), (primeira.pk, '1'))


class Tokens(TestCase):
    def test_estimativa_para_mais(self):
        self.assertEqual(estimar_tokens(''), 0)
        self.assertEqual(estimar_tokens(None), 0)
        self.assertEqual(estimar_tokens('abc'), 1)
        self.assertEqual(estimar_tokens('abcd'), 2)
        texto = 'O juízo julgou procedente o pedido. ' * 100
        self.assertGreater(estimar_tokens(texto), len(texto) / 4)
