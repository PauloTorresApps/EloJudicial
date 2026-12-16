"""MAP (planos/sintese.md, S4), com o cliente do OpenRouter simulado: nada sai da máquina."""
from unittest import mock

from django.db import IntegrityError
from django.test import SimpleTestCase

from ingestao.models import PaginaExtraida
from openrouter.models import Geracao, Modelo, Perfil
from sintese import execucao as fluxo
from sintese import llm, mapeamento, tasks
from sintese.esquemas import VERSAO_EXTRACAO_PECA
from sintese.models import Execucao, Extracao, MapeamentoUnidade, TransicaoExecucao
from sintese.tests.test_fonte import DECISAO, INICIAL
from sintese.tests.test_llm import LUNA, BaseLLM, resposta

Situacao, Estado = MapeamentoUnidade.Situacao, Execucao.Estado
TEXTO_INICIAL = 'Requer a liberdade do acusado.'
TEXTO_DECISAO = 'Defiro o pedido de liberdade feito no evento 1.'


def extracao(trecho=TEXTO_DECISAO, pagina=1, referencias=(), tipo='decisao'):
    return {'tipo_de_ato': tipo, 'autor': 'juizo', 'resumo': 'Resumo.', 'resultado': 'deferido',
            'fatos': [{'descricao': 'Fato.', 'data': None, 'trecho': {'pagina': pagina, 'texto': trecho}}],
            'itens': [], 'incertezas': [],
            'referencias': [{'documento': d, 'relacao': 'aprecia', 'resultado': 'deferido',
                             'trecho': {'pagina': 1, 'texto': 'pedido de liberdade'}}
                            for d in referencias]}


PETICAO = resposta(extracao(trecho='liberdade do acusado', tipo='peticao'))
DECIDE = resposta(extracao(referencias=[f'doc:{INICIAL}']))
DECIDE_SEM_REFERENCIA = resposta(extracao())


class BaseMap(BaseLLM):
    encadear = False  # os testes do MAP param em MAPEADA; os da vinculação (test_vinculos) seguem adiante
    consolidar = False  # os da vinculação param em VINCULADA; os da consolidação (test_consolidacao) seguem

    def setUp(self):
        super().setUp()
        for ligado, tarefa in ((self.encadear, tasks.vincular_execucao), (self.consolidar, tasks.consolidar_execucao)):
            if not ligado:
                p = mock.patch.object(tarefa, 'delay')
                p.start()
                self.addCleanup(p.stop)

    def com_paginas(self, id_documento, *textos):
        documento = self.processo.documentos.get(id_documento=id_documento)
        arquivo = self.ingerir(self.ana, id_documento, sha=self.hash_do_tribunal(id_documento),
                               evento=int(documento.id_movimento), sequencia=1)
        for n, texto in enumerate(textos, start=1):
            PaginaExtraida.objects.create(arquivo=arquivo, numero=n, texto=texto, situacao='com_texto',
                                          metodo='nativo', qualidade=1.0)
        return arquivo

    def descricao(self, id_documento, descricao):
        self.processo.documentos.filter(id_documento=id_documento).update(descricao=descricao)

    def gerar(self, *respostas):
        """Prepara e mapeia (tarefas em modo eager), com as respostas simuladas em ordem."""
        simulado = self.simular(*respostas)
        e = fluxo.preparar(self.execucao())
        with self.captureOnCommitCallbacks(execute=True):
            tasks.iniciar_mapeamento(e)
        e.refresh_from_db()
        return e, simulado

    def situacoes(self, e):
        return [m.situacao for m in MapeamentoUnidade.objects.filter(execucao=e).order_by('unidade__documento__chave_ordem')]

    def dois_documentos(self):
        self.com_paginas(INICIAL, TEXTO_INICIAL)
        self.com_paginas(DECISAO, TEXTO_DECISAO)


