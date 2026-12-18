"""Camada de LLM sobre o openrouter (planos/sintese.md, S3.2 e S3.5), com o cliente simulado: nada sai da máquina."""
import io
import json
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal
from unittest import mock

from django.core.management import call_command

from openrouter import cliente
from openrouter.models import Geracao, Modelo, Perfil
from sintese import llm
from sintese.models import Execucao
from sintese.tests.test_retrato import BaseRetrato

QWEN, LUNA = 'qwen/qwen3.7-flash', 'openai/gpt-6-luna'
MODELOS = {'ordenar': QWEN, 'mapear': QWEN, 'vincular': QWEN, 'consolidar': LUNA, 'narrar': LUNA}


@dataclass
class Resumo:
    tipo: Literal['decisao', 'peticao']
    texto: str


def resposta(conteudo, motivo='stop', custo=0.001):
    if not isinstance(conteudo, str):
        conteudo = json.dumps(conteudo)
    return {'id': 'gen-1', 'model': QWEN, 'provider': 'Alibaba',
            'choices': [{'message': {'role': 'assistant', 'content': conteudo}, 'finish_reason': motivo}],
            'usage': {'prompt_tokens': 100, 'completion_tokens': 10, 'cost': custo}}


OK = resposta({'tipo': 'decisao', 'texto': 'Recebeu a denúncia.'})


class BaseLLM(BaseRetrato):
    def setUp(self):
        super().setUp()
        Modelo.objects.create(identificador=QWEN, nome='Qwen', habilitado=True, parametros_suportados=['response_format'],
                              preco_entrada=Decimal('0.00000003'), preco_saida=Decimal('0.00000013'))
        Modelo.objects.create(identificador=LUNA, nome='Luna', habilitado=True,
                              parametros_suportados=['response_format', 'structured_outputs'],
                              preco_entrada=Decimal('0.0000001'), preco_saida=Decimal('0.0000005'))
        llm.criar_perfis(MODELOS)

    def execucao(self):
        return llm.fixar_perfis(Execucao.objects.create(sintese=self.sintese))

    def simular(self, *respostas):
        p = mock.patch.object(cliente, 'completar_chat', side_effect=list(respostas))
        simulado = p.start()
        self.addCleanup(p.stop)
        return simulado

    def corpo(self, simulado, chamada=0):
        return simulado.call_args_list[chamada].args[0]


class Perfis(BaseLLM):
    def test_criados_com_zdr_e_o_prompt_inicial(self):
        perfil = Perfil.objects.get(chave='sintese-mapear')
        self.assertEqual((perfil.modelo.identificador, perfil.somente_zdr, perfil.negar_coleta_dados), (QWEN, True, True))
        self.assertIn('Fidelidade absoluta', perfil.prompt_sistema)
        self.assertEqual(perfil.temperatura, 0)  # sintese/docs/0045
        self.assertEqual(Perfil.objects.get(chave='sintese-narrar').temperatura, Decimal('0.15'))
        self.assertEqual(perfil.parametros_extras, {'reasoning': {'effort': 'high'}})  # sintese/docs/0054
        self.assertEqual(perfil.max_tokens, 32000)
        self.assertEqual(Perfil.objects.get(chave='sintese-narrar').parametros_extras, {'reasoning': {'max_tokens': 4000}})
        self.assertEqual(Perfil.objects.get(chave='sintese-narrar').modelo.identificador, LUNA)

    def test_nao_sobrescreve(self):
        Perfil.objects.filter(chave='sintese-mapear').update(prompt_sistema='Meu prompt.')
        saida = io.StringIO()
        call_command('criar_perfis_sintese', stdout=saida)
        self.assertEqual(Perfil.objects.get(chave='sintese-mapear').prompt_sistema, 'Meu prompt.')
        self.assertIn('já existe', saida.getvalue())

    def test_modelo_nao_liberado(self):
        Perfil.objects.all().delete()
        with self.assertRaisesMessage(llm.ConfiguracaoInvalida, 'não está liberado'):
            llm.criar_perfis({**MODELOS, 'narrar': 'x/bloqueado'})

    def test_teto_de_sigilo_pelos_perfis(self):
        self.assertEqual(self.execucao().teto_sigilo, 2)
        Perfil.objects.filter(chave='sintese-narrar').update(somente_zdr=False)
        self.assertEqual(self.execucao().teto_sigilo, 0)

    def test_perfil_faltando(self):
        Perfil.objects.filter(chave='sintese-vincular').delete()
        with self.assertRaisesMessage(llm.ConfiguracaoInvalida, 'sintese-vincular'):
            self.execucao()

    def test_modelo_sem_json(self):
        Modelo.objects.filter(identificador=QWEN).update(parametros_suportados=[])
        with self.assertRaisesMessage(llm.ConfiguracaoInvalida, 'JSON'):
            self.execucao()


