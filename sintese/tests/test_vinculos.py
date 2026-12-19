"""Vinculação e vigência (planos/sintese.md, S5), com o cliente do OpenRouter simulado: nada sai da máquina."""
from datetime import timedelta
from unittest import mock

from django.test import SimpleTestCase

from judicial.models import DocumentoProcesso, Movimento
from sintese import execucao as fluxo
from sintese import tasks, vigencia, vinculos
from sintese.models import Alerta, Execucao, MovimentoAnalisado, ResiduoVinculo, StatusDecisao, Vinculo
from sintese.tabelas import eventos_referidos
from sintese.tests.test_fonte import DECISAO, INICIAL
from sintese.tests.test_llm import resposta
from sintese.tests.test_mapeamento import BaseMap

Estado, Camada, Situacao = Execucao.Estado, Vinculo.Camada, StatusDecisao.Situacao
TEXTO_PETICAO = 'Vem a defesa se manifestar sobre a decisão anterior.'


def peca(tipo='peticao', referencias=(), resultado='nao_se_aplica', trecho=TEXTO_PETICAO, resumo='Resumo.',
         autor='advocacia', itens=()):
    """A resposta do MAP; `referencias`: [(id_documento, relação)], com o trecho = `trecho`; `itens`:
    [(tipo, prazo_dias)]."""
    return resposta({
        'tipo_de_ato': tipo, 'autor': autor, 'resumo': resumo, 'resultado': resultado, 'fatos': [],
        'itens': [{'tipo': t, 'descricao': 'Item.', 'destinatario': None, 'prazo_dias': d,
                   'trecho': {'pagina': 1, 'texto': trecho}} for t, d in itens],
        'incertezas': [],
        'referencias': [{'documento': f'doc:{d}', 'relacao': r,
                         'resultado': resultado if r == 'aprecia' else 'nao_se_aplica',
                         'trecho': {'pagina': 1, 'texto': trecho}}
                        for d, r in referencias]})


def residuo(situacao='vinculado', documento=DECISAO, relacao='responde', trecho=TEXTO_PETICAO):
    vinculado = situacao in ('vinculado', 'nao_ingerido')
    return resposta({'situacao': situacao, 'documento': f'doc:{documento}' if vinculado else None,
                     'relacao': relacao if vinculado else None,
                     'trecho': {'pagina': 1, 'texto': trecho} if vinculado else None, 'justificativa': 'Porque.'})


class Referencias(SimpleTestCase):
    def test_formatos_do_eproc(self):
        casos = {
            'Refer.  ao Evento 12': [12],
            'Refer. ao Evento: 13': [13],
            'Refer. Evento 117': [117],
            'Refer.  ao Evento 23 e   ao Evento 24': [23, 24],
            'Refer. aos Eventos: 75 e 77': [75, 77],
            'no dia 03/03/2026 - Refer. aos Eventos: 239, 240, 241': [239, 240, 241],
            'Refer. aos Eventos: 154 e 155 - Ciência Tácita': [154, 155],
            'Refer.': [],
            'Prazo: 10 dias': [],
        }
        for complemento, esperado in casos.items():
            with self.subTest(complemento=complemento):
                self.assertEqual(eventos_referidos([complemento]), esperado)

    def test_varios_complementos_sem_repetir(self):
        self.assertEqual(eventos_referidos(['Refer. ao Evento 3', 'Refer. aos Eventos: 3 e 5']), [3, 5])


class BaseVinculo(BaseMap):
    encadear = True

    def evento(self, numero, descricao=None, complementos=(), codigo_tpu=None, texto=None, movimento=None):
        """Acrescenta o evento `numero` (depois dos dois do processo de exemplo), com um documento opcional."""
        inicio = self.processo.movimentos.get(id_movimento='2').data_hora
        Movimento.objects.create(processo=self.processo, id_movimento=str(numero), descricao=movimento or f'Evento {numero}',
                                 complementos=list(complementos), codigo_pai_nacional=codigo_tpu,
                                 data_hora=inicio + timedelta(days=numero))
        if descricao is None:
            return None
        id_documento = f'd{numero}'
        DocumentoProcesso.objects.create(processo=self.processo, id_documento=id_documento, id_movimento=str(numero),
                                         rotulo='DOC1', descricao=descricao, nivel_sigilo=0)
        if texto:
            self.com_paginas(id_documento, texto)
        return id_documento

    def vinculos(self, e):
        return [(v.origem.id_documento, v.destino.id_documento, v.relacao, v.camada)
                for v in Vinculo.objects.filter(execucao=e).select_related('origem', 'destino')]

    def status(self, e):
        """A vigência gravada (no fluxo, no fim da consolidação; aqui, logo depois da vinculação)."""
        vigencia.aplicar(e)
        return {s.documento.id_documento: s.situacao for s in StatusDecisao.objects.filter(execucao=e)}