class Fluxo(BaseMap):
    def test_cada_unidade_analisada_e_a_execucao_avanca(self):
        self.dois_documentos()
        e, simulado = self.gerar(PETICAO, DECIDE)
        self.assertEqual((e.estado, e.unidades_restantes), (Estado.MAPEADA, 0))
        self.assertEqual(self.situacoes(e), [Situacao.EXTRAIDA, Situacao.EXTRAIDA])
        self.assertEqual(list(e.transicoes.values_list('de', 'para')),
                         [(Estado.PREPARANDO, Estado.PREPARADA), (Estado.PREPARADA, Estado.MAPEANDO),
                          (Estado.MAPEANDO, Estado.MAPEADA)])
        ex = MapeamentoUnidade.objects.get(unidade__documento__id_documento=DECISAO).extracao
        self.assertEqual(ex.resultado['referencias'][0]['documento'], f'doc:{INICIAL}')
        self.assertEqual((ex.usuario, ex.versao_esquema, ex.geracao.origem), (self.ana, VERSAO_EXTRACAO_PECA,
                                                                              f'sintese:{e.pk}:mapear'))
        indice, peca = [m['content'] for m in simulado.call_args_list[1].args[0]['messages'][-2:]]
        self.assertTrue(indice.startswith('ÍNDICE DO PROCESSO\n\nPROCESSO'))
        self.assertIn(f'PEÇA EM ANÁLISE: evento 2.1 [doc:{DECISAO}] DECDESPA1', peca)
        self.assertTrue(peca.endswith(f'[página 1]\n{TEXTO_DECISAO}'))

    def test_reexecucao_com_o_mesmo_retrato_custa_zero(self):
        self.dois_documentos()
        self.gerar(PETICAO, DECIDE)
        e, simulado = self.gerar()
        simulado.assert_not_called()
        self.assertEqual(self.situacoes(e), [Situacao.REAPROVEITADA, Situacao.REAPROVEITADA])
        self.assertEqual((Extracao.objects.count(), e.estado), (2, Estado.MAPEADA))

    def test_perfil_editado_paga_de_novo(self):
        self.dois_documentos()
        self.gerar(PETICAO, DECIDE)
        Perfil.objects.filter(chave='sintese-mapear').update(prompt_sistema='Outras instruções.')
        e, simulado = self.gerar(PETICAO, DECIDE)
        self.assertEqual(simulado.call_count, 2)
        self.assertEqual(self.situacoes(e), [Situacao.EXTRAIDA, Situacao.EXTRAIDA])
        self.assertEqual(Extracao.objects.count(), 4)

    def test_cache_e_por_usuario(self):
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        previa = fluxo.preparar(self.execucao())  # só para saber o SHA-256 da unidade e o hash do retrato
        Extracao.objects.create(usuario=self.beto, unidade_sha256=previa.unidades.get().sha256,
                                retrato_hash=llm.hash_do_retrato(previa.perfis['mapear']),
                                versao_esquema=VERSAO_EXTRACAO_PECA, resultado={})
        e, simulado = self.gerar(DECIDE)
        self.assertEqual((simulado.call_count, self.situacoes(e)), (1, [Situacao.EXTRAIDA]))

    def test_documento_formal_nao_vai_a_llm(self):
        self.descricao(DECISAO, 'Procuração')
        self.com_paginas(DECISAO, 'Outorgo poderes.')
        e, simulado = self.gerar()
        simulado.assert_not_called()
        self.assertEqual((self.situacoes(e), e.estado), ([Situacao.DISPENSADA], Estado.MAPEADA))

    def test_sem_unidades_conclui_na_hora(self):
        e, _ = self.gerar()
        self.assertEqual(e.estado, Estado.MAPEADA)

    def test_texto_mudou_depois_da_preparacao(self):
        arquivo = self.com_paginas(DECISAO, TEXTO_DECISAO)
        simulado = self.simular(DECIDE)
        e = fluxo.preparar(self.execucao())
        PaginaExtraida.objects.filter(arquivo=arquivo).update(texto='Outro texto.')
        with self.captureOnCommitCallbacks(execute=True):
            tasks.iniciar_mapeamento(e)
        simulado.assert_not_called()
        self.assertIn('mudou', MapeamentoUnidade.objects.get().motivo)


