"""Módulo OpenRouter: cliente, catálogo, perfis e administração, com a API simulada (nada sai da máquina)."""
import io
import json
import urllib.error
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from openrouter import catalogo, cliente, servico
from openrouter.models import Geracao, Modelo, ModeloReserva, Perfil

CHAVE = 'sk-or-teste'

MODELOS = {'data': [
    {
        'id': 'openai/gpt-4o', 'canonical_slug': 'openai/gpt-4o-2024', 'name': 'GPT-4o', 'description': 'Modelo.',
        'context_length': 128000, 'created': 1715558400,
        'architecture': {'modality': 'text+image->text', 'input_modalities': ['text', 'image'],
                         'output_modalities': ['text']},
        'pricing': {'prompt': '0.0000025', 'completion': '0.00001', 'request': '0', 'image': '0'},
        'top_provider': {'context_length': 128000, 'max_completion_tokens': 16384, 'is_moderated': True},
        'supported_parameters': ['temperature', 'max_tokens', 'response_format'],
        'expiration_date': None,
    },
    {
        'id': 'meta-llama/llama-3.3-70b-instruct:free', 'name': 'Llama 3.3 70B (free)', 'context_length': 65536,
        'architecture': {'modality': 'text->text'}, 'pricing': {'prompt': '0', 'completion': '0'},
        'top_provider': {}, 'supported_parameters': ['temperature'],
    },
    {
        'id': 'openrouter/auto', 'name': 'Auto Router', 'context_length': 2000000,
        'pricing': {'prompt': '-1', 'completion': '-1'}, 'expiration_date': '2027-01-31',
    },
]}
EMBEDDINGS = {'data': [{'id': 'openai/text-embedding-3-small', 'name': 'Text Embedding 3 Small',
                        'architecture': {'modality': 'text->embeddings'},
                        'pricing': {'prompt': '0.00000002', 'completion': '0'}}]}
ENDPOINTS = {'data': {'id': 'openai/gpt-4o', 'endpoints': [
    {'name': 'OpenAI | openai/gpt-4o', 'provider_name': 'OpenAI', 'tag': 'openai', 'context_length': 128000,
     'max_completion_tokens': 16384, 'pricing': {'prompt': '0.0000025', 'completion': '0.00001'},
     'quantization': 'unknown', 'uptime_last_30m': 99.5, 'status': 0, 'supported_parameters': ['temperature']},
    {'name': 'Azure | openai/gpt-4o', 'provider_name': 'Azure', 'tag': 'azure', 'context_length': 128000,
     'pricing': {'prompt': '0.0000025', 'completion': '0.00001'}, 'uptime_last_30m': None},
]}}
CHAT = {
    'id': 'gen-123', 'model': 'openai/gpt-4o', 'provider': 'OpenAI',
    'choices': [{'message': {'role': 'assistant', 'content': 'ok'}, 'finish_reason': 'stop'}],
    'usage': {'prompt_tokens': 20, 'completion_tokens': 1, 'total_tokens': 21, 'cost': 0.00006,
              'completion_tokens_details': {'reasoning_tokens': 0}},
}
CHAVE_INFO = {'data': {'label': 'sk-or-v1-abc...123', 'limit': 50, 'limit_reset': 'monthly', 'limit_remaining': 37.5,
                       'usage': 12.5, 'usage_daily': 0.5, 'usage_weekly': 2, 'usage_monthly': 12.5,
                       'is_free_tier': False}}
GERACAO = {'data': {'id': 'gen-123', 'model': 'openai/gpt-4o', 'provider_name': 'Azure', 'total_cost': 0.00007,
                    'native_tokens_prompt': 22, 'native_tokens_completion': 2, 'native_tokens_reasoning': 0,
                    'finish_reason': 'stop'}}