class Estrutural(BaseVinculo):
    def test_retrato_guarda_os_eventos_citados_e_o_codigo_tpu(self):
        self.evento(3, complementos=['Refer. ao Evento 2', 'Refer. ao Evento 9'], codigo_tpu=106)
        e, _ = self.gerar()
        mv = MovimentoAnalisado.objects.get(execucao=e, numero=3)
        self.assertEqual((mv.eventos_referidos, mv.codigo_tpu), ([2], 106))  # o 9 é posterior: ignorado

    def test_refer_liga_a_peca_ao_evento_citado(self):
        d3 = self.evento(3, 'PETIÇÃO', ['Refer. ao Evento 2'], texto=TEXTO_PETICAO)
        e, simulado = self.gerar(peca())
        self.assertEqual(e.estado, Estado.VINCULADA)
        self.assertEqual(self.vinculos(e), [(d3, DECISAO, 'responde', Camada.ESTRUTURAL)])
        v = Vinculo.objects.get(execucao=e)
        self.assertEqual((v.confianca, v.evidencia, v.trecho), ('alta', 'Refer. ao evento 2', None))
        self.assertEqual(simulado.call_count, 1)  # só o MAP: com vínculo, a peça não vai ao resíduo

    def test_tipo_da_extracao_prevalece(self):
        d3 = self.evento(3, 'PETIÇÃO', ['Refer. ao Evento 2'], texto=TEXTO_PETICAO)
        e, _ = self.gerar(peca('recurso', [(DECISAO, 'recorre')]))
        self.assertEqual(self.vinculos(e), [(d3, DECISAO, 'recorre', Camada.ESTRUTURAL)])
        v = Vinculo.objects.get(execucao=e)
        self.assertEqual(v.evidencia, 'Refer. ao evento 2; confirmada pela análise da peça; '
                                      'regra processual: recurso recorre decisao')
        self.assertEqual(v.trecho, {'pagina': 1, 'texto': TEXTO_PETICAO})

    def test_cadeia_por_evento_sem_documento(self):
        self.evento(3, complementos=['Refer. ao Evento 2'])  # intimação: evento sem documento
        d4 = self.evento(4, 'PETIÇÃO', ['Refer. ao Evento 3'], texto=TEXTO_PETICAO)
        e, _ = self.gerar(peca())
        self.assertEqual(self.vinculos(e), [(d4, DECISAO, 'responde', Camada.ESTRUTURAL)])
        self.assertEqual(Vinculo.objects.get(execucao=e).evidencia, 'Refer. ao evento 3, seguindo 1 referência(s)')

    def test_cadeia_para_depois_do_limite_de_saltos(self):
        for n in range(3, 7):  # 3 → 2, 4 → 3, 5 → 4, 6 → 5: do 6 até a decisão são 4 saltos
            self.evento(n, complementos=[f'Refer. ao Evento {n - 1}'])
        self.evento(7, 'PETIÇÃO', ['Refer. ao Evento 6'], texto=TEXTO_PETICAO)
        e, _ = self.gerar(peca(), residuo('sem_vinculo'))
        self.assertEqual(self.vinculos(e), [])

    def test_documento_formal_nao_e_origem_mas_serve_de_elo(self):
        self.evento(3, 'CIÊNCIA', ['Refer. ao Evento 2'], texto='Ciente.')
        self.evento(4, 'INTIMAÇÃO', ['Refer. ao Evento 2'])
        d5 = self.evento(5, 'PETIÇÃO', ['Refer. ao Evento 4'], texto=TEXTO_PETICAO)
        e, _ = self.gerar(peca())
        self.assertEqual(self.vinculos(e), [(d5, DECISAO, 'responde', Camada.ESTRUTURAL)])

    def test_mandado_devolvido_cumpre_o_mandado(self):
        d3 = self.evento(3, 'MANDADO')  # expedido: sem "Refer.", a cadeia termina nele
        d4 = self.evento(4, 'CERTIDÃO', ['Refer. ao Evento 3'], codigo_tpu=106, texto='Certifico que intimei.')
        e, _ = self.gerar(peca('certidao', trecho='Certifico que intimei.'))
        self.assertEqual(self.vinculos(e), [(d4, d3, 'cumpre', Camada.ESTRUTURAL)])