class ValidacaoSemantica(BaseMap):
    def test_referencia_posterior_ou_inexistente_e_trecho_inventado(self):
        self.dois_documentos()
        ruim = resposta(extracao(trecho='Requer a soltura', tipo='peticao', referencias=[DECISAO, 'doc:999']))
        e, simulado = self.gerar(ruim, PETICAO, DECIDE)
        erro = simulado.call_args_list[1].args[0]['messages'][-1]['content']
        self.assertIn('fatos[0].trecho.texto: não é cópia literal do texto da página 1', erro)
        self.assertIn('referencias[0].documento: não é anterior à peça em análise nem anexo dela (mesmo evento)', erro)
        self.assertIn('referencias[1].documento: não existe no índice', erro)
        self.assertNotIn('Requer a soltura', erro.split('A resposta')[1])  # o erro aponta a posição, não copia
        self.assertEqual(self.situacoes(e), [Situacao.EXTRAIDA, Situacao.EXTRAIDA])

    def test_referencia_a_propria_peca_nao_e_anterior(self):
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        e, simulado = self.gerar(resposta(extracao(referencias=[f'doc:{DECISAO}'])), DECIDE_SEM_REFERENCIA)
        erro = simulado.call_args_list[1].args[0]['messages'][-1]['content']
        self.assertIn('referencias[0].documento: não é anterior à peça em análise nem anexo dela (mesmo evento)', erro)
        self.assertEqual(self.situacoes(e), [Situacao.EXTRAIDA])

    def test_referencia_a_anexo_do_mesmo_evento_vale(self):
        """A petição que junta sentenças como anexos, no mesmo evento, se refere a elas (0019)."""
        from sintese.mapeamento import paginas_do_texto, problemas
        from sintese.esquemas import ExtracaoPeca, validar
        self.dois_documentos()
        e, _ = self.gerar(PETICAO, DECIDE)
        inicial = e.unidades.get(documento__id_documento=INICIAL)
        cita_a_decisao = validar(ExtracaoPeca, extracao(trecho=TEXTO_INICIAL, tipo='peticao', referencias=[DECISAO]))
        paginas = paginas_do_texto(f'[página 1]\n{TEXTO_INICIAL}')
        self.assertIn('referencias[0].documento: não é anterior à peça em análise nem anexo dela (mesmo evento)',
                      problemas(cita_a_decisao, inicial, paginas))
        inicial.documento.evento = e.documentos.get(id_documento=DECISAO).evento  # a decisão como anexo da inicial
        self.assertEqual([p for p in problemas(cita_a_decisao, inicial, paginas) if 'referencias[0].documento' in p], [])

    def test_pagina_fora_da_unidade(self):
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        e, simulado = self.gerar(resposta(extracao(trecho='Indefiro o pedido.', pagina=7)), DECIDE)
        self.assertIn('a página 7 não está entre as enviadas (1 a 1)', simulado.call_args_list[1].args[0]['messages'][-1]['content'])

    def test_trecho_literal_em_outra_pagina_tem_a_pagina_corrigida(self):
        """Execução 54 (5000976-87.2013.8.27.2733): a sentença 1.6 foi recusada três vezes porque o modelo pôs na página
        1 trechos da página 2. O texto é literal: a página é corrigida, sem nova tentativa (sintese/docs/0050)."""
        self.descricao(DECISAO, 'SENTENÇA')
        self.com_paginas(DECISAO, 'Relatório da sentença.', TEXTO_DECISAO)
        e, simulado = self.gerar(resposta(extracao(trecho=TEXTO_DECISAO, pagina=1)))
        self.assertEqual((simulado.call_count, self.situacoes(e)), (1, [Situacao.EXTRAIDA]))
        ex = MapeamentoUnidade.objects.get(unidade__documento__id_documento=DECISAO).extracao
        self.assertEqual(ex.resultado['fatos'][0]['trecho']['pagina'], 2)

    def test_trecho_aceita_diferenca_de_espacos_e_caixa(self):
        self.com_paginas(DECISAO, 'Defiro   o pedido\nde liberdade.')
        e, simulado = self.gerar(resposta(extracao(trecho='defiro o PEDIDO de liberdade')))
        self.assertEqual((simulado.call_count, self.situacoes(e)), (1, [Situacao.EXTRAIDA]))


    def test_sentenca_partida_entre_paginas_com_numeracao_no_meio(self):
        """Execução 205: a frase do dispositivo começa no fim da página 1 e termina na 2, depois de "Página 2 de 2"."""
        self.descricao(DECISAO, 'SENTENÇA')
        self.com_paginas(DECISAO, 'Página 1 de 2\nAnte o exposto, julgo procedente o pedido para condenar',
                         'Página 2 de 2\no réu ao pagamento das custas.\nPalmas, data da assinatura.')
        e, simulado = self.gerar(resposta(extracao(
            trecho='julgo procedente o pedido para condenar o réu ao pagamento das custas', pagina=2)))
        self.assertEqual((simulado.call_count, self.situacoes(e)), (1, [Situacao.EXTRAIDA]))


