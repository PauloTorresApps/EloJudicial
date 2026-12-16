"""Junção das extrações de um documento em faixas de páginas (sintese/docs/0013)."""
from django.test import SimpleTestCase

from sintese import juncao
from sintese.juncao import Faixa
from sintese.models import Alerta
from sintese.tests.test_fonte import DECISAO
from sintese.tests.test_llm import resposta
from sintese.tests.test_mapeamento import BaseMap, extracao
from sintese.tests.test_unidades import limites
from sintese.vinculos import Pecas


def item(descricao, trecho, pagina, tipo='pedido', prazo=None):
    return {'tipo': tipo, 'descricao': descricao, 'destinatario': None, 'prazo_dias': prazo,
            'trecho': {'pagina': pagina, 'texto': trecho}}


def faixa(inicio, fim, resultado='nao_se_aplica', itens=(), referencias=(), tipo='sentenca', resumo='Resumo.',
          incertezas=()):
    return Faixa({'tipo_de_ato': tipo, 'autor': 'juizo', 'resumo': resumo, 'resultado': resultado, 'fatos': [],
                  'itens': list(itens), 'incertezas': list(incertezas),
                  'referencias': [{'documento': d, 'relacao': r, 'resultado': 'nao_se_aplica',
                                   'trecho': {'pagina': inicio, 'texto': 'x'}}
                                  for d, r in referencias]}, inicio, fim)


class Resultado(SimpleTestCase):
    def test_uma_faixa_passa_sem_mudanca(self):
        f = faixa(1, 3, resultado='procedente')
        junta = juncao.juntar([f])
        self.assertEqual({k: junta[k] for k in f.extracao}, f.extracao)
        self.assertEqual((junta['trechos'], junta['divergencia'], junta['resumos']), (1, '', [('', 'Resumo.')]))

    def test_vale_a_ultima_faixa_que_decide(self):
        junta = juncao.juntar([faixa(1, 10), faixa(10, 19, resultado='procedente'), faixa(19, 20)])
        self.assertEqual((junta['resultado'], junta['divergencia']), ('procedente', ''))  # a última é só a assinatura

    def test_faixas_que_concordam_nao_divergem(self):
        junta = juncao.juntar([faixa(1, 10, resultado='provido'), faixa(10, 20, resultado='provido')])
        self.assertEqual((junta['resultado'], junta['divergencia']), ('provido', ''))

    def test_resultados_diferentes_vale_o_ultimo_com_divergencia(self):
        junta = juncao.juntar([faixa(1, 10, resultado='procedente'), faixa(10, 20, resultado='parcialmente_procedente')])
        self.assertEqual(junta['resultado'], 'parcialmente_procedente')
        self.assertIn('trecho 1, p. 1–10: procedente; trecho 2, p. 10–20: parcialmente procedente', junta['divergencia'])

    def test_ultima_indeterminada_depois_de_outra_que_decidiu_fica_indeterminado(self):
        junta = juncao.juntar([faixa(1, 10, resultado='procedente'), faixa(10, 20, resultado='indeterminado')])
        self.assertEqual(junta['resultado'], 'indeterminado')
        self.assertIn('trecho 1, p. 1–10 registra procedente', junta['divergencia'])

    def test_nenhuma_decide(self):
        junta = juncao.juntar([faixa(1, 10), faixa(10, 20, resultado='indeterminado')])
        self.assertEqual((junta['resultado'], junta['divergencia']), ('indeterminado', ''))


class Itens(SimpleTestCase):
    def test_mesmo_trecho_literal_conta_uma_vez(self):
        a = item('Pedido de liberdade.', 'requer a liberdade do acusado', 10)
        b = item('O réu pede para ser solto.', 'Requer a liberdade  do acusado.', 10)
        junta = juncao.juntar([faixa(1, 10, itens=[a]), faixa(10, 20, itens=[b])])
        self.assertEqual(junta['itens'], [a])

    def test_descricao_parecida_na_pagina_repetida_conta_uma_vez_e_completa_o_prazo(self):
        a = item('Intimação da defesa para alegações finais', 'intime-se a defesa', 10, tipo='determinacao')
        b = item('Intimação da defesa para as alegações finais', 'para alegações finais em 5 dias', 10,
                 tipo='determinacao', prazo=5)
        [junto] = juncao.juntar([faixa(1, 10, itens=[a]), faixa(10, 20, itens=[b])])['itens']
        self.assertEqual((junto['descricao'], junto['prazo_dias']), (a['descricao'], 5))

    def test_descricao_parecida_fora_da_pagina_repetida_fica(self):
        a = item('Intimação da defesa para alegações finais', 'intime-se a defesa', 3, tipo='determinacao')
        b = item('Intimação da defesa para alegações finais', 'intime-se novamente a defesa', 15, tipo='determinacao')
        self.assertEqual(len(juncao.juntar([faixa(1, 10, itens=[a]), faixa(10, 20, itens=[b])])['itens']), 2)

    def test_tipos_diferentes_nao_se_juntam(self):
        a = item('Liberdade.', 'requer a liberdade do acusado', 10)
        b = item('Liberdade.', 'requer a liberdade do acusado', 10, tipo='determinacao')
        self.assertEqual(len(juncao.juntar([faixa(1, 10, itens=[a]), faixa(10, 20, itens=[b])])['itens']), 2)


