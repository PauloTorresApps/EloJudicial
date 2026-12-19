"""Verificação e escore (planos/sintese.md, S8), com o cliente do OpenRouter simulado."""
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from ingestao.models import PaginaExtraida
from judicial.models import ProcessoVinculado
from sintese import execucao as fluxo
from sintese import olhadinha, verificacao
from sintese.models import Execucao, NarrativaFase
from sintese.tests.test_consolidacao import (AUDIENCIA_INSTRUCAO, TEXTO_DECISAO, BaseConsolidacao, delta, efeito,
                                             item, mudanca, narrativa)
from sintese.tests.test_fonte import DECISAO, INICIAL
from sintese.tests.test_vinculos import TEXTO_PETICAO, peca, residuo


class Escore(SimpleTestCase):
    def test_pesos_por_nivel(self):
        alertas = [SimpleNamespace(nivel=n, regra='x') for n in ('erro', 'aviso', 'aviso', 'info')]
        self.assertEqual(verificacao.escore(alertas), (70, 5))
        self.assertEqual(verificacao.escore([SimpleNamespace(nivel='erro', regra='x')] * 9)[0], 0)

    def test_decisao_nao_ingerida_nao_pesa(self):
        """Mede a entrada, não a síntese: na execução 206, 15 despachos não ingeridos zeravam o escore."""
        alertas = [SimpleNamespace(nivel='aviso', regra='decisao_nao_ingerida')] * 15
        alertas.append(SimpleNamespace(nivel='aviso', regra='ordem_narrativa'))
        self.assertEqual(verificacao.escore(alertas), (95, 5))


class Regras(BaseConsolidacao):
    def regras(self, e):
        return sorted(e.alertas.values_list('regra', flat=True))

    def test_sintese_limpa_tem_escore_cheio(self):
        e, _ = self.uma_fase(delta([item(situacao='deferido')]), narrativa())
        self.assertEqual((e.escore, e.versao_escore, self.regras(e)), (100, 5, []))

    def test_leitura_que_ficou_vazia_vira_aviso(self):
        pagina = 'Requer a progressao de regime, pois cumpriu o tempo exigido. ' * 30
        self.com_paginas(DECISAO, pagina, pagina)
        vazia = peca('peticao', resumo='Pede algo.')  # sem fatos e sem itens, nas duas leituras
        e, _ = self.gerar(vazia, vazia, residuo('sem_vinculo'), delta([item(situacao='deferido')]), narrativa())
        alerta = e.alertas.get(regra='leitura_vazia')
        self.assertEqual((alerta.nivel, alerta.documentos), ('aviso', [DECISAO]))
        self.assertIn('veio sem os fatos e os itens, mesmo lida de novo', alerta.mensagem)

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

    def test_fechamento_e_ressalvas_podem_voltar_a_pecas_anteriores(self):
        # sintese/docs/0043: os dois parágrafos finais resumem a fase inteira
        e, _ = self.uma_fase(delta([item()]), narrativa(
            f'A inicial foi proposta [doc:{INICIAL}].', f'O juízo decidiu [doc:{DECISAO}].',
            f'Ao fim da fase, segue pendente o pedido da inicial [doc:{INICIAL}].',
            f'Ressalvas da fase: a inicial não foi analisada [doc:{INICIAL}].'))
        self.assertFalse(e.alertas.filter(regra='ordem_narrativa').exists())

    def test_pagina_sem_texto_analisada(self):
        arquivo = self.com_paginas(DECISAO, TEXTO_DECISAO)
        PaginaExtraida.objects.create(arquivo=arquivo, numero=2, situacao='ilegivel', metodo='ocr', qualidade=0.1)
        e, _ = self.gerar(peca('decisao', resultado='deferido', trecho=TEXTO_DECISAO), residuo('sem_vinculo'),
                          delta([item(situacao='deferido')]), narrativa())
        self.assertIn('1 página(s) sem texto', e.alertas.get(regra='insumo_baixa_qualidade').mensagem)

    def test_vigencia_do_estado_diferente_da_calculada(self):
        with mock.patch('sintese.vigencia.Resultado.situacoes', return_value={DECISAO: 'reformada'}):
            e, _ = self.uma_fase(delta([item(situacao='deferido')]), narrativa())
        self.assertEqual(e.alertas.get(regra='vigencia_incorreta').nivel, 'erro')
        self.assertEqual(e.escore, 80)

    def test_vigencia_conflitante(self):
        """O tribunal anula (movimento 11373, Refer. ao Evento 2); a leitura das peças diz "revogada"."""
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        self.evento(3, 'SENTENÇA', complementos=['Refer. ao Evento 2'], codigo_tpu=11373, texto='Anulo a decisão.')
        e, _ = self.gerar(peca('decisao', resultado='deferido', trecho=TEXTO_DECISAO),
                          peca('sentenca', trecho='Anulo a decisão.'), residuo('sem_vinculo'),
                          delta([item(situacao='deferido')]), narrativa(),  # fase 1; a sentença abre a fase 2
                          delta(efeitos=[efeito(tipo='revogada')]), narrativa('O juízo anulou [doc:d3].'))
        self.assertEqual(e.estado, 'consolidada')
        alerta = e.alertas.get(regra='vigencia_conflitante')
        self.assertEqual((alerta.nivel, sorted(alerta.documentos)), ('aviso', sorted([DECISAO, 'd3'])))
        self.assertIn('Valeu movimento do tribunal: anulada; descartado: leitura das peças: revogada', alerta.mensagem)
        self.assertEqual(e.status_decisoes.get(documento__id_documento=DECISAO).situacao, 'anulada')
        self.assertFalse(e.alertas.filter(regra__in=('vigencia_incorreta', 'efeito_sem_amparo')).exists())

    def test_efeito_sem_amparo(self):
        """Rede de segurança: um efeito que passasse pela conferência do delta citando peça que não é decisão."""
        with mock.patch('sintese.estado.problemas', return_value=[]):
            e, _ = self.uma_fase(delta([item(situacao='deferido')],
                                       efeitos=[efeito(decisao=INICIAL, tipo='revogada', documentos=(DECISAO,))]),
                                 narrativa())
        alerta = e.alertas.get(regra='efeito_sem_amparo')
        self.assertEqual(alerta.nivel, 'erro')
        self.assertIn('não é decisão, sentença nem acórdão', alerta.mensagem)
        self.assertFalse(e.alertas.filter(regra='vigencia_conflitante').exists())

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