class Paginas(SimpleTestCase):
    TEXTO = ('[página 3]\nPágina 3 de 4\nAnte o exposto, julgo procedente o pedido para condenar\n\n'
             '[página 4]\nPágina 4 de 4\no réu ao pagamento das custas.\nPalmas, 10 de março.')

    def setUp(self):
        self.paginas = mapeamento.paginas_do_texto(self.TEXTO)

    def test_dentro_da_pagina(self):
        self.assertTrue(self.paginas.confere('Ante o  EXPOSTO', 3))
        self.assertFalse(self.paginas.confere('Ante o exposto', 4))

    def test_atravessa_a_virada_vale_para_as_duas_paginas(self):
        frase = 'para condenar o réu ao pagamento'
        self.assertTrue(self.paginas.confere(frase, 3))
        self.assertTrue(self.paginas.confere(frase, 4))

    def test_com_a_numeracao_copiada_no_meio(self):
        self.assertTrue(self.paginas.confere('para condenar Página 4 de 4 o réu', 4))

    def test_pagina_do_trecho(self):
        self.assertEqual(self.paginas.pagina_do_trecho('Ante o exposto', 3), 3)
        self.assertEqual(self.paginas.pagina_do_trecho('Palmas, 10 de março', 3), 4)  # literal na 4: corrigida
        self.assertEqual(self.paginas.pagina_do_trecho('Ante o exposto', 9), 3)  # fora das enviadas, mas literal
        self.assertIsNone(self.paginas.pagina_do_trecho('julgo improcedente o pedido', 3))

    def test_trecho_repetido_em_outras_paginas_nao_e_corrigido(self):
        """Literal em mais de uma página fora da indicada: não há como saber de qual veio (sintese/docs/0053)."""
        paginas = mapeamento.paginas_do_texto('[página 1]\nVistos.\n\n[página 3]\nIntime-se.\n\n'
                                              '[página 4]\nCumpra-se. Intime-se.')
        self.assertIsNone(paginas.pagina_do_trecho('Intime-se.', 1))
        self.assertEqual(paginas.pagina_do_trecho('Intime-se.', 3), 3)  # na indicada, vale
        self.assertEqual(paginas.pagina_do_trecho('Cumpra-se.', 1), 4)  # uma vez só: corrigida

    def test_continua_recusando_o_que_nao_esta_no_texto(self):
        self.assertFalse(self.paginas.confere('julgo improcedente o pedido', 3))
        self.assertFalse(self.paginas.confere('condenar a ré', 4))
        self.assertFalse(self.paginas.confere('Página 4 de 4', 3))  # só a numeração não é trecho de outra página
        self.assertFalse(self.paginas.confere('   ', 3))

    def test_pontuacao_espacos_e_hifen_de_quebra_nao_contam(self):
        """Processo 5000976-87.2013.8.27.2733: texto de PDF com palavra partida e pontuação do OCR (0020)."""
        paginas = mapeamento.paginas_do_texto(
            '[página 1]\nrespondendo pela C hefia da Cadeia Pública de Colme ia-TO\n'
            '- Art, 41, inc, XVI, Lei n, 10,713/2003;\nEstão presentes os pressupostos processu-\nais.')
        self.assertTrue(paginas.confere('respondendo pela Chefia da Cadeia Pública de Colmeia/TO', 1))
        self.assertTrue(paginas.confere('Art. 41, inc. XVI, Lei n. 10.713/2003', 1))
        self.assertTrue(paginas.confere('os pressupostos processuais', 1))
        self.assertTrue(paginas.confere('“os pressupostos processuais.”', 1))

    def test_palavras_trocadas_continuam_recusadas(self):
        paginas = mapeamento.paginas_do_texto('[página 1]\nEstão presentes os pressupostos processuais.')
        self.assertFalse(paginas.confere('Estão ausentes os pressupostos processuais', 1))
        self.assertFalse(paginas.confere('os processuais pressupostos', 1))
        self.assertFalse(paginas.confere('presentes os pressupostos legais', 1))
        self.assertFalse(paginas.confere('Estao presentes', 1))  # acento faz parte da letra

    def test_pagina_que_nao_foi_enviada(self):
        self.assertNotIn(5, self.paginas)
        self.assertFalse(self.paginas.confere('Ante o exposto', 5))


