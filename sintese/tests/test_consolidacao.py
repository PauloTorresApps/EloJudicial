"""Consolidação por fase e montagem (planos/sintese.md, S7), com o cliente do OpenRouter simulado."""
from django.test import SimpleTestCase

from sintese import estado
from sintese.esquemas import VERSAO_CONSOLIDACAO, DeltaFase, Efeito, ItemNovo, Mudanca
from sintese.models import EstadoFase, Execucao, NarrativaFase, StatusDecisao, VersaoSintese
from sintese.tests.test_fonte import DECISAO, INICIAL
from sintese.tests.test_llm import resposta
from sintese.tests.test_vinculos import BaseVinculo, peca, residuo

Estado = Execucao.Estado
AUDIENCIA_INSTRUCAO = 12749
TEXTO_DECISAO = 'Defiro a liberdade provisória.'
TEXTO_AUDIENCIA = 'Ouvidas as testemunhas.'


def item(chave='pedido-liberdade', situacao='pendente', documentos=(DECISAO,), categoria='pedido', polos=('PA',)):
    return {'categoria': categoria, 'chave': chave, 'descricao': 'Liberdade provisória', 'situacao': situacao,
            'envolvido': 'defesa', 'polos': list(polos), 'prazo_dias': None,
            'documentos': [f'doc:{d}' for d in documentos]}


def delta(novos=(), mudancas=(), efeitos=()):
    return resposta({'novos': list(novos), 'mudancas': list(mudancas), 'efeitos': list(efeitos), 'incertezas': []})


def efeito(decisao=DECISAO, tipo='reconsiderada', documentos=('d3',)):
    return {'decisao': f'doc:{decisao}', 'efeito': tipo, 'documentos': [f'doc:{d}' for d in documentos],
            'observacao': None}


def mudanca(chave='pedido-liberdade', situacao='deferido', documentos=('d3',)):
    return {'chave': chave, 'situacao': situacao, 'documentos': [f'doc:{d}' for d in documentos], 'observacao': None}


def narrativa(*paragrafos):
    return resposta({'paragrafos': list(paragrafos) or [f'O juízo deferiu a liberdade [doc:{DECISAO}].']})


class BaseConsolidacao(BaseVinculo):
    consolidar = True

    def uma_fase(self, *respostas_da_consolidacao):
        """Só a decisão ingerida: MAP, resíduo (a decisão não tem vínculo; a inicial vem antes) e a fase 1."""
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        return self.gerar(peca('decisao', resultado='deferido', trecho=TEXTO_DECISAO), residuo('sem_vinculo'),
                          *respostas_da_consolidacao)


