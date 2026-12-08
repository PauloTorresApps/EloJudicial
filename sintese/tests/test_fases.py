"""Fases do processo pela TPU (planos/sintese.md, S6)."""
import io
import json
import tempfile
from dataclasses import dataclass
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase

from sintese import fases, tabelas
from sintese.models import Fase
from sintese.tests.test_retrato import BaseRetrato

INQUERITO, ACAO_PENAL, EXECUCAO_DA_PENA, ANPP = 279, 283, 386, 14678
RECEBIMENTO_DENUNCIA, AUDIENCIA_INSTRUCAO, JULGAMENTO, PROCEDENCIA = 391, 12749, 193, 219
RECURSO_SEM_EFEITO_SUSPENSIVO, TRANSITO, REATIVACAO, BAIXA, JUNTADA = 1059, 848, 849, 22, 85


@dataclass
class Mov:
    numero: int
    codigo_tpu: int | None = None


@dataclass
class Doc:
    evento: int
    descricao: str


def resumo(lista):
    return [(f['tipo'], f['ciclo'], f['evento_inicial'], f['evento_final'], f['origem']) for f in lista]


class Tabela(SimpleTestCase):
    def test_codigos_da_tabela_estao_na_arvore_da_tpu(self):
        t = tabelas.tpu_fases()
        for fase, codigos in t['fase_inicial'].items():
            for c in codigos:
                self.assertTrue(tabelas.ancestrais('classes', c), f'classe {c} ({fase}) fora da TPU')
        for fase, codigos in t['marcos'].items():
            for c in codigos:
                self.assertTrue(tabelas.ancestrais('movimentos', c), f'movimento {c} ({fase}) fora da TPU')

    def test_ancestrais(self):
        self.assertEqual(tabelas.ancestrais('movimentos', RECURSO_SEM_EFEITO_SUSPENSIVO)[:2], [1059, 1060])
        self.assertEqual(tabelas.ancestrais('movimentos', 999_999_999), [])

    def test_procedencia_desce_de_julgamento(self):
        self.assertIn(JULGAMENTO, tabelas.ancestrais('movimentos', PROCEDENCIA))


class Calculo(SimpleTestCase):
    def calcular(self, classe, *movimentos, documentos=()):
        return resumo(fases.calcular(classe, [Mov(*m) if isinstance(m, tuple) else Mov(m) for m in movimentos],
                                     documentos))

    def test_fase_inicial_pela_classe_e_descendentes(self):
        self.assertEqual(fases.fase_inicial(INQUERITO), 'investigacao')
        self.assertEqual(fases.fase_inicial(ACAO_PENAL), 'postulacao')
        self.assertEqual(fases.fase_inicial(EXECUCAO_DA_PENA), 'cumprimento')
        self.assertEqual(fases.fase_inicial(ANPP), 'cumprimento')
        self.assertEqual(fases.fase_inicial(None), 'postulacao')

    def test_acao_penal_ate_o_transito(self):
        self.assertEqual(
            self.calcular(ACAO_PENAL, 1, (2, RECEBIMENTO_DENUNCIA), (3, JUNTADA), (4, AUDIENCIA_INSTRUCAO),
                          (5, PROCEDENCIA), (6, TRANSITO), 7),
            [('postulacao', 1, 1, 3, 'classe'), ('instrucao', 1, 4, 4, 'movimento'),
             ('julgamento', 1, 5, 5, 'movimento'), ('encerramento', 1, 6, 7, 'movimento')])

    def test_marco_de_fase_anterior_abre_novo_ciclo(self):
        r = self.calcular(ACAO_PENAL, 1, (2, AUDIENCIA_INSTRUCAO), (3, PROCEDENCIA), (4, AUDIENCIA_INSTRUCAO))
        self.assertEqual([(t, c) for t, c, *_ in r], [('postulacao', 1), ('instrucao', 1), ('julgamento', 1),
                                                      ('instrucao', 2)])

    def test_julgamento_na_fase_recursal_e_o_do_recurso(self):
        r = self.calcular(INQUERITO, 1, (2, RECURSO_SEM_EFEITO_SUSPENSIVO), (3, PROCEDENCIA), (4, BAIXA))
        self.assertEqual([t for t, *_ in r], ['investigacao', 'recursal', 'encerramento'])

    def test_reabertura_volta_a_fase_inicial_da_classe(self):
        r = self.calcular(EXECUCAO_DA_PENA, 1, (2, BAIXA), (3, REATIVACAO))
        self.assertEqual([(t, c, o) for t, c, _, _, o in r],
                         [('cumprimento', 1, 'classe'), ('encerramento', 1, 'movimento'), ('cumprimento', 2, 'reabertura')])

    def test_marco_no_primeiro_evento_substitui_a_fase_da_classe(self):
        self.assertEqual(self.calcular(INQUERITO, (1, RECEBIMENTO_DENUNCIA), 2),
                         [('postulacao', 1, 1, 2, 'movimento')])

    def test_sem_codigo_tpu_pelo_tipo_do_documento(self):
        r = self.calcular(ACAO_PENAL, 1, 2, documentos=[Doc(2, 'Sentença')])
        self.assertEqual(r, [('postulacao', 1, 1, 1, 'classe'), ('julgamento', 1, 2, 2, 'documento')])

    def test_sem_movimentos(self):
        self.assertEqual(self.calcular(ACAO_PENAL), [('postulacao', 1, None, None, 'classe')])


class NaPreparacao(BaseRetrato):
    def test_preparar_grava_as_fases(self):
        e = self.preparar()
        lista = list(e.fases.all())
        self.assertEqual([(f.ordem, f.evento_inicial, f.evento_final) for f in lista], [(1, 1, 2)])
        self.assertEqual(fases.fase_do_evento(lista, 2), lista[0])
        self.assertEqual(fases.fase_do_evento(lista, None), lista[0])
        self.assertEqual(Fase.objects.filter(execucao=e).count(), 1)


class GerarTPU(SimpleTestCase):
    def test_converte_o_json_do_pdpj(self):
        with tempfile.TemporaryDirectory() as pasta:
            pasta = Path(pasta)
            movimentos = [{'id': 2, 'cod_item_pai': 1, 'situacao': 'A', 'nome': ' Filho ', 'data_versao': '2025-09-11 10:00'},
                          {'id': 1, 'cod_item_pai': None, 'situacao': 'I', 'nome': 'Raiz', 'data_versao': '2024-01-01 10:00'}]
            classes = [{'cod_item': 7, 'cod_item_pai': None, 'situacao': 'A', 'nome': 'Classe', 'data_versao': '2025-01-01 10:00'}]
            (pasta / 'm.json').write_text(json.dumps(movimentos))
            (pasta / 'c.json').write_text(json.dumps(classes))
            with mock.patch('sintese.management.commands.gerar_tpu.TPU', pasta):
                call_command('gerar_tpu', str(pasta / 'm.json'), str(pasta / 'c.json'), stdout=io.StringIO())
            linhas = (pasta / 'movimentos.tsv').read_text().splitlines()
            self.assertIn('Versão 2025-09-11', linhas[0])
            self.assertEqual(linhas[2:], ['1\t\tI\tRaiz', '2\t1\tA\tFilho'])