class FalhaParcial(BaseMap):
    FORA = resposta('não é JSON')

    def test_decisao_sem_analise_vira_aviso(self):
        self.dois_documentos()
        e, _ = self.gerar(PETICAO, *[self.FORA] * 3)
        self.assertEqual((self.situacoes(e), e.estado), ([Situacao.EXTRAIDA, Situacao.FALHOU], Estado.MAPEADA))
        alerta = e.alertas.get(regra='peca_nao_analisada')
        self.assertEqual((alerta.nivel, alerta.documentos), ('aviso', [DECISAO]))
        self.assertIn('Evento 2.1', alerta.mensagem)

    def test_sentenca_sem_analise_derruba_a_execucao(self):
        self.descricao(DECISAO, 'SENTENÇA')
        self.dois_documentos()
        e, _ = self.gerar(PETICAO, *[self.FORA] * 3)
        self.assertEqual(e.estado, Estado.FALHOU)
        self.assertEqual(e.alertas.get(regra='peca_nao_analisada').nivel, 'erro')
        self.assertIn('decisória', e.transicoes.get(para=Estado.FALHOU).motivo)

    def test_nenhuma_analisada(self):
        self.com_paginas(INICIAL, TEXTO_INICIAL)
        e, _ = self.gerar(*[self.FORA] * 3)
        self.assertEqual(e.estado, Estado.FALHOU)

    def test_escalona_para_o_reforco(self):
        Perfil.objects.create(chave='sintese-mapear-reforco', modelo=Modelo.objects.get(identificador=LUNA),
                              prompt_sistema=Perfil.objects.get(chave='sintese-mapear').prompt_sistema,
                              negar_coleta_dados=True, somente_zdr=True)
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        e, simulado = self.gerar(*[self.FORA] * 3, DECIDE)
        self.assertEqual((simulado.call_count, self.situacoes(e)), (4, [Situacao.EXTRAIDA]))
        self.assertEqual(simulado.call_args_list[3].args[0]['model'], LUNA)
        self.assertEqual(Extracao.objects.get().retrato_hash, llm.hash_do_retrato(e.perfis['mapear_reforco']))
        self.assertEqual(Geracao.objects.filter(origem=f'sintese:{e.pk}:mapear').count(), 4)

    def test_orcamento_esgotado(self):
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        Geracao.objects.create(usuario=self.ana, origem='sintese:999:mapear', modelo_solicitado='x', custo=20)
        e, simulado = self.gerar(DECIDE)
        simulado.assert_not_called()
        self.assertIn('teto mensal', MapeamentoUnidade.objects.get().motivo)


