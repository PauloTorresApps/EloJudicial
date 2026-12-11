"""Avaliação com casos sintéticos (planos/sintese.md, S11; sintese/docs/0034), sem chamar o modelo."""
import tempfile
from io import StringIO
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.db import transaction

from judicial.mni.comum import normalizar_numero_processo
from judicial.models import Processo
from sintese import avaliar, fonte, llm
from sintese import execucao as fluxo
from sintese import perspectiva as ponto_de_vista
from sintese.models import Execucao, VersaoSintese
from sintese.tests.test_llm import BaseLLM

Estado = Execucao.Estado
REGRAS_DA_PREPARACAO = {'peca_essencial_indisponivel', 'decisao_nao_ingerida', 'bloqueado_por_sigilo'}


def caso(nome):
    return avaliar.ler(avaliar.PASTA_SINTETICOS / nome)


class Formato(BaseLLM):
    def test_os_casos_seguem_o_formato(self):
        casos = avaliar.casos()
        self.assertGreaterEqual(len(casos), 8)  # S11: pelo menos 8 casos sintéticos
        self.assertEqual(len({c.numero for c in casos}), len(casos))
        for c in casos:
            with self.subTest(caso=c.arquivo):
                self.assertEqual(normalizar_numero_processo(c.numero_formatado), c.numero)
                self.assertTrue(c.numero.endswith(avaliar.ORIGEM_FICTICIA))
        self.assertIn('lote sem a sentença', ' '.join(c.descricao.lower() for c in casos))

    def test_digito_verificador(self):
        # número real conhecido do desenvolvimento (formato e DV válidos)
        self.assertEqual(avaliar.digito_verificador(('5000976', '2013', '8', '27', '2733')), '87')

    def test_numero_invalido_ou_de_origem_real_e_recusado(self):
        original = (avaliar.PASTA_SINTETICOS / '02-lote-sem-a-sentenca.toml').read_text(encoding='utf-8')
        for errado, motivo in (('0000002-80.2024.8.27.9999', 'dígito verificador'),
                               ('5000976-87.2013.8.27.2733', 'origem 9999')):
            with self.subTest(numero=errado), tempfile.TemporaryDirectory() as pasta:
                arquivo = Path(pasta) / 'x.toml'
                arquivo.write_text(original.replace('0000002-79.2024.8.27.9999', errado), encoding='utf-8')
                with self.assertRaisesMessage(avaliar.CasoInvalido, motivo):
                    avaliar.ler(arquivo)


class Preparacao(BaseLLM):
    """Cada caso gravado e preparado (sem o modelo): o que o gabarito diz da preparação tem de valer."""

    def preparar(self, c):
        dono = avaliar.usuario()
        processo_id = avaliar.gravar(c, dono)
        escolhida = ponto_de_vista.escolher(fonte.partes(dono, processo_id), c.perspectiva)
        with transaction.atomic():
            e, _ = fluxo.nova_execucao(dono, processo_id, escolhida)
            llm.fixar_perfis(e)
        return fluxo.preparar(e)

    def test_fases_estado_e_alertas_da_preparacao(self):
        for c in avaliar.casos():
            with self.subTest(caso=c.arquivo):
                e = self.preparar(c)
                g = c.gabarito
                esperado = Estado.FALHOU if g.get('estado') == 'falhou' else Estado.PREPARADA
                self.assertEqual(e.estado, esperado)
                if 'fases' in g:
                    self.assertEqual(list(e.fases.order_by('ordem').values_list('tipo', flat=True)), g['fases'])
                regras = set(e.alertas.values_list('regra', flat=True))
                for regra in REGRAS_DA_PREPARACAO & set(g.get('alertas', [])):
                    self.assertIn(regra, regras)
                for regra in REGRAS_DA_PREPARACAO & set(g.get('sem_alertas', [])):
                    self.assertNotIn(regra, regras)
                self.assertFalse(regras & {'integridade_divergente', 'numeracao_mudou', 'sigilo_nao_informado'})

    def test_gravar_de_novo_nao_cria_outro_lote(self):
        c = caso('01-acao-penal-condenacao.toml')
        dono = avaliar.usuario()
        primeiro = avaliar.gravar(c, dono)
        self.assertEqual(avaliar.gravar(c, dono), primeiro)
        processo = Processo.objects.get(pk=primeiro)
        self.assertEqual(processo.documentos.count(), 8)
        self.assertEqual(fonte.ler(dono, primeiro).documento('sint0000001e008d1').evento, 8)
        from ingestao.models import LoteIngestao
        self.assertEqual(LoteIngestao.objects.filter(usuario=dono).count(), 1)

    def test_usuario_da_avaliacao_nao_entra_no_sistema(self):
        u = avaliar.usuario()
        self.assertFalse(u.is_active)
        self.assertFalse(u.has_usable_password())
        self.assertEqual(avaliar.usuario(), u)


