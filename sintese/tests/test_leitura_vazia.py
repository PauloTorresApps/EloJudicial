"""Leitura vazia do MAP (sintese/docs/0056), com o cliente do OpenRouter simulado: nada sai da máquina."""
from sintese import execucao as fluxo
from sintese import leitura_vazia, llm
from sintese.esquemas import VERSAO_EXTRACAO_PECA
from sintese.models import Extracao, MapeamentoUnidade
from sintese.tests.test_fonte import DECISAO
from sintese.tests.test_llm import resposta
from sintese.tests.test_mapeamento import BaseMap, extracao

Situacao = MapeamentoUnidade.Situacao
PAGINA = 'Requer a progressao de regime, pois cumpriu o tempo exigido. ' * 30  # ~1 800 caracteres
CURTA = 'Certifico que o reu foi intimado pessoalmente nesta data, conforme o mandado.'


def vazia(resumo=''):
    dados = extracao(tipo='peticao')
    dados.update(resumo=resumo, fatos=[], itens=[])
    return dados


class Conferencia(BaseMap):
    def mapeamento(self, e):
        return MapeamentoUnidade.objects.get(execucao=e)

    def test_peca_longa_lida_vazia_e_lida_de_novo(self):
        self.com_paginas(DECISAO, PAGINA, PAGINA)
        e, simulado = self.gerar(resposta(vazia()), resposta(extracao(trecho='Requer a progressao de regime')))
        self.assertEqual(simulado.call_count, 2)
        pedido = self.corpo(simulado, 1)['messages'][-1]['content']
        self.assertIn('a leitura veio sem o resumo e sem os fatos e os itens, mas a peça tem 2 página(s)', pedido)
        m = self.mapeamento(e)
        self.assertEqual((m.situacao, m.extracao.resultado['incertezas']), (Situacao.EXTRAIDA, []))

    def test_se_o_modelo_insiste_fica_com_a_ressalva(self):
        self.com_paginas(DECISAO, PAGINA, PAGINA)
        e, simulado = self.gerar(resposta(vazia('Pede algo.')), resposta(vazia('Pede algo.')))
        self.assertEqual(simulado.call_count, 2)
        m = self.mapeamento(e)
        self.assertEqual(m.situacao, Situacao.EXTRAIDA)
        self.assertEqual(m.extracao.resultado['incertezas'],
                         ['Lida de novo a pedido da conferência: o texto não traz os fatos e os itens.'])

    def test_resumo_vazio_numa_pagina_curta_e_lido_de_novo(self):
        self.com_paginas(DECISAO, CURTA)
        e, simulado = self.gerar(resposta(vazia()), resposta(vazia('Certidão de intimação.')))
        self.assertEqual(simulado.call_count, 2)
        self.assertIn('a leitura veio sem o resumo,', self.corpo(simulado, 1)['messages'][-1]['content'])
        self.assertEqual(self.mapeamento(e).extracao.resultado['incertezas'], [])  # uma página: sem fatos vale

    def test_pagina_curta_sem_fatos_nem_itens_passa(self):
        self.com_paginas(DECISAO, CURTA)
        e, simulado = self.gerar(resposta(vazia('Certidão de intimação.')))
        self.assertEqual((simulado.call_count, self.mapeamento(e).situacao), (1, Situacao.EXTRAIDA))


class Cache(BaseMap):
    def previa(self, *paginas):
        self.com_paginas(DECISAO, *paginas)
        return fluxo.preparar(self.execucao())

    def guardar_leitura(self, previa, dados, versao):
        Extracao.objects.create(usuario=self.ana, unidade_sha256=previa.unidades.get().sha256, versao_esquema=versao,
                                retrato_hash=llm.hash_do_retrato(previa.perfis['mapear']), resultado=dados)

    def test_leitura_da_versao_anterior_que_passa_e_reaproveitada(self):
        self.guardar_leitura(self.previa(PAGINA, PAGINA), extracao(trecho='Requer a progressao de regime'), 3)
        e, simulado = self.gerar()
        simulado.assert_not_called()
        self.assertEqual(MapeamentoUnidade.objects.get(execucao=e).situacao, Situacao.REAPROVEITADA)

    def test_leitura_vazia_da_versao_anterior_e_lida_de_novo(self):
        previa = self.previa(PAGINA, PAGINA)
        self.guardar_leitura(previa, vazia('Pede algo.'), 3)
        self.assertEqual(llm.estimar_execucao(previa).unidades, 1)  # a estimativa conta a nova leitura
        e, simulado = self.gerar(resposta(extracao(trecho='Requer a progressao de regime')))
        self.assertEqual(simulado.call_count, 1)
        m = MapeamentoUnidade.objects.get(execucao=e)
        self.assertEqual((m.situacao, m.extracao.versao_esquema), (Situacao.EXTRAIDA, VERSAO_EXTRACAO_PECA))

    def test_leitura_vazia_confirmada_e_reaproveitada(self):
        dados = vazia('Pede algo.')
        dados['incertezas'] = [leitura_vazia.ressalva(['os fatos e os itens'])]
        self.guardar_leitura(self.previa(PAGINA, PAGINA), dados, 3)
        _, simulado = self.gerar()
        simulado.assert_not_called()
