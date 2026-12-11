"""Estatísticas das execuções (planos/sintese.md, S10.2): só contagens, nada do conteúdo do processo."""
from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.utils import timezone

from sintese import estatisticas
from sintese.models import Execucao
from sintese.tests.test_consolidacao import TEXTO_DECISAO, BaseConsolidacao, delta, item, narrativa
from sintese.tests.test_fonte import DECISAO
from sintese.tests.test_llm import resposta

Estado = Execucao.Estado


class Estatisticas(BaseConsolidacao):
    def comando(self, *args):
        saida = StringIO()
        call_command('estatisticas_sintese', *args, stdout=saida)
        return saida.getvalue()

    def test_contagens_da_execucao_consolidada(self):
        e, _ = self.uma_fase(delta([item(situacao='deferido')]), narrativa())
        self.assertEqual(e.estado, Estado.CONSOLIDADA)
        r = estatisticas.calcular()
        self.assertEqual((r['execucoes'], r['processos'], r['usuarios']), (1, 1, 1))
        self.assertEqual(r['por_estado'], {Estado.CONSOLIDADA: 1})
        self.assertEqual(r['unidades'], {'extraida': 1})
        self.assertEqual(r['narrativas'], {'llm': 1})
        self.assertEqual(r['escore']['n'], 1)
        self.assertEqual(r['minutos_ate_revisao']['n'], 1)

        texto = self.comando()
        self.assertIn('Execuções de o início a hoje: 1 (1 processo(s), 1 usuário(s)).', texto)
        self.assertIn('Aguardando a sua revisão: 1', texto)
        self.assertIn('Uso do modelo de IA, por etapa:', texto)
        self.assertIn('mapear: 1 chamada(s)', texto)
        # nada do processo: nem o número, nem o documento
        self.assertNotIn(self.processo.numero, texto)
        self.assertNotIn(DECISAO, texto)

    def test_falha_contada_pela_etapa_em_que_parou(self):
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        self.gerar(*[resposta('não é JSON')] * 3)  # a análise da decisão não acerta o esquema
        r = estatisticas.calcular()
        self.assertEqual(r['por_estado'], {Estado.FALHOU: 1})
        self.assertEqual(r['falhas_por_etapa'], {Estado.MAPEANDO: 1})

    def test_periodo(self):
        self.uma_fase(delta([item(situacao='deferido')]), narrativa())
        amanha = timezone.localdate() + timedelta(days=1)
        self.assertEqual(estatisticas.calcular(desde=amanha)['execucoes'], 0)
        self.assertEqual(estatisticas.calcular(ate=amanha)['execucoes'], 1)
        self.assertIn(': 0 (0 processo(s)', self.comando('--desde', amanha.isoformat()))