class Extracao(BaseVinculo):
    def test_referencia_da_extracao(self):
        self.com_paginas(INICIAL, 'Requer a liberdade do acusado.')
        self.com_paginas(DECISAO, TEXTO_PETICAO)
        e, _ = self.gerar(peca('inicial', trecho='Requer a liberdade do acusado.'),
                          peca('decisao', [(INICIAL, 'aprecia')], 'deferido'))
        self.assertEqual(self.vinculos(e), [(DECISAO, INICIAL, 'aprecia', Camada.EXTRACAO)])
        v = Vinculo.objects.get(execucao=e)
        self.assertEqual((v.confianca, v.evidencia), ('media', 'citada na peça'))


class Residuo(BaseVinculo):
    def test_peca_sem_vinculo_vai_ao_modelo_com_os_candidatos(self):
        d3 = self.evento(3, 'PETIÇÃO', texto=TEXTO_PETICAO)
        e, simulado = self.gerar(peca(), residuo())
        self.assertEqual((e.estado, e.pecas_por_vincular), (Estado.VINCULADA, 0))
        self.assertEqual(self.vinculos(e), [(d3, DECISAO, 'responde', Camada.RESIDUO)])
        v = Vinculo.objects.get(execucao=e)
        self.assertEqual((v.confianca, v.geracao.origem), ('llm', f'sintese:{e.pk}:vincular'))
        r = ResiduoVinculo.objects.get(execucao=e)
        self.assertEqual((r.situacao, r.candidatos), (ResiduoVinculo.Situacao.VINCULADA, [DECISAO, INICIAL]))
        indice, texto, candidatos = [m['content'] for m in self.corpo(simulado, 1)['messages'][-3:]]
        self.assertTrue(indice.startswith('ÍNDICE DO PROCESSO'))
        self.assertIn(f'PEÇA EM ANÁLISE: evento 3.1 [doc:{d3}]', texto)
        self.assertIn(f'[doc:{DECISAO}] evento 2.1', candidatos)

    def test_resumo_do_candidato_analisado_vai_junto(self):
        self.com_paginas(DECISAO, 'Recebo a denúncia.')
        self.evento(3, 'PETIÇÃO', texto=TEXTO_PETICAO)
        e, simulado = self.gerar(peca('decisao', resultado='deferido', trecho='Recebo a denúncia.',
                                      resumo='Recebeu a denúncia.'), peca(), residuo('sem_vinculo'), residuo())
        self.assertIn('Resumo: Recebeu a denúncia.', self.corpo(simulado, 3)['messages'][-1]['content'])

    def test_indeterminado_vira_alerta(self):
        d3 = self.evento(3, 'PETIÇÃO', texto=TEXTO_PETICAO)
        e, _ = self.gerar(peca(), residuo('indeterminado'))
        self.assertEqual((e.estado, self.vinculos(e)), (Estado.VINCULADA, []))
        alerta = e.alertas.get(regra='vinculo_indeterminado')
        self.assertEqual((alerta.nivel, alerta.documentos), (Alerta.Nivel.AVISO, [d3]))

    def test_sem_vinculo_nao_gera_alerta(self):
        self.evento(3, 'PETIÇÃO', texto=TEXTO_PETICAO)
        e, _ = self.gerar(peca(), residuo('sem_vinculo'))
        self.assertEqual(e.estado, Estado.VINCULADA)  # a vinculação rodou até o fim
        self.assertFalse(e.alertas.filter(regra='vinculo_indeterminado').exists())

    def test_contexto_do_processo_nao_gera_alerta(self):
        # sintese/docs/0038: a peça trata da situação do processo (ex.: comunica que o mandado foi cumprido)
        d3 = self.evento(3, 'PETIÇÃO', texto=TEXTO_PETICAO)
        e, _ = self.gerar(peca(), residuo('contexto'))
        self.assertEqual((e.estado, self.vinculos(e)), (Estado.VINCULADA, []))
        self.assertEqual(ResiduoVinculo.objects.get(execucao=e, documento__id_documento=d3).situacao,
                         ResiduoVinculo.Situacao.CONTEXTO)
        self.assertFalse(e.alertas.filter(regra='vinculo_indeterminado').exists())

    def test_peca_que_cita_evento_sem_documento_e_contexto_sem_ir_ao_modelo(self):
        # sintese/docs/0039: o despacho do evento 3 foi excluído (o evento ficou, sem documento)
        texto = 'Tendo em vista que o despacho de evento 3 fora anexado por equivoco, excluo dos autos.'
        self.evento(3, movimento='Decisão')
        self.evento(4, movimento='Cancelada a movimentação processual')
        d5 = self.evento(5, 'DESPACHO', texto=texto)
        e, simulado = self.gerar(peca('despacho', trecho=texto))  # sem resposta para a camada 4: não pode ser chamada
        self.assertEqual(e.estado, Estado.VINCULADA)
        r = ResiduoVinculo.objects.get(execucao=e, documento__id_documento=d5)
        self.assertEqual(r.situacao, ResiduoVinculo.Situacao.CONTEXTO)
        self.assertIn('evento 3', r.motivo)
        self.assertFalse(e.alertas.filter(regra='vinculo_indeterminado').exists())

    def test_evento_citado_com_documento_fica_com_o_modelo(self):
        texto = 'Manifeste-se sobre a petição do evento 2.'
        d3 = self.evento(3, 'DESPACHO', texto=texto)
        e, _ = self.gerar(peca('despacho', trecho=texto), residuo('indeterminado'))
        self.assertEqual(ResiduoVinculo.objects.get(execucao=e, documento__id_documento=d3).situacao,
                         ResiduoVinculo.Situacao.INDETERMINADA)

    def test_resposta_a_documento_nao_ingerido_vira_sugestao_de_ingerir(self):
        # sintese/docs/0046: a decisão aprecia "o pedido do MP", e a cota do MP (evento 3) não foi ingerida
        self.evento(3, 'COTA')  # sem texto: não ingerido
        texto = 'Trata-se de pedido de prisão formulado pelo Ministério Público.'
        d4 = self.evento(4, 'DECISÃO', texto=texto)
        e, simulado = self.gerar(peca('decisao', resultado='deferido', trecho=texto),
                                 residuo('nao_ingerido', documento='d3', relacao='aprecia', trecho=texto))
        self.assertEqual((e.estado, self.vinculos(e)), (Estado.VINCULADA, []))
        r = ResiduoVinculo.objects.get(execucao=e, documento__id_documento=d4)
        self.assertEqual((r.situacao, r.documento_citado), (ResiduoVinculo.Situacao.NAO_INGERIDA, 'd3'))
        self.assertIn('[doc:d3] evento 3.1 — COTA (NÃO INGERIDO', self.corpo(simulado, 1)['messages'][-1]['content'])
        alerta = e.alertas.get(regra='citacao_nao_ingerida')
        self.assertEqual((alerta.nivel, alerta.documentos), (Alerta.Nivel.AVISO, [d4, 'd3']))
        self.assertIn('responde, segundo a leitura da IA, a 3.1 (COTA), não ingerido', alerta.mensagem)
        self.assertFalse(e.alertas.filter(regra='vinculo_indeterminado').exists())

    def test_nao_ingerido_so_para_candidato_nao_ingerido(self):
        self.evento(3, 'PETIÇÃO', texto=TEXTO_PETICAO)
        texto = 'Diga o MP.'
        d4 = self.evento(4, 'DESPACHO', texto=texto)
        e, simulado = self.gerar(peca(referencias=[(DECISAO, 'responde')]), peca('despacho', trecho=texto),
                                 residuo('nao_ingerido', documento='d3', trecho=texto), residuo('sem_vinculo'))
        self.assertIn('nao_ingerido só vale para candidato marcado como não ingerido',
                      self.corpo(simulado, 3)['messages'][-1]['content'])
        r = ResiduoVinculo.objects.get(execucao=e, documento__id_documento=d4)
        self.assertEqual((r.situacao, r.documento_citado), (ResiduoVinculo.Situacao.SEM_VINCULO, ''))

    def test_vinculo_seguro_a_documento_nao_ingerido_fica_e_sugere_ingerir(self):
        d3 = self.evento(3, 'PETIÇÃO', texto=TEXTO_PETICAO)  # a decisão (evento 2) não foi ingerida
        e, _ = self.gerar(peca(), residuo())
        self.assertEqual(self.vinculos(e), [(d3, DECISAO, 'responde', Camada.RESIDUO)])
        self.assertEqual(e.alertas.get(regra='citacao_nao_ingerida').documentos, [d3, DECISAO])

    def test_referencia_do_map_a_documento_nao_ingerido_sugere_ingerir_sem_repetir(self):
        self.evento(3, 'CERTIDÃO')  # não ingerida
        d4 = self.evento(4, 'DESPACHO', texto='Diga o MP sobre a certidão retro.')
        d5 = self.evento(5, 'DESPACHO', texto='Diga o MP sobre a certidão do evento 3.')
        e, _ = self.gerar(peca('despacho', [('d3', 'menciona')], trecho='Diga o MP sobre a certidão retro.'),
                          peca('despacho', [('d3', 'menciona')], trecho='Diga o MP sobre a certidão do evento 3.'))
        avisos = [(a.documentos, a.mensagem) for a in e.alertas.filter(regra='citacao_nao_ingerida').order_by('pk')]
        self.assertEqual([d for d, _ in avisos], [[d5, 'd3'], [d4, 'd3']])  # o do d5 veio da preparação (0040)
        self.assertIn('Evento 4.1 (DESPACHO) cita 3.1 (CERTIDÃO), não ingerido', avisos[1][1])

    def test_documento_fora_dos_candidatos_ou_trecho_inventado_pede_de_novo(self):
        self.evento(3, 'PETIÇÃO', texto=TEXTO_PETICAO)
        e, simulado = self.gerar(peca(), residuo(documento='inventado'), residuo(trecho='Texto que não está lá.'),
                                 residuo())
        self.assertEqual(simulado.call_count, 4)
        erro = self.corpo(simulado, 3)['messages'][-1]['content']
        self.assertIn('trecho.texto: não é cópia literal', erro)
        self.assertEqual(Vinculo.objects.get(execucao=e).destino.id_documento, DECISAO)

    def test_falha_do_modelo_nao_derruba_a_execucao(self):
        d3 = self.evento(3, 'PETIÇÃO', texto=TEXTO_PETICAO)
        e, _ = self.gerar(peca(), *[resposta('não é JSON')] * 3)
        self.assertEqual(e.estado, Estado.VINCULADA)
        alerta = e.alertas.get(regra='vinculo_indeterminado')
        self.assertEqual((alerta.nivel, alerta.documentos), (Alerta.Nivel.INFO, [d3]))

    def test_peca_sem_anteriores_nao_vai_ao_modelo(self):
        self.com_paginas(INICIAL, 'Requer a liberdade do acusado.')
        e, simulado = self.gerar(peca('inicial', trecho='Requer a liberdade do acusado.'))
        self.assertEqual((e.estado, simulado.call_count), (Estado.VINCULADA, 1))

    def test_regra_processual_poe_o_destino_primeiro_na_lista(self):
        self.com_paginas(INICIAL, 'Requer a liberdade do acusado.')
        self.evento(3, 'CERTIDÃO', texto='Certifico o decurso.')
        d4 = self.evento(4, 'CONTESTAÇÃO', texto=TEXTO_PETICAO)
        e, _ = self.gerar(peca('inicial', trecho='Requer a liberdade do acusado.'),
                          peca('certidao', trecho='Certifico o decurso.'), peca('resposta'),
                          residuo('sem_vinculo'), residuo())
        candidatos = ResiduoVinculo.objects.get(execucao=e, documento__id_documento=d4).candidatos
        self.assertEqual(candidatos, [INICIAL, 'd3', DECISAO])


