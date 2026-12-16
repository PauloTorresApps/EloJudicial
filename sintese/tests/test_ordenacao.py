"""Ordem dos documentos de cada evento antes da indexação (sintese/docs/0048), com o cliente do OpenRouter simulado."""
from types import SimpleNamespace
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase

from judicial.models import DocumentoProcesso, Movimento
from sintese import execucao as fluxo
from sintese import llm, ordem, tasks
from sintese.models import Alerta, Execucao, OrdemDoEvento, Vinculo
from sintese.tests.test_llm import resposta
from sintese.tests.test_vinculos import BaseVinculo, peca, residuo

Estado, Situacao = Execucao.Estado, OrdemDoEvento.Situacao
DECISAO_FLAGRANTE = 'Homologo o auto de prisão em flagrante. Pedro Afonso, 21 de agosto de 2012.'
AUTO_FLAGRANTE = 'Auto de prisão em flagrante lavrado em 18.08.2012, às doze horas.'


def ordem_lida(*ids):
    return resposta({'documentos': [{'documento': f'doc:{i}', 'data_do_ato': None, 'motivo': 'Pela data.'} for i in ids],
                     'justificativa': 'Pela data dos atos.'})


class BaseOrdem(BaseVinculo):
    encadear = False  # para em MAPEADA; o teste da vinculação liga de volta

    def evento_com(self, numero, *documentos):
        """O evento `numero` com os documentos [(id, descrição, texto)], numerados DOC1, DOC2... na ordem dada."""
        self.evento(numero)
        for i, (id_documento, descricao, texto) in enumerate(documentos, start=1):
            DocumentoProcesso.objects.create(processo=self.processo, id_documento=id_documento, id_movimento=str(numero),
                                             rotulo=f'DOC{i}', descricao=descricao, nivel_sigilo=0)
            self.com_paginas(id_documento, texto)

    def flagrante(self):
        """A decisão que homologa o flagrante numerada antes do auto (3.1 e 3.2), como na migração de autos físicos."""
        self.evento_com(3, ('dec', 'DECISÃO', DECISAO_FLAGRANTE), ('apf', 'AUTO DE PRISÃO EM FLAGRANTE', AUTO_FLAGRANTE))

    def aprovar(self, *respostas):
        simulado = self.simular(*respostas)
        e = fluxo.preparar(self.execucao())
        with self.captureOnCommitCallbacks(execute=True):
            tasks.aprovar(e, self.ana)
        e.refresh_from_db()
        return e, simulado

    def posicoes(self, e):
        return list(e.documentos.filter(evento=3).order_by('chave_ordem').values_list('id_documento', flat=True))