class Transitorios(BaseMap):
    def test_volta_a_fila_e_depois_registra_a_falha(self):
        from openrouter import cliente
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        limite = cliente.ErroOpenRouter('Rate limit exceeded', 429)
        e, simulado = self.gerar(limite, limite, DECIDE)
        self.assertEqual((simulado.call_count, self.situacoes(e)), (3, [Situacao.EXTRAIDA]))
        e2, simulado = self.gerar(*[limite] * 4)  # nova execução: o cache já tem a análise
        self.assertEqual(simulado.call_count, 0)

    def test_esgotadas_as_tentativas(self):
        from openrouter import cliente
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        e, simulado = self.gerar(*[cliente.ErroOpenRouter('Rate limit exceeded', 429)] * 4)
        self.assertEqual(simulado.call_count, 4)
        self.assertIn('indisponível', MapeamentoUnidade.objects.get().motivo)
        self.assertEqual(e.estado, Estado.FALHOU)

    def test_erro_inesperado_tambem_fecha_a_unidade(self):
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        with mock.patch.object(mapeamento, 'mapear', side_effect=RuntimeError('x')), self.assertLogs('sintese.tasks'):
            e, _ = self.gerar()
        self.assertEqual((MapeamentoUnidade.objects.get().motivo, e.estado), ('Erro interno na análise.', Estado.FALHOU))


class FanIn(BaseMap):
    """Concorrência simulada explicitamente: o modo eager roda uma tarefa por vez (sintese/docs/0002)."""

    def preparado(self):
        self.dois_documentos()
        e = fluxo.preparar(self.execucao())
        fluxo.iniciar_mapeamento(e)  # sem enfileirar: as "tarefas" abaixo são chamadas à mão
        return e, list(e.unidades.order_by('pk'))

    def test_entrega_duplicada_conta_uma_vez(self):
        e, (u1, u2) = self.preparado()
        self.assertTrue(fluxo.registrar_mapeamento(u1, Situacao.DISPENSADA))
        self.assertFalse(fluxo.registrar_mapeamento(u1, Situacao.DISPENSADA))
        e.refresh_from_db()
        self.assertEqual((e.unidades_restantes, e.estado), (1, Estado.MAPEANDO))
        self.assertTrue(fluxo.registrar_mapeamento(u2, Situacao.DISPENSADA))
        e.refresh_from_db()
        self.assertEqual((e.unidades_restantes, e.estado), (0, Estado.MAPEADA))
        self.assertFalse(fluxo.registrar_mapeamento(u2, Situacao.DISPENSADA))  # depois de concluída, nada muda
        self.assertEqual(e.transicoes.filter(para=Estado.MAPEADA).count(), 1)

    def test_segunda_transicao_para_o_mesmo_estado_e_barrada_pelo_banco(self):
        e, _ = self.preparado()
        with self.assertRaises(IntegrityError):
            TransicaoExecucao.objects.create(execucao=e, de=Estado.PREPARADA, para=Estado.MAPEANDO)

    def test_iniciar_duas_vezes(self):
        e, _ = self.preparado()
        with self.assertRaises(fluxo.TransicaoInvalida):
            fluxo.iniciar_mapeamento(e)

    def test_tarefa_de_execucao_que_nao_esta_mapeando(self):
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        simulado = self.simular(DECIDE)
        e = fluxo.preparar(self.execucao())
        tasks.mapear_unidade.delay(e.unidades.get().pk)
        simulado.assert_not_called()
        self.assertFalse(MapeamentoUnidade.objects.exists())