class Fluxo(BaseConsolidacao):
    def test_da_fase_a_versao_da_sintese(self):
        e, simulado = self.uma_fase(delta([item(situacao='deferido')]), narrativa())
        self.assertEqual(e.estado, Estado.CONSOLIDADA)
        self.assertEqual(list(e.transicoes.values_list('para', flat=True))[-2:], [Estado.CONSOLIDANDO, Estado.CONSOLIDADA])
        ef = EstadoFase.objects.get(execucao=e)
        self.assertEqual(ef.situacao, EstadoFase.Situacao.CONSOLIDADA)
        self.assertEqual(ef.estado['itens']['pedido-liberdade']['documentos'], [DECISAO])
        self.assertEqual(ef.estado['decisoes'], {DECISAO: 'vigente'})
        self.assertEqual(ef.geracao.origem, f'sintese:{e.pk}:consolidar')
        n = NarrativaFase.objects.get(execucao=e)
        self.assertEqual((n.origem, n.texto), (NarrativaFase.Origem.LLM, f'O juízo deferiu a liberdade [doc:{DECISAO}].'))
        texto = VersaoSintese.objects.get(execucao=e).markdown
        self.assertIn('## Situação atual', texto)
        self.assertIn('- **deferido**: Liberdade provisória (defesa) [evento 2.1, 0002_001_DECDESPA1]', texto)
        self.assertIn('- Evento 2.1 (decisão/despacho): **vigente** [evento 2.1, 0002_001_DECDESPA1]', texto)
        self.assertIn('O juízo deferiu a liberdade [evento 2.1, 0002_001_DECDESPA1].', texto)
        self.assertNotIn(DECISAO, texto)  # o texto para o usuário nunca traz o id do documento
        self.assertIn('### 1. Postulação, eventos 1 a 2', texto)
        # o que foi ao modelo: o estado anterior e o que o MAP extraiu, não o texto da peça
        consolidar = [m['content'] for m in self.corpo(simulado, 2)['messages']]
        self.assertIn('ESTADO AO FIM DA FASE ANTERIOR', consolidar[-2])
        self.assertIn(f'[doc:{DECISAO}] evento 2.1', consolidar[-1])
        self.assertIn('vigência: vigente', consolidar[-1])
        self.assertNotIn(TEXTO_DECISAO, consolidar[-1])

    def test_fase_sem_pecas_analisadas_nao_chama_o_modelo(self):
        e, simulado = self.gerar()
        simulado.assert_not_called()
        self.assertEqual(e.estado, Estado.CONSOLIDADA)
        self.assertEqual(EstadoFase.objects.get(execucao=e).situacao, EstadoFase.Situacao.SEM_PECAS)
        self.assertIn('- Evento 1.1: PETIÇÃO INICIAL [evento 1.1, 0001_001_INIC1]', VersaoSintese.objects.get(execucao=e).markdown)

    def test_delta_invalido_pede_de_novo(self):
        e, simulado = self.uma_fase(delta([item(situacao='vigente', documentos=('inexistente',))]),
                                    delta([item()]), narrativa())
        erro = self.corpo(simulado, 3)['messages'][-1]['content']
        self.assertIn('vigente não vale para pedido', erro)
        self.assertIn('inexistente não existe no índice', erro)
        self.assertEqual(e.estado, Estado.CONSOLIDADA)

    def test_polos_vem_do_indice_e_codigo_invalido_pede_de_novo(self):
        e, simulado = self.uma_fase(delta([item(polos=('XX',))]), delta([item(polos=('AT',))]), narrativa())
        self.assertIn('- AT · Polo ativo: ', self.corpo(simulado, 2)['messages'][-3]['content'])  # o índice
        erro = self.corpo(simulado, 3)['messages'][-1]['content']
        self.assertIn('polos: XX não é polo do processo (use AT, PA ou um dos valores fixos)', erro)
        final = EstadoFase.objects.get(execucao=e).estado
        self.assertEqual(final['itens']['pedido-liberdade']['polos'], ['AT'])
        self.assertEqual((final['versao'], final['efeitos']), (VERSAO_CONSOLIDACAO, []))

    def test_consolidacao_sem_resposta_valida_vira_linha_do_tempo(self):
        # Modo degradado (S10.4, sintese/docs/0031): em vez de FALHOU, a linha do tempo dali em diante.
        e, _ = self.uma_fase(*[resposta('não é JSON')] * 3)
        self.assertEqual((e.estado, e.sem_ia_desde_fase), (Estado.CONSOLIDADA, 1))
        alerta = e.alertas.get(regra='modo_degradado')
        self.assertEqual(alerta.nivel, 'erro')
        self.assertIn('Fase 1', alerta.mensagem)

    def test_motivo_da_falha_sem_id_de_documento(self):
        e, _ = self.uma_fase(*[delta([item(documentos=('d99',)), item(chave='outro', documentos=(INICIAL, DECISAO))])] * 3)
        motivo = e.alertas.get(regra='modo_degradado').mensagem
        self.assertNotIn(DECISAO, motivo)
        self.assertNotIn(INICIAL, motivo)

    def test_narrativa_sem_citacao_vira_texto_automatico_com_alerta(self):
        e, _ = self.uma_fase(delta([item()]), *[narrativa('O juízo decidiu.')] * 3)
        self.assertEqual(e.estado, Estado.CONSOLIDADA)
        n = NarrativaFase.objects.get(execucao=e)
        self.assertEqual(n.origem, NarrativaFase.Origem.AUTOMATICA)
        self.assertIn(f'[doc:{DECISAO}]', n.texto)
        self.assertTrue(e.alertas.filter(regra='narrativa_automatica').exists())