class Ordenacao(BaseOrdem):
    def test_modelo_ordena_o_evento_e_a_indexacao_segue_a_ordem(self):
        self.flagrante()
        mapa = peca(tipo='decisao', trecho='flagrante')
        e, simulado = self.aprovar(ordem_lida('apf', 'dec'), mapa, mapa)
        self.assertEqual(e.estado, Estado.MAPEADA)
        self.assertEqual(self.posicoes(e), ['apf', 'dec'])
        self.assertEqual([d.numero_exibido for d in e.documentos.filter(evento=3).order_by('chave_ordem')],
                         ['3.2', '3.1'])  # a numeração do tribunal não muda
        self.assertLess(e.indice.index('[doc:apf]'), e.indice.index('[doc:dec]'))
        self.assertEqual(list(e.transicoes.values_list('de', 'para')),
                         [(Estado.PREPARANDO, Estado.PREPARADA), (Estado.PREPARADA, Estado.ORDENANDO),
                          (Estado.ORDENANDO, Estado.MAPEANDO), (Estado.MAPEANDO, Estado.MAPEADA)])
        self.assertEqual(e.transicoes.get(para=Estado.ORDENANDO).autor, self.ana)
        o = OrdemDoEvento.objects.get(execucao=e)
        self.assertEqual((o.evento, o.situacao, o.ids, o.geracao.origem), (3, Situacao.ORDENADA, ['apf', 'dec'],
                                                                           f'sintese:{e.pk}:ordenar'))
        alerta = e.alertas.get(regra='ordem_do_evento')
        self.assertEqual((alerta.nivel, alerta.documentos), (Alerta.Nivel.INFO, ['apf', 'dec']))
        self.assertIn('3.2, 3.1', alerta.mensagem)
        indice, bloco = [m['content'] for m in self.corpo(simulado, 0)['messages'][-2:]]
        self.assertTrue(indice.startswith('ÍNDICE DO PROCESSO'))
        self.assertLess(indice.index('[doc:dec]'), indice.index('[doc:apf]'))  # o modelo recebe a ordem do tribunal
        self.assertTrue(bloco.startswith('EVENTO 3 — '))
        self.assertIn(f'=== DOCUMENTO [doc:apf] evento 3.2 — DOC2 — AUTO DE PRISÃO EM FLAGRANTE; 1 página(s)\n'
                      f'[página 1]\n{AUTO_FLAGRANTE}', bloco)
        indice_do_map = self.corpo(simulado, 1)['messages'][-2]['content']
        self.assertLess(indice_do_map.index('[doc:apf]'), indice_do_map.index('[doc:dec]'))
        self.assertNotEqual(e.indice_sha256, fluxo.indice.hash_do_indice(e.indice))  # o hash é o da preparação

    def test_mesma_ordem_nao_muda_nada(self):
        self.flagrante()
        mapa = peca(tipo='decisao', trecho='flagrante')
        e, _ = self.aprovar(ordem_lida('dec', 'apf'), mapa, mapa)
        self.assertEqual(self.posicoes(e), ['dec', 'apf'])
        self.assertFalse(e.alertas.filter(regra='ordem_do_evento').exists())
        self.assertEqual(e.indice_sha256, fluxo.indice.hash_do_indice(e.indice))

    def test_mesma_ordem_e_reaproveitada_sem_nova_chamada(self):
        self.flagrante()
        mapa = peca(tipo='decisao', trecho='flagrante')
        self.aprovar(ordem_lida('apf', 'dec'), mapa, mapa)
        e, simulado = self.aprovar()  # a ordem e as análises vêm do cache
        simulado.assert_not_called()
        self.assertEqual(OrdemDoEvento.objects.get(execucao=e).situacao, Situacao.REAPROVEITADA)
        self.assertEqual(self.posicoes(e), ['apf', 'dec'])

    def test_resposta_invalida_deixa_a_ordem_do_tribunal_e_segue(self):
        self.flagrante()
        invalida = ordem_lida('apf')  # falta um documento
        mapa = peca(tipo='decisao', trecho='flagrante')
        tentativas = 1 + settings.SINTESE['LLM']['NOVAS_TENTATIVAS_DE_ESQUEMA']
        e, _ = self.aprovar(*[invalida] * tentativas, mapa, mapa)
        self.assertEqual(e.estado, Estado.MAPEADA)
        self.assertEqual(self.posicoes(e), ['dec', 'apf'])
        o = OrdemDoEvento.objects.get(execucao=e)
        self.assertEqual(o.situacao, Situacao.FALHOU)
        self.assertIn('faltam: doc:dec', o.motivo)
        self.assertEqual(e.alertas.get(regra='ordem_do_evento_nao_avaliada').nivel, Alerta.Nivel.AVISO)

    def test_sem_evento_com_varios_documentos_vai_direto_ao_map(self):
        self.dois_documentos()
        e, _ = self.aprovar(peca(trecho='liberdade do acusado'), peca(trecho='pedido de liberdade'))
        self.assertEqual(e.transicoes.get(de=Estado.PREPARADA).para, Estado.MAPEANDO)
        self.assertEqual(e.transicoes.get(para=Estado.MAPEANDO).autor, self.ana)
        self.assertFalse(e.ordens.exists())

    def test_execucao_sem_o_perfil_nao_ordena(self):
        """Replay de uma execução anterior à 0048: o retrato dos perfis não tem o de ordenar."""
        self.flagrante()
        simulado = self.simular(peca(tipo='decisao', trecho='flagrante'), peca(tipo='decisao', trecho='flagrante'))
        e = self.execucao()
        Execucao.objects.filter(pk=e.pk).update(perfis={k: v for k, v in e.perfis.items() if k != 'ordenar'})
        e = fluxo.preparar(Execucao.objects.get(pk=e.pk))
        with self.captureOnCommitCallbacks(execute=True):
            tasks.aprovar(e, self.ana)
        e.refresh_from_db()
        self.assertEqual((e.estado, simulado.call_count, self.posicoes(e)), (Estado.MAPEADA, 2, ['dec', 'apf']))

    def test_estimativa_inclui_a_ordem_e_o_cache(self):
        self.flagrante()
        e = fluxo.preparar(self.execucao())
        estimativa = llm.estimar_execucao(e)
        self.assertEqual((estimativa.eventos, estimativa.eventos_no_cache), (1, 0))
        self.assertGreater(estimativa.ordenar, 0)
        self.assertEqual(estimativa.total, estimativa.ordenar + estimativa.mapear + estimativa.vincular
                         + estimativa.consolidar)
        fluxo.descartar_preparada(e, 'teste')
        mapa = peca(tipo='decisao', trecho='flagrante')
        self.aprovar(ordem_lida('apf', 'dec'), mapa, mapa)
        estimativa = llm.estimar_execucao(fluxo.preparar(self.execucao()))
        self.assertEqual((estimativa.eventos, estimativa.eventos_no_cache, estimativa.ordenar), (0, 1, 0))

    def test_descricao_do_evento_sigiloso_nao_vai_ao_modelo(self):
        """Como no índice: evento acima do teto vai como "evento sigiloso", mesmo com documentos públicos."""
        self.flagrante()
        Movimento.objects.filter(processo=self.processo, id_movimento='3').update(descricao='Segredo do evento',
                                                                                 nivel_sigilo=5)
        mapa = peca(tipo='decisao', trecho='flagrante')
        e, simulado = self.aprovar(ordem_lida('apf', 'dec'), mapa, mapa)
        bloco = self.corpo(simulado, 0)['messages'][-1]['content']
        self.assertTrue(bloco.startswith('EVENTO 3 — evento sigiloso. '))
        self.assertNotIn('Segredo do evento', bloco)

    def test_anexo_fica_depois_da_peca_que_o_juntou(self):
        """O contrato antigo anexado à petição não passa à frente dela (sintese/docs/0051)."""
        self.evento_com(3, ('pet', 'PETIÇÃO', 'Petição de 2015, juntando o contrato.'),
                        ('ctr', 'CONTRATO', 'Contrato firmado em 2010.'))
        DocumentoProcesso.objects.filter(processo=self.processo, id_documento='ctr').update(
            principal=DocumentoProcesso.objects.get(processo=self.processo, id_documento='pet'))
        e, _ = self.aprovar(ordem_lida('ctr', 'pet'), peca(trecho='Petição'), peca(trecho='Contrato'))
        self.assertEqual((e.estado, self.posicoes(e)), (Estado.MAPEADA, ['pet', 'ctr']))
        self.assertFalse(e.alertas.filter(regra='ordem_do_evento').exists())

    def test_indice_sem_as_linhas_nao_troca_as_posicoes(self):
        """Posição e índice nunca divergem: sem as linhas no índice, o evento fica na ordem do tribunal, com aviso."""
        self.flagrante()
        mapa = peca(tipo='decisao', trecho='flagrante')
        with mock.patch.object(ordem, 'reordenar_indice', lambda texto, grupos: (texto, set())):
            e, _ = self.aprovar(ordem_lida('apf', 'dec'), mapa, mapa)
        self.assertEqual((e.estado, self.posicoes(e)), (Estado.MAPEADA, ['dec', 'apf']))
        self.assertFalse(e.alertas.filter(regra='ordem_do_evento').exists())
        self.assertIn('não foram achadas no índice', e.alertas.get(regra='ordem_do_evento_nao_avaliada').mensagem)

    def test_erro_na_reindexacao_nao_derruba_a_execucao(self):
        self.flagrante()
        mapa = peca(tipo='decisao', trecho='flagrante')
        with mock.patch.object(ordem, 'aplicar_ordens', side_effect=RuntimeError('falha')):
            e, _ = self.aprovar(ordem_lida('apf', 'dec'), mapa, mapa)
        self.assertEqual((e.estado, self.posicoes(e)), (Estado.MAPEADA, ['dec', 'apf']))
        self.assertEqual(OrdemDoEvento.objects.get(execucao=e).situacao, Situacao.ORDENADA)
        self.assertIn('Erro interno', e.alertas.get(regra='ordem_do_evento_nao_avaliada').mensagem)

    def test_erro_ao_gravar_a_ordem_registra_a_falha_e_segue(self):
        self.flagrante()
        mapa = peca(tipo='decisao', trecho='flagrante')
        original = fluxo.registrar_ordem
        chamadas = []

        def registrar(execucao_id, evento, desfecho):
            chamadas.append(desfecho.situacao)
            if len(chamadas) == 1:
                raise RuntimeError('falha')
            return original(execucao_id, evento, desfecho)

        with mock.patch.object(fluxo, 'registrar_ordem', registrar):
            e, _ = self.aprovar(ordem_lida('apf', 'dec'), mapa, mapa)
        self.assertEqual(chamadas, [Situacao.ORDENADA, Situacao.FALHOU])
        self.assertEqual((e.estado, self.posicoes(e)), (Estado.MAPEADA, ['dec', 'apf']))
        self.assertIn('gravar a ordem', OrdemDoEvento.objects.get(execucao=e).motivo)


