"""Seleção para a ingestão de um processo baixado (judicial/docs/0021)."""
from django.test import SimpleTestCase

from judicial.mni.comum import Documento, Movimento, Processo
from judicial.selecao_documentos import documentos_da_tabela, selecao_do_baixado, tabela_do_baixado

MARCADOS = {'INIC', 'SENT', 'DEC'}
BAIXA, PROCEDENCIA, TRANSITO, EXTINCAO_DA_PENA, DESPACHO = 22, 219, 848, 1050, 11010


def processo(*eventos, situacao='BAIXADO'):
    """eventos: (número, código TPU, descrição, [tipos dos documentos])."""
    movimentos = []
    for numero, codigo, descricao, tipos in eventos:
        documentos = [Documento(id=f'd{numero}.{i}', tipo_local=t, evento=numero) for i, t in enumerate(tipos, 1)]
        movimentos.append(Movimento(data_hora=None, descricao=descricao, numero=numero, codigo_pai_nacional=codigo,
                                    documentos=documentos))
    return Processo(numero='0000001-00.2020.8.27.0001', situacao=situacao, movimentos=movimentos)


def selecionar(p):
    return selecao_do_baixado(p, documentos_da_tabela(p), MARCADOS)


ACAO_PENAL = [
    (1, 26, 'Distribuído', ['INIC', 'OUTRO']),
    (2, DESPACHO, 'Despacho', ['DEC']),
    (3, None, 'Juntada', ['PET']),
    (4, PROCEDENCIA, 'Julgado procedente', ['SENT', 'CERT']),
    (5, None, 'Juntada', ['APEL']),
    (6, TRANSITO, 'Trânsito em julgado', ['CERT']),
    (7, BAIXA, 'Baixa Definitiva', []),
]


class ProcessoBaixado(SimpleTestCase):
    def test_marca_o_comeco_e_o_fim(self):
        r = selecionar(processo(*ACAO_PENAL))
        # começo: a inicial (pelo tipo); fim: a sentença e a certidão do evento do julgamento (todos os documentos
        # dele) e, depois, só os marcados pelo tipo. O despacho do evento 2 fica de fora, mesmo marcado pelo tipo.
        self.assertEqual(r['documentos_marcados'], {'d1.1', 'd4.1', 'd4.2'})
        self.assertEqual((r['arquivos_selecionados'], r['total_arquivos']), (3, 8))
        self.assertEqual(r['baixado'], {'inicio_evento': 1, 'inicio': 1, 'desde_evento': 4, 'fim': 2, 'baixa_evento': 7})

    def test_o_fim_comeca_no_primeiro_julgamento_antes_da_baixa(self):
        eventos = ACAO_PENAL[:-1] + [(7, 237, 'Provimento', ['DEC']), (8, BAIXA, 'Baixa Definitiva', [])]
        r = selecionar(processo(*eventos))
        self.assertEqual(r['baixado']['desde_evento'], 4)  # a sentença vem junto com o acórdão que a reformou
        self.assertIn('d7.1', r['documentos_marcados'])

    def test_execucao_penal_pela_extincao_da_pena(self):
        r = selecionar(processo((1, 26, 'Distribuído', ['INIC']), (2, 1002, 'Progressão de regime', ['DEC']),
                                (3, EXTINCAO_DA_PENA, 'Extinção da pena', ['SENT']), (4, BAIXA, 'Baixa Definitiva', [])))
        self.assertEqual(r['documentos_marcados'], {'d1.1', 'd3.1'})

    def test_baixa_por_migracao_nao_encerra(self):
        eventos = ACAO_PENAL[:-1] + [(7, BAIXA, 'Baixa processual por migração ao SEEU', [])]
        self.assertEqual(selecionar(processo(*eventos)),
                         {'baixado': {'normal': 'a última baixa não é definitiva (migração, remessa ou redistribuição)'}})

    def test_vale_a_ultima_baixa(self):
        eventos = ACAO_PENAL[:-1] + [(7, BAIXA, 'Baixa processual por migração ao SEEU', []),
                                     (8, 849, 'Processo Reativado', []), (9, BAIXA, 'Baixa Definitiva', [])]
        self.assertEqual(selecionar(processo(*eventos))['baixado']['baixa_evento'], 9)

    def test_sem_julgamento_antes_da_baixa_fica_a_selecao_pelo_tipo(self):
        r = selecionar(processo((1, 26, 'Distribuído', ['INIC']), (2, BAIXA, 'Baixa Definitiva', [])))
        self.assertEqual(r, {'baixado': {'normal': 'não há julgamento antes da baixa'}})
        self.assertNotIn('documentos_marcados', r)

    def test_processo_em_andamento_nao_muda_nada(self):
        self.assertIsNone(selecionar(processo(*ACAO_PENAL, situacao='MOVIMENTO')))


class Tabela(SimpleTestCase):
    def test_julgamentos_sao_os_descendentes_de_193_na_tpu(self):
        from sintese.tabelas import ancestrais  # só no teste: o judicial não depende da síntese
        from sintese.tabelas import _arvore
        descendentes = {c for c in _arvore('movimentos') if 193 in ancestrais('movimentos', c)}
        self.assertEqual(tabela_do_baixado()['julgamentos'], descendentes)
        self.assertIn(EXTINCAO_DA_PENA, descendentes)
        self.assertIn(PROCEDENCIA, descendentes)


class SugestaoComCitados(SimpleTestCase):
    """Documentos citados por peças lidas, ainda não ingeridos (judicial/docs/0022)."""

    def test_citados_vem_marcados_e_contados_a_parte(self):
        from judicial.selecao_documentos import selecao_sugerida
        p = processo((1, 26, 'Distribuído', ['INIC']), (2, 118, 'Certidão', ['CERT']), (3, 1014, 'Regressão', ['DEC']),
                     (4, 118, 'Petição', ['PET']))
        r = selecao_sugerida(documentos_da_tabela(p), {'ids': ['d1.1', 'd3.1'], 'desde_evento': 3, 'citados': ['d2.1']})
        self.assertEqual(r['documentos_marcados'], {'d1.1', 'd2.1', 'd3.1', 'd4.1'})
        self.assertEqual(r['sugestao'], {'desde_evento': 3, 'novos': 1, 'mantidos': 2, 'citados': 1})