class DuasFases(BaseConsolidacao):
    def test_mudanca_na_fase_seguinte_pela_chave(self):
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        self.evento(3, 'TERMO DE AUDIÊNCIA', codigo_tpu=AUDIENCIA_INSTRUCAO, texto=TEXTO_AUDIENCIA)
        e, simulado = self.gerar(
            peca('decisao', resultado='deferido', trecho=TEXTO_DECISAO),
            peca('termo_ou_ata', trecho=TEXTO_AUDIENCIA),
            residuo('sem_vinculo'), residuo('sem_vinculo'),
            delta([item()]), narrativa(),
            delta(mudancas=[mudanca()]), narrativa(f'Realizada a audiência [doc:d3].'))
        self.assertEqual(e.estado, Estado.CONSOLIDADA)
        fase1, fase2 = EstadoFase.objects.filter(execucao=e).order_by('fase__ordem')
        self.assertEqual(fase1.estado['itens']['pedido-liberdade']['situacao'], 'pendente')
        final = fase2.estado['itens']['pedido-liberdade']
        self.assertEqual((final['situacao'], final['documentos']), ('deferido', [DECISAO, 'd3']))
        self.assertEqual([h['fase'] for h in final['historico']], [1, 2])
        self.assertIn('pedido-liberdade', self.corpo(simulado, 6)['messages'][-2]['content'])  # estado da fase 1
        texto = VersaoSintese.objects.get(execucao=e).markdown
        self.assertIn('**deferido**: Liberdade provisória', texto)
        self.assertIn('### 2. Instrução, eventos 3 a 3', texto)