class Anexo(BaseVinculo):
    """O anexo complementa a peça que o juntou (sintese/docs/0057)."""

    def junto(self, numero, id_documento, descricao, texto, rotulo='DOC2', principal=''):
        """Outro documento no evento `numero`, depois do primeiro."""
        DocumentoProcesso.objects.create(
            processo=self.processo, id_documento=id_documento, id_movimento=str(numero), rotulo=rotulo,
            descricao=descricao, nivel_sigilo=0,
            principal=self.processo.documentos.get(id_documento=principal) if principal else None)
        arquivo = self.com_paginas(id_documento, texto)
        arquivo.sequencia = 2
        arquivo.save(update_fields=['sequencia'])
        return id_documento

    def test_documento_de_apoio_no_mesmo_evento_complementa_a_peticao(self):
        d3 = self.evento(3, 'PETIÇÃO', texto=TEXTO_PETICAO)
        certidao = self.junto(3, 'd3b', 'CERTIDÃO', 'Certidão carcerária do apenado.')
        e, simulado = self.gerar(peca(), peca('certidao', trecho='Certidão carcerária do apenado.'),
                                 residuo('sem_vinculo'))
        self.assertIn((certidao, d3, 'complementa', Camada.ESTRUTURAL), self.vinculos(e))
        v = Vinculo.objects.get(execucao=e, origem__id_documento=certidao)
        self.assertEqual((v.confianca, v.evidencia), ('media', 'juntado com a peça, no mesmo evento'))
        self.assertFalse(ResiduoVinculo.objects.filter(execucao=e, documento__id_documento=certidao).exists())
        self.assertEqual(simulado.call_count, 3)  # o anexo não vai ao resíduo

    def test_decisao_no_mesmo_evento_nao_e_anexo(self):
        self.evento(3, 'PETIÇÃO', texto=TEXTO_PETICAO)
        despacho = self.junto(3, 'd3b', 'DESPACHO', 'Diga o MP.')
        e, _ = self.gerar(peca(), peca('decisao', resultado='deferido', trecho='Diga o MP.'),
                          residuo('sem_vinculo'), residuo('sem_vinculo'))
        self.assertFalse(Vinculo.objects.filter(execucao=e, origem__id_documento=despacho).exists())

    def test_duas_peticoes_no_mesmo_evento_nao_se_prendem(self):
        self.evento(3, 'PETIÇÃO', texto=TEXTO_PETICAO)
        outra = self.junto(3, 'd3b', 'PETIÇÃO', 'Outra petição.')
        e, _ = self.gerar(peca(), peca(trecho='Outra petição.'), residuo('sem_vinculo'), residuo('sem_vinculo'))
        self.assertFalse(Vinculo.objects.filter(execucao=e, origem__id_documento=outra).exists())

    def test_vinculado_pelo_tribunal_complementa_com_confianca_alta(self):
        d3 = self.evento(3, 'PETIÇÃO', texto=TEXTO_PETICAO)
        anexo = self.junto(3, 'd3b', 'PETIÇÃO', 'Procuração e declaração.', principal=d3)
        e, _ = self.gerar(peca(), peca(trecho='Procuração e declaração.'), residuo('sem_vinculo'))
        v = Vinculo.objects.get(execucao=e, origem__id_documento=anexo)
        self.assertEqual((v.destino.id_documento, v.relacao, v.confianca, v.evidencia),
                         (d3, 'complementa', 'alta', 'anexo da peça, pelo tribunal'))


