"""Acompanhamento visual da execução (sintese/progresso.py; sintese/docs/0009)."""
from django.core.cache import cache

from sintese import execucao as fluxo
from sintese import progresso
from sintese.models import Execucao, ResiduoVinculo
from sintese.tests.test_fonte import DECISAO, INICIAL
from sintese.tests.test_llm import resposta
from sintese.tests.test_mapeamento import PETICAO, TEXTO_DECISAO, BaseMap

Estado = Execucao.Estado
FORA = resposta('não é JSON')  # resposta fora do esquema


def por_chave(e):
    return {etapa.chave: etapa for etapa in progresso.etapas(e)}


class Etapas(BaseMap):
    def setUp(self):
        super().setUp()
        cache.clear()

    def mapeando(self):
        """Execução em MAPEANDO com as tarefas ainda na fila (nenhuma rodou)."""
        self.dois_documentos()
        e = fluxo.preparar(self.execucao())
        fluxo.iniciar_mapeamento(e)
        e.refresh_from_db()
        return e

    def test_peca_em_processamento_tem_o_spinner_e_as_outras_ficam_na_fila(self):
        e = self.mapeando()
        inicial = e.unidades.get(documento__id_documento=INICIAL)
        with progresso.processando('unidade', inicial.pk, prazo=60):
            etapas = por_chave(e)
        self.assertEqual([etapas[c].situacao for c in ('preparar', 'mapear', 'vincular')],
                         [progresso.CONCLUIDA, progresso.EM_CURSO, progresso.PENDENTE])
        self.assertTrue(etapas['mapear'].aberta)
        self.assertEqual([i.situacao for i in etapas['mapear'].itens], [progresso.PROCESSANDO, progresso.FILA])
        self.assertEqual(etapas['mapear'].resumo, '0 de 2 peças')
        self.assertEqual(etapas['vincular'].itens, [])
        # A marca some com o fim do bloco.
        self.assertEqual([i.situacao for i in por_chave(e)['mapear'].itens], [progresso.FILA, progresso.FILA])

    def test_marca_some_mesmo_com_erro(self):
        with self.assertRaises(ValueError), progresso.processando('unidade', 1, prazo=60):
            raise ValueError
        self.assertEqual(progresso._em_processamento('unidade', [1]), set())

    def test_concluidas_com_check_e_falha_com_o_motivo(self):
        self.dois_documentos()
        e, _ = self.gerar(PETICAO, *[FORA] * 3)
        mapear = por_chave(e)['mapear']
        self.assertEqual(mapear.situacao, progresso.CONCLUIDA)
        self.assertEqual([i.situacao for i in mapear.itens], [progresso.OK, progresso.ERRO])
        self.assertTrue(mapear.itens[1].observacoes)
        self.assertEqual([(t.situacao, t.quantos) for t in mapear.totais], [(progresso.OK, 1), (progresso.ERRO, 1)])
        self.assertEqual(mapear.resumo, '2 de 2 peças')
        self.assertIn('evento', mapear.itens[0].detalhe)

    def test_falha_da_execucao_marca_a_etapa_em_que_parou(self):
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        e, _ = self.gerar(*[FORA] * 3)
        self.assertEqual(e.estado, Estado.FALHOU)
        etapas = por_chave(e)
        self.assertEqual([etapas[c].situacao for c in ('preparar', 'mapear', 'vincular', 'revisar')],
                         [progresso.CONCLUIDA, progresso.FALHOU, progresso.PENDENTE, progresso.PENDENTE])
        self.assertEqual([i.situacao for i in etapas['mapear'].itens], [progresso.ERRO])

    def test_preparada_espera_a_aprovacao(self):
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        e = fluxo.preparar(self.execucao())
        etapas = por_chave(e)
        self.assertEqual(etapas['mapear'].situacao, progresso.AGUARDANDO)
        self.assertEqual(etapas['mapear'].itens, [])

    def test_todo_estado_e_todo_desfecho_da_ligacao_tem_lugar_na_tela(self):
        sem_posicao = set(Estado.values) - set(progresso.POSICAO) - {Estado.FALHOU, Estado.DESCARTADA}
        self.assertEqual(sem_posicao, set())
        self.assertEqual(set(ResiduoVinculo.Situacao.values), set(progresso.RESIDUO))
        situacoes = {progresso.FILA, progresso.PROCESSANDO, progresso.OK, progresso.ALERTA, progresso.ERRO,
                     progresso.IGNORADO, progresso.CONCLUIDA, progresso.EM_CURSO, progresso.AGUARDANDO,
                     progresso.PENDENTE, progresso.FALHOU, progresso.INTERROMPIDA}
        self.assertEqual(situacoes, set(progresso.APARENCIA))