class _Resposta(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _json(dados):
    return _Resposta(json.dumps(dados).encode())


def _erro_http(codigo, mensagem):
    return urllib.error.HTTPError('https://openrouter.ai', codigo, mensagem, {},
                                  io.BytesIO(json.dumps({'error': {'code': codigo, 'message': mensagem}}).encode()))


def api(rotas):
    """urlopen simulado: escolhe a resposta pelo caminho (o mais longo que casar) e guarda as requisições."""
    pedidos = []

    def urlopen(requisicao, timeout=None):
        pedidos.append(requisicao)
        caminho = requisicao.full_url.split('/api/v1', 1)[1].split('?', 1)[0]
        resposta = rotas[max((r for r in rotas if caminho.startswith(r)), key=len)]
        if isinstance(resposta, Exception):
            raise resposta
        return _json(resposta)

    return mock.patch('urllib.request.urlopen', side_effect=urlopen), pedidos


def _corpo(requisicao):
    return json.loads(requisicao.data)


@override_settings(OPENROUTER_API_KEY=CHAVE)
class ClienteTests(TestCase):
    def test_autentica_e_identifica_o_aplicativo(self):
        simulado, pedidos = api({'/key': CHAVE_INFO})
        with simulado:
            self.assertEqual(cliente.chave_atual()['limit'], 50)
        cabecalhos = dict(pedidos[0].header_items())
        self.assertEqual(cabecalhos['Authorization'], f'Bearer {CHAVE}')
        self.assertEqual(cabecalhos['X-title'], 'EloJudicial')
        self.assertEqual(pedidos[0].full_url, 'https://openrouter.ai/api/v1/key')

    @override_settings(OPENROUTER_API_KEY='')
    def test_sem_chave_nao_faz_requisicao(self):
        with mock.patch('urllib.request.urlopen') as urlopen, self.assertRaises(cliente.ChaveAusente):
            cliente.listar_modelos()
        urlopen.assert_not_called()

    def test_erro_http_traz_a_mensagem_do_openrouter(self):
        simulado, _ = api({'/chat/completions': _erro_http(402, 'Insufficient credits')})
        with simulado, self.assertRaises(cliente.ErroOpenRouter) as ctx:
            cliente.completar_chat({'model': 'x', 'messages': []})
        self.assertEqual(ctx.exception.status, 402)
        self.assertIn('Insufficient credits', str(ctx.exception))

    def test_erro_do_provedor_com_http_200(self):
        simulado, _ = api({'/chat/completions': {'error': {'code': 502, 'message': 'Provider returned error'}}})
        with simulado, self.assertRaises(cliente.ErroOpenRouter) as ctx:
            cliente.completar_chat({'model': 'x', 'messages': []})
        self.assertEqual(ctx.exception.status, 502)

    def test_falha_de_conexao(self):
        simulado, _ = api({'/models': urllib.error.URLError('sem rede')})
        with simulado, self.assertRaises(cliente.ErroOpenRouter):
            cliente.listar_modelos()

    def test_creditos_usam_a_chave_de_gestao(self):
        with self.assertRaises(cliente.ChaveAusente):
            cliente.creditos()
        simulado, pedidos = api({'/credits': {'data': {'total_credits': 100, 'total_usage': 25}}})
        with override_settings(OPENROUTER_CHAVE_GESTAO='sk-or-gestao'), simulado:
            self.assertEqual(cliente.creditos()['total_credits'], 100)
        self.assertEqual(dict(pedidos[0].header_items())['Authorization'], 'Bearer sk-or-gestao')

    def test_endpoints_do_modelo_e_geracao(self):
        simulado, pedidos = api({'/models': ENDPOINTS, '/generation': GERACAO})
        with simulado:
            cliente.endpoints_do_modelo('openai/gpt-4o')
            cliente.geracao('gen-123')
        self.assertTrue(pedidos[0].full_url.endswith('/models/openai/gpt-4o/endpoints'))
        self.assertTrue(pedidos[1].full_url.endswith('/generation?id=gen-123'))


@override_settings(OPENROUTER_API_KEY=CHAVE)
class CatalogoTests(TestCase):
    def sincronizar(self, modelos=MODELOS, embeddings=EMBEDDINGS):
        simulado, _ = api({'/models': modelos, '/embeddings/models': embeddings})
        with simulado:
            return catalogo.sincronizar_modelos()

    def test_copia_o_catalogo(self):
        resultado = self.sincronizar()
        self.assertEqual((resultado.novos, resultado.atualizados, resultado.retirados), (4, 0, 0))
        gpt = Modelo.objects.get(identificador='openai/gpt-4o')
        self.assertEqual(gpt.preco_entrada, Decimal('0.0000025'))
        self.assertEqual((gpt.contexto, gpt.max_tokens_saida, gpt.moderado), (128000, 16384, True))
        self.assertEqual(gpt.modalidades_entrada, ['text', 'image'])
        self.assertFalse(gpt.habilitado)  # liberar é decisão da administração
        self.assertEqual(list(Modelo.objects.gratuitos().values_list('identificador', flat=True)),
                         ['meta-llama/llama-3.3-70b-instruct:free'])
        auto = Modelo.objects.get(identificador='openrouter/auto')
        self.assertIsNone(auto.preco_entrada)  # preço variável (-1)
        self.assertEqual(str(auto.expira_em), '2027-01-31')
        self.assertEqual(Modelo.objects.get(identificador='openai/text-embedding-3-small').modalidade,
                         'text->embeddings')

    def test_atualiza_e_marca_os_que_sairam_sem_mexer_na_liberacao(self):
        self.sincronizar()
        gpt = Modelo.objects.get(identificador='openai/gpt-4o')
        gpt.habilitado = True
        gpt.save()
        Perfil.objects.create(chave='resumo', modelo=gpt)
        menos = {'data': [{**MODELOS['data'][1], 'name': 'Llama novo'}]}
        resultado = self.sincronizar(menos, cliente.ErroOpenRouter('fora', 404))
        self.assertEqual((resultado.novos, resultado.atualizados, resultado.retirados), (0, 1, 3))
        self.assertEqual(resultado.perfis_afetados, ['resumo'])
        gpt.refresh_from_db()
        self.assertEqual((gpt.disponivel, gpt.habilitado), (False, True))
        self.assertEqual(Modelo.objects.get(identificador__endswith=':free').nome, 'Llama novo')

    def test_provedores_do_modelo(self):
        self.sincronizar()
        gpt = Modelo.objects.get(identificador='openai/gpt-4o')
        simulado, _ = api({'/models': ENDPOINTS})
        with simulado:
            catalogo.atualizar_provedores(gpt)
        gpt.refresh_from_db()
        self.assertEqual([p['provider_name'] for p in gpt.provedores], ['OpenAI', 'Azure'])
        self.assertIsNotNone(gpt.provedores_atualizados_em)


@override_settings(OPENROUTER_API_KEY=CHAVE)
class ServicoTests(TestCase):
    def setUp(self):
        self.gpt = Modelo.objects.create(identificador='openai/gpt-4o', nome='GPT-4o', habilitado=True)
        self.claude = Modelo.objects.create(identificador='anthropic/claude-sonnet', nome='Claude', habilitado=True)
        self.bloqueado = Modelo.objects.create(identificador='x/bloqueado', nome='Bloqueado')
        self.perfil = Perfil.objects.create(chave='resumo', modelo=self.gpt, prompt_sistema='Seja breve.',
                                            temperatura=Decimal('0.2'), max_tokens=500,
                                            parametros_extras={'top_p': 0.9})
        ModeloReserva.objects.create(perfil=self.perfil, modelo=self.claude, ordem=1)
        ModeloReserva.objects.create(perfil=self.perfil, modelo=self.bloqueado, ordem=2)

    def test_monta_a_requisicao_pelo_perfil(self):
        simulado, pedidos = api({'/chat/completions': CHAT})
        with simulado:
            resposta = servico.completar('resumo', 'Resuma.', response_format={'type': 'json_object'})
        corpo = _corpo(pedidos[0])
        self.assertEqual(corpo['model'], 'openai/gpt-4o')
        self.assertEqual(corpo['models'], ['openai/gpt-4o', 'anthropic/claude-sonnet'])  # sem o bloqueado
        self.assertEqual(corpo['messages'], [{'role': 'system', 'content': 'Seja breve.'},
                                             {'role': 'user', 'content': 'Resuma.'}])
        self.assertEqual((corpo['temperature'], corpo['max_tokens'], corpo['top_p']), (0.2, 500, 0.9))
        self.assertEqual(corpo['provider'], {'data_collection': 'deny'})  # padrão: dados de processos
        self.assertEqual(corpo['response_format'], {'type': 'json_object'})
        self.assertEqual(resposta.texto, 'ok')

    def test_registra_a_geracao_sem_o_conteudo(self):
        usuario = get_user_model().objects.create_user('ana', password='x')
        simulado, _ = api({'/chat/completions': CHAT})
        with simulado:
            servico.completar(self.perfil, 'segredo do processo', usuario=usuario, origem='teste')
        g = Geracao.objects.get()
        self.assertEqual((g.id_geracao, g.modelo_usado, g.provedor, g.tokens_entrada, g.tokens_saida),
                         ('gen-123', 'openai/gpt-4o', 'OpenAI', 20, 1))
        self.assertEqual(g.custo, Decimal('0.00006000'))
        self.assertEqual((g.usuario, g.origem, g.motivo_fim, g.sucesso), (usuario, 'teste', 'stop', True))
        self.assertNotIn('segredo', json.dumps([str(v) for v in vars(g).values()]))

    def test_falha_tambem_e_registrada(self):
        simulado, _ = api({'/chat/completions': _erro_http(429, 'Rate limit exceeded')})
        with simulado, self.assertRaises(cliente.ErroOpenRouter):
            servico.completar('resumo', 'x')
        g = Geracao.objects.get()
        self.assertFalse(g.sucesso)
        self.assertIn('Rate limit', g.erro)

    def test_perfil_que_nao_pode_ser_usado(self):
        with mock.patch('urllib.request.urlopen') as urlopen:
            with self.assertRaises(servico.PerfilIndisponivel):
                servico.completar('inexistente', 'x')
            self.gpt.habilitado = False
            self.gpt.save()
            with self.assertRaises(servico.PerfilIndisponivel):
                servico.completar('resumo', 'x')
            self.gpt.habilitado = True
            self.gpt.save()
            self.perfil.ativo = False
            self.perfil.save()
            with self.assertRaises(servico.PerfilIndisponivel):
                servico.completar('resumo', 'x')
        urlopen.assert_not_called()

    def test_validacao_do_perfil(self):
        from django.core.exceptions import ValidationError
        self.perfil.parametros_extras = {'top_p': 0.9, 'model': 'outro/modelo'}
        with self.assertRaisesMessage(ValidationError, 'model'):
            self.perfil.full_clean()
        self.perfil.parametros_extras = [1]
        with self.assertRaises(ValidationError):
            self.perfil.full_clean()
        with self.assertRaisesMessage(ValidationError, 'modelo principal'):
            ModeloReserva(perfil=self.perfil, modelo=self.gpt).clean()

    def test_preferencias_de_provedor(self):
        self.perfil.ordenar_provedores = 'price'
        self.perfil.ordem_provedores = 'azure, openai'
        self.perfil.ignorar_provedores = 'deepinfra'
        self.perfil.permitir_outros_provedores = False
        self.perfil.somente_zdr = True
        self.assertEqual(self.perfil.preferencias_de_provedor(), {
            'sort': 'price', 'order': ['azure', 'openai'], 'ignore': ['deepinfra'], 'allow_fallbacks': False,
            'data_collection': 'deny', 'zdr': True})

    def test_retrato_congela_a_configuracao(self):
        """openrouter/docs/0003: editar o perfil depois do retrato não muda as chamadas feitas com ele."""
        r = servico.retrato('resumo')
        self.assertEqual((r['modelo'], r['reservas'], r['prompt_sistema']),
                         ('openai/gpt-4o', ['anthropic/claude-sonnet'], 'Seja breve.'))
        self.perfil.prompt_sistema = 'Seja prolixo.'
        self.perfil.save()
        simulado, pedidos = api({'/chat/completions': CHAT})
        with simulado:
            servico.completar(r, 'Resuma.')
        self.assertEqual(_corpo(pedidos[0])['messages'][0]['content'], 'Seja breve.')
        self.assertEqual(Geracao.objects.get().perfil, self.perfil)
        self.assertEqual(json.loads(json.dumps(r)), r)  # serializável

    def test_hash_do_retrato(self):
        antes = servico.hash_do_retrato(servico.retrato('resumo'))
        self.assertEqual(antes, servico.hash_do_retrato(servico.retrato('resumo')))
        self.perfil.prompt_sistema = 'Outro.'
        self.perfil.save()
        self.assertNotEqual(antes, servico.hash_do_retrato(servico.retrato('resumo')))

    def test_retrato_com_modelo_bloqueado_depois(self):
        r = servico.retrato('resumo')
        self.gpt.habilitado = False
        self.gpt.save()
        with mock.patch('urllib.request.urlopen') as urlopen, self.assertRaises(servico.PerfilIndisponivel):
            servico.completar(r, 'x')
        urlopen.assert_not_called()

    def test_retrato_de_perfil_apagado(self):
        r = servico.retrato('resumo')
        self.perfil.delete()
        simulado, _ = api({'/chat/completions': CHAT})
        with simulado:
            servico.completar(r, 'x')
        self.assertIsNone(Geracao.objects.get().perfil)

    def test_atualizar_estatisticas(self):
        g = Geracao.objects.create(perfil=self.perfil, id_geracao='gen-123', modelo_solicitado='openai/gpt-4o')
        simulado, _ = api({'/generation': GERACAO})
        with simulado:
            servico.atualizar_estatisticas(g)
        g.refresh_from_db()
        self.assertEqual((g.provedor, g.tokens_entrada, g.custo), ('Azure', 22, Decimal('0.00007000')))


@override_settings(OPENROUTER_API_KEY=CHAVE)
class AdminTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser('admin', 'admin@exemplo.com', 'x')
        self.client.force_login(self.admin)
        self.gpt = Modelo.objects.create(identificador='openai/gpt-4o', nome='GPT-4o', habilitado=True,
                                         preco_entrada=Decimal('0.0000025'), preco_saida=Decimal('0.00001'))
        self.perfil = Perfil.objects.create(chave='resumo', modelo=self.gpt)

    def _mensagens(self, resposta):
        return [str(m) for m in resposta.context['messages']]

    def test_paginas_abrem(self):
        g = Geracao.objects.create(perfil=self.perfil, modelo_solicitado='openai/gpt-4o', custo=Decimal('0.01'))
        for url in [reverse('admin:openrouter_modelo_changelist'), reverse('admin:openrouter_modelo_change',
                    args=[self.gpt.pk]), reverse('admin:openrouter_perfil_changelist'),
                    reverse('admin:openrouter_perfil_change', args=[self.perfil.pk]),
                    reverse('admin:openrouter_perfil_add'), reverse('admin:openrouter_geracao_changelist'),
                    reverse('admin:openrouter_geracao_change', args=[g.pk])]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertContains(self.client.get(reverse('admin:openrouter_modelo_changelist')), 'US$ 2,50')

    def test_sincronizar_pelo_admin(self):
        simulado, _ = api({'/models': MODELOS, '/embeddings/models': EMBEDDINGS})
        with simulado:
            resposta = self.client.get(reverse('admin:openrouter_modelo_sincronizar_catalogo'), follow=True)
        self.assertIn('Catálogo sincronizado', ' '.join(self._mensagens(resposta)))
        self.assertEqual(Modelo.objects.count(), 4)

    def test_situacao_da_conta(self):
        simulado, _ = api({'/key': CHAVE_INFO, '/credits': {'data': {'total_credits': 100, 'total_usage': 25}}})
        with override_settings(OPENROUTER_CHAVE_GESTAO='sk-or-gestao'), simulado:
            resposta = self.client.get(reverse('admin:openrouter_modelo_situacao_da_conta'), follow=True)
        texto = ' '.join(self._mensagens(resposta))
        self.assertIn('limite US$ 50,00 (monthly), restam US$ 37,50', texto)
        self.assertIn('saldo US$ 75,00', texto)

    def test_testar_perfil(self):
        simulado, _ = api({'/chat/completions': CHAT})
        with simulado:
            resposta = self.client.get(reverse('admin:openrouter_perfil_testar', args=[self.perfil.pk]), follow=True)
        self.assertIn('Resposta: "ok"', ' '.join(self._mensagens(resposta)))
        self.assertEqual(Geracao.objects.get().origem, 'admin:teste')

    def test_consultar_provedores(self):
        simulado, _ = api({'/models': ENDPOINTS})
        with simulado:
            resposta = self.client.get(reverse('admin:openrouter_modelo_consultar_provedores', args=[self.gpt.pk]),
                                       follow=True)
        self.assertContains(resposta, 'Azure')

    def test_modelo_nao_e_criado_nem_editado_a_mao(self):
        self.assertEqual(self.client.get(reverse('admin:openrouter_modelo_add')).status_code, 403)

    def test_comando_de_sincronizacao(self):
        simulado, _ = api({'/models': MODELOS, '/embeddings/models': EMBEDDINGS})
        saida = io.StringIO()
        with simulado:
            call_command('sincronizar_modelos_openrouter', stdout=saida)
        self.assertIn('3 modelos novos, 1 atualizados', saida.getvalue())