class CandidatosCitados(BaseVinculo):
    def test_documentos_do_evento_citado_vem_primeiro(self):
        """sintese/docs/0058: a petição que cita "o cálculo juntado no evento 3"."""
        self.evento(3, 'CÁLCULO', texto='Cálculo da pena.')
        self.evento(4, 'CERTIDÃO', texto='Certifico o decurso.')
        texto = 'Conforme o cálculo juntado no evento 3, requer a progressão.'
        d5 = self.evento(5, 'PETIÇÃO', texto=texto)
        e, _ = self.gerar(peca('calculo', trecho='Cálculo da pena.'), peca('certidao', trecho='Certifico o decurso.'),
                          peca(trecho=texto), residuo('sem_vinculo'), residuo('sem_vinculo'), residuo('sem_vinculo'))
        candidatos = ResiduoVinculo.objects.get(execucao=e, documento__id_documento=d5).candidatos
        self.assertEqual(candidatos[:2], ['d3', 'd4'])  # sem a citação, a certidão (mais próxima) vinha antes

    def test_sem_citacao_fica_a_ordem_de_proximidade(self):
        self.evento(3, 'CÁLCULO', texto='Cálculo da pena.')
        self.evento(4, 'CERTIDÃO', texto='Certifico o decurso.')
        d5 = self.evento(5, 'PETIÇÃO', texto=TEXTO_PETICAO)
        e, _ = self.gerar(peca('calculo', trecho='Cálculo da pena.'), peca('certidao', trecho='Certifico o decurso.'),
                          peca(), residuo('sem_vinculo'), residuo('sem_vinculo'), residuo('sem_vinculo'))
        self.assertEqual(ResiduoVinculo.objects.get(execucao=e, documento__id_documento=d5).candidatos[:2], ['d4', 'd3'])