class Aplicacao(SimpleTestCase):
    anterior = {'itens': {'pedido-x': {'categoria': 'pedido', 'situacao': 'pendente', 'documentos': ['a'],
                                       'historico': []}}, 'decisoes': {}}

    def novo(self, **campos):
        dados = dict(categoria='determinacao', chave='intimar-reu', descricao='Intimar o réu', situacao='pendente',
                     envolvido='réu', polos=['PA'], prazo_dias=5, documentos=['doc:b'])
        return ItemNovo(**{**dados, **campos})

    def problemas(self, delta):
        return estado.problemas(delta, self.anterior, da_fase={'b'}, ate_a_fase={'a', 'b'}, polos={'AT', 'PA'},
                                tipos={'a': 'decisao', 'b': 'decisao', 'p': 'peticao'}, ordem={'a': 1, 'b': 2})

    def test_delta_valido(self):
        d = DeltaFase([self.novo()], [Mudanca('pedido-x', 'deferido', ['[doc:b]'], 'Decidido.')], [], [])
        self.assertEqual(self.problemas(d), [])
        novo = estado.aplicar(self.anterior, d, 2)
        self.assertEqual(novo['itens']['pedido-x']['situacao'], 'deferido')
        self.assertEqual(novo['itens']['pedido-x']['documentos'], ['a', 'b'])
        self.assertEqual(novo['itens']['intimar-reu']['desde_fase'], 2)
        self.assertEqual(self.anterior['itens']['pedido-x']['situacao'], 'pendente')  # o anterior não muda

    def test_problemas(self):
        d = DeltaFase([self.novo(chave='pedido-x'), self.novo(chave='Com Espaço', descricao='Intimar [doc:b].')],
                      [Mudanca('nao-existe', 'deferido', ['doc:b'], None), Mudanca('pedido-x', 'cumprida', ['doc:a'], None)],
                      [], [])
        erros = ' | '.join(self.problemas(d))
        self.assertIn('"pedido-x" já existe', erros)
        self.assertIn('use minúsculas', erros)
        self.assertIn('não cite [doc:...] na descrição', erros)
        self.assertIn('"nao-existe" não existe', erros)
        self.assertIn('cumprida não vale para pedido', erros)
        self.assertIn('a não é peça desta fase', erros)

    def test_polos_do_processo_ou_fixos(self):
        validos = DeltaFase([self.novo(chave=f'i{n}', polos=p) for n, p in enumerate(
            (['AT'], ['AT', 'PA'], ['todos_os_polos'], ['juizo'], ['serventia'], ['ministerio_publico'],
             ['nao_parte'], ['nao_identificado']))], [], [], [])
        self.assertEqual(self.problemas(validos), [])
        invalidos = DeltaFase([self.novo(chave='a1', polos=['VI']), self.novo(chave='a2', polos=[]),
                               self.novo(chave='a3', polos=['AT', 'nao_identificado']),
                               self.novo(chave='a4', polos=['todos_os_polos', 'PA'])], [], [], [])
        erros = ' | '.join(self.problemas(invalidos))
        self.assertIn('novos[0].polos: VI não é polo do processo (use AT, PA ou um dos valores fixos)', erros)
        self.assertIn('novos[1].polos: informe ao menos um', erros)
        self.assertIn('novos[2].polos: nao_identificado vai sozinho', erros)
        self.assertIn('novos[3].polos: todos_os_polos vai sozinho', erros)

    def test_efeito_valido_fica_no_estado(self):
        d = DeltaFase([], [], [Efeito('doc:a', 'revogada', ['doc:b'], 'Em parte.')], [])
        self.assertEqual(self.problemas(d), [])
        novo = estado.aplicar(self.anterior, d, 2)
        self.assertEqual(novo['efeitos'], [{'decisao': 'a', 'efeito': 'revogada', 'documentos': ['b'],
                                            'observacao': 'Em parte.', 'fase': 2}])
        self.assertEqual(novo['versao'], 1)  # o anterior é da versão 1 (sem `versao`): a execução continua 1
        self.assertNotIn('efeitos', self.anterior)  # o anterior não muda
        self.assertEqual(estado.aplicar(estado.vazio(), d, 1)['versao'], VERSAO_CONSOLIDACAO)

    def test_efeito_invalido(self):
        def erro(efeito, **limites):
            return ' | '.join(estado.problemas(DeltaFase([], [], [efeito], []), self.anterior, **{
                'da_fase': {'b', 'p'}, 'ate_a_fase': {'a', 'b', 'p'}, 'tipos': {'a': 'decisao', 'b': 'decisao', 'p': 'peticao'},
                'ordem': {'a': 1, 'b': 2, 'p': 3}, **limites}))
        self.assertIn('doc:z não existe no índice', erro(Efeito('doc:z', 'anulada', ['doc:b'], None)))
        self.assertIn('doc:p não é decisão, sentença nem acórdão', erro(Efeito('doc:p', 'anulada', ['doc:b'], None)))
        self.assertIn('cite a peça desta fase', erro(Efeito('doc:a', 'anulada', [], None)))
        self.assertIn('doc:a não é peça desta fase', erro(Efeito('doc:a', 'anulada', ['doc:a'], None)))
        self.assertIn('doc:p não é ato do juízo', erro(Efeito('doc:a', 'anulada', ['doc:p'], None)))
        self.assertIn('precisa ser anterior a doc:b', erro(Efeito('doc:b', 'anulada', ['doc:b'], None)))
        # docs/0035: com os decisórios dados (vinculos.Pecas.decisorio), vale o conjunto, não o tipo
        termo = Efeito('doc:p', 'revogada', ['doc:b'], None)
        self.assertNotIn('não é decisão', erro(termo, decisorios={'a', 'b', 'p'}))
        self.assertIn('doc:a não é decisão', erro(Efeito('doc:a', 'revogada', ['doc:b'], None), decisorios={'b'}))

    def test_estado_vazio_e_da_versao_atual(self):
        self.assertEqual(estado.vazio(), {'versao': VERSAO_CONSOLIDACAO, 'itens': {}, 'efeitos': [], 'decisoes': {}})

    def test_citacao_desconhecida(self):
        from sintese.montagem import legivel
        self.assertEqual(legivel('Fez [doc:x].', []), 'Fez [documento não identificado].')

    def test_ids_soltos_em_mensagens(self):
        from types import SimpleNamespace
        from sintese.montagem import sem_ids
        d = SimpleNamespace(id_documento='123', evento=8, sequencia=1, rotulo='DECDESPA1', descricao='', numero_exibido='8.1')
        self.assertEqual(sem_ids('documentos: doc:123 e 123 e [doc:123]', [d]),
                         'documentos: [evento 8.1, 0008_001_DECDESPA1] e [evento 8.1, 0008_001_DECDESPA1] '
                         'e [evento 8.1, 0008_001_DECDESPA1]')

    def test_citacoes(self):
        self.assertEqual(estado.citacoes('Fez [doc:1] e [doc:2], de novo [doc:1].'), ['1', '2'])