class Chamar(BaseLLM):
    def test_modo_json_object_com_o_esquema_numa_mensagem_do_codigo(self):
        simulado = self.simular(OK)
        e = self.execucao()
        r = llm.chamar(e, 'mapear', ['Índice.', 'Texto da peça.'], Resumo, [0])
        self.assertEqual((r.dados.tipo, r.dados.texto), ('decisao', 'Recebeu a denúncia.'))
        corpo = self.corpo(simulado)
        self.assertEqual(corpo['response_format'], {'type': 'json_object'})
        papeis = [m['role'] for m in corpo['messages']]
        self.assertEqual(papeis, ['system', 'system', 'user', 'user'])
        self.assertIn('Fidelidade absoluta', corpo['messages'][0]['content'])  # o prompt do perfil
        self.assertIn('JSON Schema', corpo['messages'][1]['content'])
        self.assertEqual(corpo['provider'], {'data_collection': 'deny', 'zdr': True})
        self.assertEqual(corpo['reasoning'], {'effort': 'high'})
        g = Geracao.objects.get()
        self.assertEqual((g.origem, g.usuario), (f'sintese:{e.pk}:mapear', self.ana))

    def test_modo_json_schema(self):
        simulado = self.simular(OK)
        llm.chamar(self.execucao(), 'consolidar', ['x'], Resumo, [0])
        formato = self.corpo(simulado)['response_format']
        self.assertEqual((formato['type'], formato['json_schema']['strict']), ('json_schema', True))
        self.assertEqual([m['role'] for m in self.corpo(simulado)['messages']], ['system', 'user'])

    def test_usa_o_retrato_mesmo_com_o_perfil_editado(self):
        simulado = self.simular(OK)
        e = self.execucao()
        Perfil.objects.filter(chave='sintese-mapear').update(prompt_sistema='Prompt novo.')
        llm.chamar(e, 'mapear', ['x'], Resumo, [0])
        self.assertIn('Fidelidade absoluta', self.corpo(simulado)['messages'][0]['content'])

    def test_minimiza_o_texto(self):
        simulado = self.simular(OK)
        llm.chamar(self.execucao(), 'mapear', ['O réu, CPF 111.444.777-35, contato fulano@exemplo.com.'], Resumo, [0])
        enviado = self.corpo(simulado)['messages'][-1]['content']
        self.assertEqual(enviado, 'O réu, CPF [DOCUMENTO], contato [E-MAIL].')

    def test_nova_tentativa_mostrando_o_erro(self):
        simulado = self.simular(resposta('isto não é JSON'), resposta({'tipo': 'sentenca', 'texto': 'x'}), OK)
        r = llm.chamar(self.execucao(), 'mapear', ['x'], Resumo, [0])
        self.assertEqual((len(r.geracoes), simulado.call_count), (3, 3))
        ultima = self.corpo(simulado, 2)['messages']
        self.assertEqual(ultima[-2], {'role': 'assistant', 'content': json.dumps({'tipo': 'sentenca', 'texto': 'x'})})
        self.assertIn("'sentenca' não é um dos valores", ultima[-1]['content'])

    def test_desiste_depois_das_tentativas(self):
        self.simular(resposta(''), resposta('', motivo='length'), resposta('{}'))
        with self.assertRaisesMessage(llm.ErroDeEsquema, 'faltam os campos'):
            llm.chamar(self.execucao(), 'mapear', ['x'], Resumo, [0])
        self.assertEqual(Geracao.objects.count(), 3)

    def test_json_entre_crases(self):
        self.simular(resposta('```json\n{"tipo": "peticao", "texto": "t"}\n```'))
        self.assertEqual(llm.chamar(self.execucao(), 'mapear', ['x'], Resumo, [0]).dados.tipo, 'peticao')