class FanIn(BaseVinculo):
    def test_entrega_duplicada_conta_uma_vez(self):
        self.evento(3, 'PETIÇÃO', texto=TEXTO_PETICAO)
        self.evento(4, 'PETIÇÃO', texto=TEXTO_PETICAO)
        with mock.patch.object(tasks.vincular_execucao, 'delay'):
            e, _ = self.gerar(peca(), peca())
        e.refresh_from_db()
        self.assertEqual(e.estado, Estado.MAPEADA)
        pendentes = fluxo.iniciar_vinculacao(e)
        d3, d4 = (e.documentos.get(pk=pk) for pk in pendentes)
        self.assertTrue(fluxo.registrar_residuo(d3, ResiduoVinculo.Situacao.SEM_VINCULO, pendentes[d3.pk]))
        self.assertFalse(fluxo.registrar_residuo(d3, ResiduoVinculo.Situacao.SEM_VINCULO, pendentes[d3.pk]))
        e.refresh_from_db()
        self.assertEqual((e.pecas_por_vincular, e.estado), (1, Estado.VINCULANDO))
        self.assertTrue(fluxo.registrar_residuo(d4, ResiduoVinculo.Situacao.SEM_VINCULO, pendentes[d4.pk]))
        e.refresh_from_db()
        self.assertEqual((e.pecas_por_vincular, e.estado), (0, Estado.VINCULADA))

    def test_tarefa_de_execucao_que_nao_esta_mapeada(self):
        e = fluxo.preparar(self.execucao())
        tasks.vincular_execucao.delay(e.pk)
        e.refresh_from_db()
        self.assertEqual(e.estado, Estado.PREPARADA)