class Efeitos(BaseConsolidacao):
    def test_efeito_sobre_decisao_anterior(self):
        """A audiência da fase 2 reconsidera a decisão da fase 1: o efeito fica no estado e vai ao modelo depois."""
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        self.evento(3, 'TERMO DE AUDIÊNCIA', codigo_tpu=AUDIENCIA_INSTRUCAO, texto=TEXTO_AUDIENCIA)
        e, simulado = self.gerar(
            peca('decisao', resultado='deferido', trecho=TEXTO_DECISAO),
            peca('termo_ou_ata', trecho=TEXTO_AUDIENCIA),
            residuo('sem_vinculo'), residuo('sem_vinculo'),
            delta([item()]), narrativa(),
            delta(efeitos=[efeito(documentos=(INICIAL,))]),  # a inicial não é da fase nem do juízo: de novo
            delta(efeitos=[efeito()]), narrativa('Reconsiderada a decisão [doc:d3].'))
        self.assertEqual(e.estado, Estado.CONSOLIDADA)
        erro = self.corpo(simulado, 7)['messages'][-1]['content']
        self.assertIn(f'doc:{INICIAL} não é peça desta fase', erro)
        fase2 = EstadoFase.objects.get(execucao=e, fase__ordem=2)
        self.assertEqual(fase2.estado['efeitos'], [{'decisao': DECISAO, 'efeito': 'reconsiderada', 'documentos': ['d3'],
                                                     'observacao': None, 'fase': 2}])
        self.assertEqual(fase2.delta['efeitos'][0]['efeito'], 'reconsiderada')

    def test_efeito_muda_a_vigencia(self):
        """E3: o efeito conferido muda a vigência no estado da fase, na gravada e na síntese."""
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        self.evento(3, 'TERMO DE AUDIÊNCIA', codigo_tpu=AUDIENCIA_INSTRUCAO, texto=TEXTO_AUDIENCIA)
        e, _ = self.gerar(
            peca('decisao', resultado='deferido', trecho=TEXTO_DECISAO),
            peca('termo_ou_ata', trecho=TEXTO_AUDIENCIA),
            residuo('sem_vinculo'), residuo('sem_vinculo'),
            delta([item()]), narrativa(),
            delta(efeitos=[efeito()]), narrativa('Reconsiderada a decisão [doc:d3].'))
        estados = {f.fase.ordem: f.estado for f in EstadoFase.objects.filter(execucao=e).select_related('fase')}
        self.assertEqual((estados[1]['decisoes'][DECISAO], estados[2]['decisoes'][DECISAO]), ('vigente', 'reconsiderada'))
        self.assertEqual(estados[2]['processo'], {'situacao': 'em_andamento', 'evento': None, 'transito': None})
        s = StatusDecisao.objects.get(execucao=e, documento__id_documento=DECISAO)
        self.assertEqual((s.situacao, s.origem, s.evento, s.alterada_por.id_documento),
                         ('reconsiderada', 'consolidacao', 3, 'd3'))
        texto = e.versoes.get().markdown
        self.assertIn('**reconsiderada** por [evento 3.1, 0003_001_DOC1]', texto)
        self.assertIn('Situação do processo, pelos movimentos do tribunal: **em andamento**', texto)
        self.assertFalse(e.alertas.filter(regra__in=('vigencia_incorreta', 'vigencia_conflitante',
                                                     'efeito_sem_amparo')).exists())
