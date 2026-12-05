"""Esquemas das saídas da LLM (planos/sintese.md, S3.3)."""
from dataclasses import dataclass
from typing import Literal

from django.test import SimpleTestCase

from sintese import esquemas


@dataclass
class Trecho:
    """Evidência literal."""
    pagina: int
    texto: str


@dataclass
class Saida:
    """Saída de teste."""
    tipo: Literal['decisao', 'peticao']
    resumo: str
    confianca: float
    urgente: bool
    citados: list[str]
    trechos: list[Trecho]
    observacao: str | None


VALIDO = {'tipo': 'decisao', 'resumo': 'r', 'confianca': 1, 'urgente': False, 'citados': ['a'],
          'trechos': [{'pagina': 2, 'texto': 't'}], 'observacao': None}


class JsonSchema(SimpleTestCase):
    def test_estrito(self):
        s = esquemas.json_schema(Saida)
        self.assertEqual(s['required'], ['tipo', 'resumo', 'confianca', 'urgente', 'citados', 'trechos', 'observacao'])
        self.assertIs(s['additionalProperties'], False)
        self.assertEqual(s['properties']['tipo'], {'type': 'string', 'enum': ['decisao', 'peticao']})
        self.assertEqual(s['properties']['trechos']['items']['properties']['pagina'], {'type': 'integer'})
        self.assertEqual(s['properties']['observacao'], {'anyOf': [{'type': 'string'}, {'type': 'null'}]})
        self.assertEqual(s['description'], 'Saída de teste.')

    def test_response_format(self):
        self.assertEqual(esquemas.response_format(Saida, estrito=False), {'type': 'json_object'})
        rf = esquemas.response_format(Saida)
        self.assertEqual((rf['type'], rf['json_schema']['name'], rf['json_schema']['strict']), ('json_schema', 'Saida', True))


class Validar(SimpleTestCase):
    def test_valido(self):
        s = esquemas.validar(Saida, VALIDO)
        self.assertEqual((s.tipo, s.confianca, s.trechos[0].pagina), ('decisao', 1.0, 2))
        self.assertIsInstance(s.trechos[0], Trecho)

    def test_invalidos(self):
        casos = {
            'tipo': ({'tipo': 'sentenca'}, 'tipo'),
            'faltando': ({'resumo': None}, 'resumo'),
            'sobrando': ({'extra': 1}, 'extra'),
            'tipo errado': ({'urgente': 'sim'}, 'urgente'),
            'bool não é int': ({'trechos': [{'pagina': True, 'texto': 't'}]}, 'trechos[0].pagina'),
            'lista': ({'citados': 'a'}, 'citados'),
        }
        for nome, (troca, onde) in casos.items():
            with self.subTest(nome):
                dados = {**VALIDO, **troca}
                if nome == 'faltando':
                    del dados['resumo']
                with self.assertRaisesMessage(esquemas.SaidaInvalida, onde):
                    esquemas.validar(Saida, dados)