class Demais(SimpleTestCase):
    def test_referencias_incertezas_tipo_e_resumos(self):
        junta = juncao.juntar([
            faixa(1, 10, tipo='outro', referencias=[('doc:1', 'aprecia')], resumo='Relatório.', incertezas=['a']),
            faixa(10, 20, referencias=[('doc:1', 'aprecia'), ('doc:2', 'menciona')], resumo='Dispositivo.',
                  incertezas=['a', 'b']),
        ])
        self.assertEqual([(r['documento'], r['relacao']) for r in junta['referencias']],
                         [('doc:1', 'aprecia'), ('doc:2', 'menciona')])
        self.assertEqual((junta['tipo_de_ato'], junta['incertezas'], junta['trechos']), ('sentenca', ['a', 'b'], 2))
        self.assertEqual(junta['resumo'], '(trecho 1, p. 1–10) Relatório. (trecho 2, p. 10–20) Dispositivo.')

    def test_referencia_repetida_fica_com_a_faixa_que_decide(self):
        """Faixa 1 dá vista sobre o cálculo; a 2 o homologa: a junção guarda a homologação (sintese/docs/0052)."""
        vista, homologa = faixa(1, 10, referencias=[('doc:1', 'aprecia')]), faixa(10, 20, referencias=[('doc:1', 'aprecia')])
        homologa.extracao['referencias'][0]['resultado'] = 'homologado'
        self.assertEqual([r['resultado'] for r in juncao.juntar([vista, homologa])['referencias']], ['homologado'])
        self.assertEqual([r['resultado'] for r in juncao.juntar([homologa, vista])['referencias']], ['homologado'])

    def test_paginas_repetidas(self):
        self.assertEqual(juncao.paginas_repetidas([faixa(1, 2), faixa(2, 3), faixa(3, 4)]), {2, 3})


# Três páginas de 20 tokens cada; com MAX_TOKENS=40, a decisão vira duas faixas: páginas 1–2 e 2–3.
PAGINAS = ['Relatório. A defesa requer a liberdade do acusado.'.ljust(60, '.'),
           'Intime-se a defesa para alegações finais.'.ljust(60, '.'),
           'Ante o exposto, decido.'.ljust(60, '.')]


def analise(resultado, trecho, pagina):
    """A resposta do MAP para uma faixa: um fato no `trecho` e a intimação da página 2, a repetida."""
    dados = {**extracao(trecho=trecho, pagina=pagina), 'resultado': resultado,
             'itens': [item('Intimação da defesa', 'Intime-se a defesa', 2, tipo='determinacao')]}
    return resposta(dados)


@limites(MAX_TOKENS=40, SOBREPOSICAO_PAGINAS=1)
class NaExecucao(BaseMap):
    def mapear(self, primeira, segunda):
        self.com_paginas(DECISAO, *PAGINAS)
        e, _ = self.gerar(analise(primeira, 'requer a liberdade do acusado', 1), analise(segunda, 'Ante o exposto', 3))
        self.assertEqual(e.unidades.count(), 2)
        return e

    def test_item_da_pagina_repetida_conta_uma_vez_e_resultado_indeterminado_vira_alerta(self):
        e = self.mapear('deferido', 'indeterminado')
        pecas = Pecas(e)
        documento = e.documentos.get(id_documento=DECISAO)
        self.assertEqual(len(pecas.extracoes[documento.pk]['itens']), 1)
        self.assertEqual(pecas.resultado(documento), '')
        alerta = e.alertas.get(regra='resultado_divergente_entre_trechos')
        self.assertEqual((alerta.nivel, alerta.documentos), (Alerta.Nivel.AVISO, [DECISAO]))
        self.assertIn('registra deferido', alerta.mensagem)

    def test_faixas_que_concordam_nao_geram_alerta(self):
        e = self.mapear('deferido', 'deferido')
        self.assertEqual(Pecas(e).resultado(e.documentos.get(id_documento=DECISAO)), 'deferido')
        self.assertFalse(e.alertas.filter(regra='resultado_divergente_entre_trechos').exists())