class Conferencia(BaseLLM):
    def execucao(self, c, estado, markdown=''):
        dono = avaliar.usuario()
        processo_id = avaliar.gravar(c, dono)
        with transaction.atomic():
            e, _ = fluxo.nova_execucao(dono, processo_id)
            llm.fixar_perfis(e)
        e = fluxo.preparar(e)
        if e.estado != estado:
            Execucao.objects.filter(pk=e.pk).update(estado=estado, escore=90)
            e.refresh_from_db()
        if markdown:
            VersaoSintese.objects.create(execucao=e, numero=1, markdown=markdown, origem='gerada')
        return e

    def test_lote_sem_a_sentenca_confere(self):
        c = caso('02-lote-sem-a-sentenca.toml')
        r = avaliar.conferir(c, self.execucao(c, Estado.FALHOU))
        self.assertTrue(r.ok, r.falhas)
        self.assertEqual(r.conferidos, 2)

    def test_trechos_esperados_e_proibidos(self):
        c = caso('06-documento-acima-do-teto-de-sigilo.toml')
        e = self.execucao(c, Estado.CONSOLIDADA, 'Medidas deferidas: afastamento e 300 metros. Depois, prorrogadas.')
        r = avaliar.conferir(c, e)
        self.assertTrue(r.ok, r.falhas)
        r = avaliar.conferir(c, self.execucao(c, Estado.CONSOLIDADA, 'Encaminhada ao CAPS. Medidas de 300 metros.'))
        self.assertFalse(r.ok)
        self.assertIn("síntese: falta 'prorrog'", r.falhas)
        self.assertIn("síntese: não devia ter 'CAPS' ou 'ansiedade' ou 'recados'", r.falhas)
        self.assertEqual(r.abaixo_do_limiar, ['acerto 67% abaixo de 80%'])  # 4 de 6: estado, alerta, fases, 2 esperados, 1 proibido

    def test_sem_execucao_e_em_andamento(self):
        c = caso('01-acao-penal-condenacao.toml')
        self.assertFalse(avaliar.conferir(c, None).ok)
        e = self.execucao(c, Estado.MAPEANDO)
        r = avaliar.conferir(c, e)
        self.assertEqual(r.falhas, [f'a execução #{e.pk} ainda está em andamento (Analisando as peças)'])

    def test_citacao_inexistente_reprova_e_entra_na_calibracao(self):
        c = caso('06-documento-acima-do-teto-de-sigilo.toml')
        e = self.execucao(c, Estado.CONSOLIDADA, '300 metros; prorrogadas.')
        e.alertas.create(regra='citacao_inexistente', nivel='erro', documentos=[], mensagem='x')
        r = avaliar.conferir(c, e)
        self.assertEqual(r.abaixo_do_limiar, ['1 citação(ões) inexistente(s)'])
        [citacoes, escore, acerto] = avaliar.calibracao([r], avaliar.limiares())
        self.assertEqual((citacoes['passam'], citacoes['casos']), (0, 1))
        self.assertEqual((escore['valores'], escore['passam']), ([90], 1))
        self.assertEqual(acerto['valores'], [1.0])


class Comando(BaseLLM):
    def rodar(self, *args, resposta='n'):
        saida = StringIO()
        codigo = 0
        with mock.patch('builtins.input', return_value=resposta) as pergunta, \
                self.captureOnCommitCallbacks(execute=True):
            try:
                call_command('avaliar_sintese', *args, stdout=saida)
            except SystemExit as exc:
                codigo = exc.code
        self.pergunta = pergunta
        return codigo, saida.getvalue()

    def caminhos(self, *nomes):
        return [str(avaliar.PASTA_SINTETICOS / n) for n in nomes]

    def test_sem_execucoes_sai_com_erro(self):
        codigo, saida = self.rodar(*self.caminhos('01-acao-penal-condenacao.toml'))
        self.assertEqual(codigo, 1)
        self.assertIn('nenhuma execução do caso', saida)
        self.assertIn('0 de 1 caso(s) conferem', saida)

    def test_gerar_sem_aprovar_nao_gasta(self):
        simulado = self.simular()
        codigo, saida = self.rodar('--gerar', *self.caminhos('01-acao-penal-condenacao.toml',
                                                             '02-lote-sem-a-sentenca.toml'))
        simulado.assert_not_called()
        self.pergunta.assert_called_once()
        self.assertIn('Total estimado (para mais): US$', saida)
        self.assertIn('nada foi gasto', saida)
        self.assertIn('terminou na preparação (falhou), sem custo', saida)
        estados = dict(Execucao.objects.values_list('sintese__processo__numero', 'estado'))
        self.assertEqual(estados, {'00000019420248279999': Estado.DESCARTADA, '00000027920248279999': Estado.FALHOU})
        # o caso do lote sem a sentença confere; o outro não tem execução avaliável
        self.assertEqual(codigo, 1)
        self.assertIn('[ok]', saida)
        self.assertIn('nenhuma execução do caso', saida)
        self.assertIn('Perfis avaliados:', saida)
        self.assertIn(llm.hash_do_retrato(Execucao.objects.filter(estado=Estado.FALHOU).get().perfis['narrar'])[:12],
                      saida)

    def test_so_o_caso_que_confere_sai_com_zero(self):
        self.rodar('--gerar', *self.caminhos('02-lote-sem-a-sentenca.toml'))
        codigo, saida = self.rodar('--json', *self.caminhos('02-lote-sem-a-sentenca.toml'))
        self.assertEqual(codigo, 0)
        self.assertIn('"ok": true', saida)
        self.assertIn('"hash":', saida)