class Vinculacao(BaseOrdem):
    encadear = True

    def test_decisao_se_liga_ao_auto_que_ficou_antes_dela(self):
        """O caso do 5000976-87.2013.8.27.2733: a decisão 1.7 homologa o flagrante 1.8, numerado depois dela."""
        self.flagrante()
        decisao = peca(tipo='decisao', autor='juizo', trecho='flagrante', referencias=[('apf', 'aprecia')],
                       resultado='homologado')
        auto = peca(tipo='peca_de_investigacao_ou_administrativa', autor='orgao_publico', trecho='flagrante')
        e, _ = self.aprovar(ordem_lida('apf', 'dec'), decisao, auto, *[residuo('sem_vinculo')] * 3)
        self.assertIn(('dec', 'apf', 'aprecia', Vinculo.Camada.EXTRACAO), self.vinculos(e))


class ReordenarIndice(SimpleTestCase):
    def test_troca_so_as_linhas_do_grupo_pela_primeira_marca(self):
        texto = '\n'.join(['Evento 1 — x', '  1.1 [doc:a] A (texto disponível)',
                           '  1.2 [doc:b] B (texto disponível, anexo de [doc:a])', '  1.3 [doc:c] C (não ingerido)',
                           'Evento 2 — y', '  2.1 [doc:d] D (texto disponível)'])
        grupo = [SimpleNamespace(id_documento=i) for i in ('b', 'a')]
        novo, aplicados = ordem.reordenar_indice(texto, {1: grupo})
        self.assertEqual(novo.split('\n'),
                         ['Evento 1 — x', '  1.2 [doc:b] B (texto disponível, anexo de [doc:a])',
                          '  1.1 [doc:a] A (texto disponível)', '  1.3 [doc:c] C (não ingerido)',
                          'Evento 2 — y', '  2.1 [doc:d] D (texto disponível)'])
        self.assertEqual(aplicados, {1})
        faltando = [SimpleNamespace(id_documento=i) for i in ('d', 'x')]
        self.assertEqual(ordem.reordenar_indice(texto, {2: faltando}), (texto, set()))

    def test_anexo_fica_logo_depois_do_principal(self):
        def doc(i, principal=''):
            return SimpleNamespace(id_documento=i, id_principal=principal)
        peticao, contrato, procuracao, outra = doc('p'), doc('c', 'p'), doc('r', 'p'), doc('o')
        self.assertEqual([d.id_documento for d in ordem.anexos_depois_do_principal([contrato, outra, peticao, procuracao])],
                         ['o', 'p', 'c', 'r'])
        sem_principal = doc('s', 'z')
        self.assertEqual(ordem.anexos_depois_do_principal([sem_principal, peticao]), [sem_principal, peticao])

    def test_trecho_do_documento_longo(self):
        curto = 'x' * ordem.CARACTERES_INTEGRAIS
        self.assertEqual(ordem._trecho(curto), curto)
        longo = 'a' * ordem.CARACTERES_DO_COMECO + 'b' * 10_000 + 'c' * ordem.CARACTERES_DO_FIM
        self.assertEqual(ordem._trecho(longo), 'a' * ordem.CARACTERES_DO_COMECO + ordem.OMISSAO
                         + 'c' * ordem.CARACTERES_DO_FIM)