class Vigencia(BaseVinculo):
    def recurso_e_julgamento(self, resultado):
        self.com_paginas(DECISAO, 'Condeno o réu.')
        d3 = self.evento(3, 'APELAÇÃO', texto='Recorre da decisão.')
        respostas = [peca('decisao', resultado='procedente', trecho='Condeno o réu.'),
                     peca('recurso', [(DECISAO, 'recorre')], trecho='Recorre da decisão.')]
        if resultado:
            self.evento(4, 'ACÓRDÃO', texto='Dou provimento.')
            respostas.append(peca('acordao', [(d3, 'aprecia')], resultado, trecho='Dou provimento.'))
        respostas.append(residuo('sem_vinculo'))  # a decisão (antes dela só a inicial) vai ao resíduo
        return self.gerar(*respostas)[0]

    def test_recurso_provido_reforma(self):
        e = self.recurso_e_julgamento('provido')
        self.assertEqual(self.status(e), {DECISAO: Situacao.REFORMADA, 'd4': Situacao.VIGENTE})
        s = StatusDecisao.objects.get(execucao=e, documento__id_documento=DECISAO)
        self.assertEqual((s.recurso.id_documento, s.alterada_por.id_documento, s.origem, s.evento),
                         ('d3', 'd4', 'recurso', 4))

    def test_parcialmente_provido(self):
        e = self.recurso_e_julgamento('parcialmente_provido')
        self.assertEqual(self.status(e)[DECISAO], Situacao.PARCIALMENTE_REFORMADA)

    def test_nao_provido_mantem(self):
        e = self.recurso_e_julgamento('nao_provido')
        self.assertEqual(self.status(e)[DECISAO], Situacao.MANTIDA)

    def test_recurso_sem_julgamento_fica_pendente(self):
        e = self.recurso_e_julgamento(None)
        vigencia.aplicar(e)
        s = StatusDecisao.objects.get(execucao=e, documento__id_documento=DECISAO)
        self.assertEqual((s.situacao, s.recurso.id_documento, s.alterada_por), (Situacao.RECURSO_PENDENTE, 'd3', None))

    def test_decisao_nao_ingerida_tambem_tem_vigencia(self):
        """Sem extração, o tipo vem da natureza pela tabela de tipos decisórios."""
        e, _ = self.gerar()
        self.assertEqual(self.status(e), {DECISAO: Situacao.VIGENTE})