class Sigilo(BaseLLM):
    def test_acima_do_teto_nao_sai(self):
        simulado = self.simular(OK)
        Perfil.objects.filter(chave='sintese-mapear').update(somente_zdr=False)
        e = self.execucao()  # teto 0: um perfil sem ZDR
        for niveis in ([1], [None], [0, 2]):
            with self.subTest(niveis=niveis), self.assertRaises(llm.EnvioBloqueado):
                llm.chamar(e, 'mapear', ['x'], Resumo, niveis)
        simulado.assert_not_called()
        llm.chamar(e, 'mapear', ['x'], Resumo, [0])
        self.assertEqual(simulado.call_count, 1)

    def test_nivel_ausente_nunca_sai(self):
        self.simular(OK)
        with self.assertRaises(llm.EnvioBloqueado):
            llm.chamar(self.execucao(), 'mapear', ['x'], Resumo, [None])


class Orcamento(BaseLLM):
    def test_teto_da_execucao(self):
        simulado = self.simular(OK)
        e = self.execucao()
        Geracao.objects.create(origem=f'sintese:{e.pk}:mapear', modelo_solicitado=QWEN, custo=Decimal('0.9999'))
        with self.assertRaisesMessage(llm.OrcamentoEsgotado, 'por execução'):
            llm.chamar(e, 'consolidar', ['x'], Resumo, [0])
        simulado.assert_not_called()

    def test_teto_do_mes(self):
        simulado = self.simular(OK)
        Geracao.objects.create(usuario=self.ana, origem='sintese:999:mapear', modelo_solicitado=QWEN, custo=Decimal('20'))
        with self.assertRaisesMessage(llm.OrcamentoEsgotado, 'mensal'):
            llm.chamar(self.execucao(), 'mapear', ['x'], Resumo, [0])
        simulado.assert_not_called()

    def test_outro_usuario_nao_conta(self):
        Geracao.objects.create(usuario=self.beto, origem='sintese:999:mapear', modelo_solicitado=QWEN, custo=Decimal('50'))
        simulado = self.simular(OK)
        llm.chamar(self.execucao(), 'mapear', ['x'], Resumo, [0])  # sem OrcamentoEsgotado
        simulado.assert_called_once()


class Erros(BaseLLM):
    def test_limite_de_requisicoes_e_transitorio(self):
        self.simular(cliente.ErroOpenRouter('Rate limit exceeded', 429))
        with self.assertRaises(llm.ErroTransitorio):
            llm.chamar(self.execucao(), 'mapear', ['x'], Resumo, [0])

    def test_conexao_e_transitorio(self):
        self.simular(cliente.ErroOpenRouter('Falha de conexão com o OpenRouter (TimeoutError).'))
        with self.assertRaises(llm.ErroTransitorio):
            llm.chamar(self.execucao(), 'mapear', ['x'], Resumo, [0])

    def test_sem_provedor_zdr_e_configuracao(self):
        self.simular(cliente.ErroOpenRouter('No endpoints found matching your data policy', '404'))
        with self.assertRaisesMessage(llm.ConfiguracaoInvalida, 'política de dados'):
            llm.chamar(self.execucao(), 'mapear', ['x'], Resumo, [0])

    def test_modelo_bloqueado_depois_de_fixado(self):
        simulado = self.simular(OK)
        e = self.execucao()
        Modelo.objects.filter(identificador=QWEN).update(habilitado=False)
        with self.assertRaises(llm.ConfiguracaoInvalida):
            llm.chamar(e, 'mapear', ['x'], Resumo, [0])
        simulado.assert_not_called()
