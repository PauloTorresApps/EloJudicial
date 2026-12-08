"""Verificação e escore (planos/sintese.md, S8), com o cliente do OpenRouter simulado."""
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from ingestao.models import PaginaExtraida
from judicial.models import ProcessoVinculado
from sintese import verificacao
from sintese.models import NarrativaFase
from sintese.tests.test_consolidacao import (AUDIENCIA_INSTRUCAO, TEXTO_DECISAO, BaseConsolidacao, delta, item,
                                             mudanca, narrativa)
from sintese.tests.test_fonte import DECISAO, INICIAL
from sintese.tests.test_vinculos import TEXTO_PETICAO, peca, residuo


class Escore(SimpleTestCase):
    def test_pesos_por_nivel(self):
        alertas = [SimpleNamespace(nivel=n, regra='x') for n in ('erro', 'aviso', 'aviso', 'info')]
        self.assertEqual(verificacao.escore(alertas), (70, 2))
        self.assertEqual(verificacao.escore([SimpleNamespace(nivel='erro', regra='x')] * 9)[0], 0)

    def test_decisao_nao_ingerida_nao_pesa(self):
        """Mede a entrada, não a síntese: na execução 206, 15 despachos não ingeridos zeravam o escore."""
        alertas = [SimpleNamespace(nivel='aviso', regra='decisao_nao_ingerida')] * 15
        alertas.append(SimpleNamespace(nivel='aviso', regra='ordem_narrativa'))
        self.assertEqual(verificacao.escore(alertas), (95, 2))


class Regras(BaseConsolidacao):
    def regras(self, e):
        return sorted(e.alertas.values_list('regra', flat=True))

    def test_sintese_limpa_tem_escore_cheio(self):
        e, _ = self.uma_fase(delta([item(situacao='deferido')]), narrativa())
        self.assertEqual((e.escore, e.versao_escore, self.regras(e)), (100, 2, []))

    def test_contradicao_com_o_resultado_da_decisao(self):
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        e, _ = self.gerar(peca('decisao', resultado='indeferido', trecho=TEXTO_DECISAO), residuo('sem_vinculo'),
                          delta([item(situacao='deferido')]), narrativa())
        alerta = e.alertas.get(regra='contradicao_resultado')
        self.assertEqual(alerta.documentos, [DECISAO])
        self.assertIn('resultado indeferido', alerta.mensagem)
        self.assertEqual(e.escore, 95)
        self.assertIn('registra o resultado indeferido', e.versoes.get().markdown)  # o alerta entra na síntese

    def test_decisao_mista_nao_e_contradicao(self):
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        e, _ = self.gerar(peca('decisao', resultado='indeferido', trecho=TEXTO_DECISAO), residuo('sem_vinculo'),
                          delta([item(situacao='deferido'), item(chave='absolvicao', situacao='indeferido')]),
                          narrativa())
        self.assertTrue(e.versoes.exists())  # a verificação rodou (ela vem antes da versão)
        self.assertFalse(e.alertas.filter(regra='contradicao_resultado').exists())

    def test_outra_decisao_citada_sustenta_a_situacao(self):
        """Execução 206: a progressão deferida cita a decisão que deferiu e a posterior que indeferiu outra coisa."""
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        self.evento(3, 'DECISÃO', texto='Indefiro a justificativa e determino a regressão.')
        e, _ = self.gerar(peca('decisao', resultado='deferido', trecho=TEXTO_DECISAO),
                          peca('decisao', resultado='indeferido', trecho='Indefiro a justificativa'),
                          *[residuo('sem_vinculo')] * 2,
                          delta([item(situacao='deferido', documentos=(DECISAO, 'd3'))]),
                          narrativa(f'O juízo deferiu [doc:{DECISAO}] e depois indeferiu a justificativa [doc:d3].'))
        self.assertEqual(e.estado, 'consolidada')
        self.assertFalse(e.alertas.filter(regra='contradicao_resultado').exists())

    def test_pedido_decidido_citando_peca_que_nao_e_do_juizo(self):
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        self.evento(3, 'PETIÇÃO', codigo_tpu=AUDIENCIA_INSTRUCAO, texto=TEXTO_PETICAO)
        e, _ = self.gerar(peca('decisao', resultado='deferido', trecho=TEXTO_DECISAO), peca(),
                          residuo('sem_vinculo'), residuo('sem_vinculo'),
                          delta([item()]), narrativa(),
                          delta(mudancas=[mudanca()]), narrativa('A defesa se manifestou [doc:d3].'))
        alerta = e.alertas.get(regra='citacao_natureza_incompativel')
        self.assertEqual(alerta.documentos, ['d3'])
        self.assertIn('evento 3.1 (PETIÇÃO), que não é ato do juízo', alerta.mensagem)

    def test_decisao_fora_da_narrativa(self):
        e, _ = self.uma_fase(delta([item()]), narrativa(f'A inicial foi proposta [doc:{INICIAL}].'))
        self.assertEqual(e.alertas.get(regra='omissao_ato_decisorio').documentos, [DECISAO])

    def test_narrativa_fora_de_ordem(self):
        e, _ = self.uma_fase(delta([item()]), narrativa(f'O juízo decidiu [doc:{DECISAO}].',
                                                        f'Antes, a inicial [doc:{INICIAL}].'))
        self.assertEqual(e.alertas.get(regra='ordem_narrativa').documentos, [INICIAL])

    def test_pagina_sem_texto_analisada(self):
        arquivo = self.com_paginas(DECISAO, TEXTO_DECISAO)
        PaginaExtraida.objects.create(arquivo=arquivo, numero=2, situacao='ilegivel', metodo='ocr', qualidade=0.1)
        e, _ = self.gerar(peca('decisao', resultado='deferido', trecho=TEXTO_DECISAO), residuo('sem_vinculo'),
                          delta([item(situacao='deferido')]), narrativa())
        self.assertIn('1 página(s) sem texto', e.alertas.get(regra='insumo_baixa_qualidade').mensagem)

    def test_vigencia_do_estado_diferente_da_calculada(self):
        with mock.patch('sintese.estado.decisoes', return_value={DECISAO: 'reformada'}):
            e, _ = self.uma_fase(delta([item(situacao='deferido')]), narrativa())
        self.assertEqual(e.alertas.get(regra='vigencia_incorreta').nivel, 'erro')
        self.assertEqual(e.escore, 80)

    def test_citacao_inexistente(self):
        e, _ = self.uma_fase(delta([item(situacao='deferido')]), narrativa())
        fase = e.fases.get()
        NarrativaFase.objects.create(execucao=e, fase=fase, versao=2, texto='Algo [doc:nao-existe].', origem='llm')
        alertas = verificacao.Verificador(e).verificar()
        self.assertIn('citacao_inexistente', [a.regra for a in alertas])

    def test_autos_apartados(self):
        ProcessoVinculado.objects.create(processo=self.processo, numero='00012341420248272730', vinculo='CX')
        e = self.preparar()
        alerta = e.alertas.get(regra='autos_apartados')
        self.assertEqual(alerta.nivel, 'info')
        self.assertIn('0001234-14.2024.8.27.2730 (CX)', alerta.mensagem)