class ResultadoDaReferencia(BaseVinculo):
    """Cada referência leva o resultado do seu comando (sintese/docs/0049)."""

    def mapa(self, *referencias):
        return resposta({
            'tipo_de_ato': 'decisao', 'autor': 'juizo', 'resumo': 'Resumo.', 'resultado': 'homologado', 'fatos': [],
            'itens': [], 'incertezas': [],
            'referencias': [{'documento': f'doc:{d}', 'relacao': relacao, 'resultado': resultado,
                             'trecho': {'pagina': 1, 'texto': TEXTO_PETICAO}} for d, relacao, resultado in referencias]})

    def test_decisao_com_dois_comandos(self):
        """A 141.1 do 5000976-87.2013.8.27.2733: homologa o cálculo do evento 129 e, quanto ao pedido do evento 133, só
        intima o MP e a defesa. O "aprecia" sem decisão vira "menciona"; o homologado fica só com o cálculo."""
        self.evento(3, 'DECISÃO', texto=TEXTO_PETICAO)
        e, _ = self.gerar(self.mapa((DECISAO, 'aprecia', 'homologado'), (INICIAL, 'aprecia', 'nao_se_aplica')))
        lista = list(Vinculo.objects.filter(execucao=e).select_related('origem', 'destino'))
        self.assertEqual({v.destino.id_documento: (v.relacao, v.resultado) for v in lista},
                         {DECISAO: ('aprecia', 'homologado'), INICIAL: ('menciona', 'nao_se_aplica')})
        pecas = vinculos.Pecas(e)
        self.assertEqual({v.destino.id_documento: pecas.resultado_do_vinculo(v) for v in lista},
                         {DECISAO: 'homologado', INICIAL: ''})

    def test_sem_o_resultado_da_referencia_vale_o_da_peca(self):
        """Vínculo de outra camada ou de extração anterior à 0049: o resultado da peça inteira, como antes."""
        self.evento(3, 'DECISÃO', texto=TEXTO_PETICAO)
        e, _ = self.gerar(self.mapa((DECISAO, 'aprecia', 'homologado')))
        pecas = vinculos.Pecas(e)
        origem = e.documentos.get(id_documento='d3')
        self.assertEqual(pecas.resultado_do_vinculo(Vinculo(origem=origem, resultado='')), 'homologado')
        self.assertEqual(vinculos.relacao_da_referencia({'relacao': 'aprecia'}), 'aprecia')

    def test_indeterminado_na_referencia_vale_o_da_peca(self):
        """A leitura não soube dizer o resultado sobre o documento: vale o da peça inteira (sintese/docs/0052)."""
        self.evento(3, 'DECISÃO', texto=TEXTO_PETICAO)
        e, _ = self.gerar(self.mapa((DECISAO, 'aprecia', 'homologado')))
        pecas = vinculos.Pecas(e)
        origem = e.documentos.get(id_documento='d3')
        self.assertEqual(pecas.resultado_do_vinculo(Vinculo(origem=origem, resultado='indeterminado')), 'homologado')
        self.assertEqual(pecas.resultado_do_vinculo(Vinculo(origem=origem, resultado='nao_se_aplica')), '')

    def test_referencia_repetida_vale_a_que_decide(self):
        """Vista sobre o cálculo e, adiante, a homologação dele: o vínculo fica com a homologação (0052)."""
        self.evento(3, 'DECISÃO', texto=TEXTO_PETICAO)
        e, _ = self.gerar(self.mapa((DECISAO, 'menciona', 'nao_se_aplica'), (DECISAO, 'aprecia', 'homologado')))
        v = Vinculo.objects.get(execucao=e, destino__id_documento=DECISAO)
        self.assertEqual((v.relacao, v.resultado), ('aprecia', 'homologado'))