class RegrasDaOlhadinha(BaseConsolidacao):
    """As regras da seção 8 do plano da Olhadinha (E8, sintese/docs/0026): um positivo e um negativo por regra."""

    def regras(self, e):
        return sorted(e.alertas.values_list('regra', flat=True))

    def ordem(self, polos=('PA',), documentos=(DECISAO,), **campos):
        return {**item('ordem', 'pendente', documentos, 'determinacao', polos), 'descricao': 'Apresentar defesa',
                **campos}

    def descartar(self, e):
        """Para gerar de novo do zero: a descartada não serve de base para a recomposição (sintese/docs/0033)."""
        fluxo.decidir(e.pk, self.ana, 'descartar')

    def test_polo_nao_identificado(self):
        e, _ = self.uma_fase(delta([self.ordem(polos=('nao_identificado',))]), narrativa())
        self.assertIn('a Olhadinha não o mostra', e.alertas.get(regra='polo_nao_identificado').mensagem)
        self.descartar(e)
        e, _ = self.uma_fase(delta([self.ordem()]), narrativa())
        self.assertNotIn('polo_nao_identificado', self.regras(e))

    def test_pedido_de_parte_em_peca_do_juizo(self):
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        e, _ = self.gerar(peca('decisao', resultado='deferido', trecho=TEXTO_DECISAO, autor='juizo'),
                          residuo('sem_vinculo'), delta([item(polos=('PA',))]), narrativa())
        self.assertIn('a peça que o registra é do juízo', e.alertas.get(regra='polo_incompativel').mensagem)

    def test_pedido_de_parte_em_termo_de_audiencia(self):
        """O termo de audiência é do juízo, mas registra o pedido oral da parte (5000976-87.2013.8.27.2733, E9)."""
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        e, _ = self.gerar(peca('termo_ou_ata', trecho=TEXTO_DECISAO, autor='juizo'),
                          residuo('sem_vinculo'), delta([item(polos=('PA',))]), narrativa())
        self.assertNotIn('polo_incompativel', self.regras(e))

    def test_pedido_de_parte_em_peca_da_parte(self):
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        e, _ = self.gerar(peca('decisao', resultado='deferido', trecho=TEXTO_DECISAO, autor='advocacia'),
                          residuo('sem_vinculo'), delta([item(polos=('PA',))]), narrativa())
        self.assertNotIn('polo_incompativel', self.regras(e))

    def test_ordem_a_parte_sem_ato_do_juizo(self):
        e, _ = self.uma_fase(delta([self.ordem(documentos=(INICIAL,))]), narrativa(f'A inicial [doc:{INICIAL}].'))
        self.assertIn('não cita nenhum ato do juízo', e.alertas.get(regra='polo_incompativel').mensagem)
        self.descartar(e)
        e, _ = self.uma_fase(delta([self.ordem()]), narrativa())
        self.assertNotIn('polo_incompativel', self.regras(e))

    def gerar_com_prazo(self, prazo):
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        e, _ = self.gerar(peca('decisao', trecho=TEXTO_DECISAO, itens=[('determinacao', 10)]), residuo('sem_vinculo'),
                          delta([self.ordem(prazo_dias=prazo)]), narrativa())
        return e

    def test_prazo_sem_fonte(self):
        alerta = self.gerar_com_prazo(15).alertas.get(regra='prazo_sem_fonte')
        self.assertIn('O prazo de 15 dias', alerta.mensagem)

    def test_prazo_com_fonte(self):
        self.assertNotIn('prazo_sem_fonte', self.regras(self.gerar_com_prazo(10)))

    def test_prazo_sem_extracao_nao_se_confere(self):
        e, _ = self.uma_fase(delta([self.ordem(prazo_dias=15, documentos=(INICIAL,))]),
                             narrativa(f'A inicial [doc:{INICIAL}].'))  # a inicial não tem análise
        self.assertNotIn('prazo_sem_fonte', self.regras(e))

    def gerar_apreciada(self, *documentos):
        self.com_paginas(INICIAL, TEXTO_PETICAO)
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        e, _ = self.gerar(peca('inicial'), peca('decisao', [(INICIAL, 'aprecia')], 'deferido', trecho=TEXTO_DECISAO),
                          residuo('sem_vinculo'), delta([item(documentos=documentos)]), narrativa())
        return e

    def test_pendencia_com_decisao_posterior(self):
        e = self.gerar_apreciada(INICIAL)
        alerta = e.alertas.get(regra='pendencia_com_decisao_posterior')
        self.assertEqual(sorted(alerta.documentos), sorted([INICIAL, DECISAO]))

    def test_pendencia_que_cita_a_decisao(self):
        """A consolidação usou a decisão no pedido e o manteve pendente: ela decidiu outra coisa."""
        self.assertNotIn('pendencia_com_decisao_posterior', self.regras(self.gerar_apreciada(INICIAL, DECISAO)))

    def test_riscos_diferentes_entre_polos(self):
        with mock.patch.object(olhadinha.Quadro, 'pontos', lambda self, polo: [str(self.polo)]):
            e, _ = self.uma_fase(delta([item()]), narrativa())
        self.assertIn('riscos_diferentes_entre_polos', self.regras(e))
        self.assertEqual(e.alertas.get(regra='riscos_diferentes_entre_polos', mensagem__contains='Polo ativo').nivel,
                         'erro')

    def test_olhadinha_sem_citacao(self):
        with mock.patch.object(olhadinha.Quadro, 'markdown', lambda self: '- Linha solta\n- Citada [doc:x]\n'):
            e, _ = self.uma_fase(delta([item()]), narrativa())
        self.assertIn('Linha solta', e.alertas.get(regra='olhadinha_sem_citacao').mensagem)

    def test_olhadinha_limpa(self):
        e, _ = self.uma_fase(delta([item(), self.ordem()]), narrativa())
        self.assertFalse({'riscos_diferentes_entre_polos', 'olhadinha_sem_citacao'} & set(self.regras(e)))

    def test_escore_antigo_preservado(self):
        e, _ = self.uma_fase(delta([item()]), narrativa())
        Execucao.objects.filter(pk=e.pk).update(escore=90, versao_escore=3)
        e.refresh_from_db()
        verificacao.verificar(e)
        e.refresh_from_db()
        self.assertEqual((e.escore, e.versao_escore), (90, 3))
