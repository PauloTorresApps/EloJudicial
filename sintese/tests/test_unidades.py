"""Unidades de análise (planos/sintese.md, S2)."""
import hashlib

from django.conf import settings
from django.test import SimpleTestCase, override_settings

from ingestao.models import PaginaExtraida
from sintese import fonte, unidades
from sintese.comum import estimar_tokens
from sintese.models import UnidadeAnalise
from sintese.tests.test_fonte import DECISAO, INICIAL
from sintese.tests.test_retrato import BaseRetrato

PaginaSituacao, Metodo = PaginaExtraida.Situacao, PaginaExtraida.Metodo


def limites(**valores):
    return override_settings(SINTESE={**settings.SINTESE, 'UNIDADES': {**settings.SINTESE['UNIDADES'], **valores}})


def pagina(numero, caracteres):
    return fonte.Pagina(numero=numero, situacao='com_texto', texto='x' * caracteres, qualidade=1.0,
                        confianca=None, metodo='nativo')


class Faixas(SimpleTestCase):
    def numeros(self, grupos):
        return [[p.numero for p in g] for g in grupos]

    def test_cabe_inteiro(self):
        self.assertEqual(self.numeros(unidades.faixas([pagina(1, 30), pagina(2, 30)], 100, 1)), [[1, 2]])

    def test_divide_com_sobreposicao(self):
        paginas = [pagina(n, 30) for n in range(1, 6)]  # 10 tokens cada
        self.assertEqual(self.numeros(unidades.faixas(paginas, 30, 1)), [[1, 2, 3], [3, 4, 5]])
        self.assertEqual(self.numeros(unidades.faixas(paginas, 30, 0)), [[1, 2, 3], [4, 5]])

    def test_pagina_maior_que_o_limite_fica_sozinha(self):
        paginas = [pagina(1, 30), pagina(2, 300), pagina(3, 30)]
        self.assertEqual(self.numeros(unidades.faixas(paginas, 30, 1)), [[1], [2], [3]])


class Unidades(BaseRetrato):
    def com_paginas(self, id_documento, *paginas, sha=None):
        sha = sha or self.hash_do_tribunal(id_documento)
        evento = self.processo.documentos.get(id_documento=id_documento)
        arquivo = self.ingerir(self.ana, id_documento, sha=sha, evento=int(evento.id_movimento), sequencia=1)
        for n, (texto, situacao, metodo) in enumerate(paginas, start=1):
            PaginaExtraida.objects.create(arquivo=arquivo, numero=n, texto=texto, situacao=situacao, metodo=metodo,
                                          qualidade=1.0 if situacao == PaginaSituacao.COM_TEXTO else 0.0)
        return arquivo

    def unidades(self, execucao):
        return list(UnidadeAnalise.objects.filter(execucao=execucao))

    def test_documento_inteiro_numa_unidade(self):
        self.com_paginas(DECISAO, ('Decido.', 'com_texto', 'nativo'), ('', 'em_branco', 'nativo'))
        [u] = self.unidades(self.preparar())
        self.assertEqual((u.documento.id_documento, u.ordem, u.pagina_inicial, u.pagina_final, u.formal),
                         (DECISAO, 1, 1, 2, False))
        texto = unidades.montar_texto(fonte.paginas(self.ana, u.documento.arquivo_id))
        self.assertEqual(texto, '[página 1]\nDecido.\n\n[página 2]\n')
        self.assertEqual(u.sha256, hashlib.sha256(texto.encode()).hexdigest())
        self.assertEqual(u.tokens, estimar_tokens(texto))

    @limites(MAX_TOKENS=40, SOBREPOSICAO_PAGINAS=1)
    def test_documento_longo_em_faixas(self):
        self.com_paginas(DECISAO, *[('y' * 60, 'com_texto', 'nativo')] * 4)  # 20 tokens por página
        self.assertEqual([(u.ordem, u.pagina_inicial, u.pagina_final) for u in self.unidades(self.preparar())],
                         [(1, 1, 2), (2, 2, 3), (3, 3, 4)])

    def test_tipo_formal_nao_vai_a_llm(self):
        self.processo.documentos.filter(id_documento=DECISAO).update(descricao='Procuração')
        self.com_paginas(DECISAO, ('Outorgo poderes.', 'com_texto', 'nativo'))
        [u] = self.unidades(self.preparar())
        self.assertTrue(u.formal)

    def test_paginas_sem_texto_como_sinal(self):
        self.com_paginas(DECISAO, ('Decido.', 'com_texto', 'nativo'), ('', 'ilegivel', 'ocr_rapid'),
                         ('?', 'texto_ruim', 'ocr_tesseract'))
        [u] = self.unidades(self.preparar())
        self.assertEqual(u.paginas_sem_texto, 2)
        self.assertAlmostEqual(u.qualidade_media, 1 / 3)

    def test_sigiloso_e_nao_ingerido_nao_viram_unidades(self):
        self.com_paginas(INICIAL, ('Petição.', 'com_texto', 'nativo'))  # nível 1
        self.assertEqual(self.unidades(self.preparar(teto=0)), [])  # a decisão não foi ingerida
        self.assertEqual(len(self.unidades(self.preparar(teto=2))), 1)

    def test_idempotente(self):
        self.com_paginas(DECISAO, ('Decido.', 'com_texto', 'nativo'))
        e = self.preparar()
        unidades.montar_unidades(e)
        self.assertEqual(len(self.unidades(e)), 1)

    @limites(AUTOS_MIN_PAGINAS=3, AUTOS_FRACAO_OCR=0.5)
    def test_autos_digitalizados_so_detectados(self):
        self.com_paginas(DECISAO, ('a', 'com_texto', 'ocr_tesseract'), ('b', 'com_texto', 'ocr_rapid'),
                         ('c', 'com_texto', 'nativo'))
        e = self.preparar()
        self.assertEqual(self.alerta(e, 'bloco_nao_segmentado').documentos, [DECISAO])
        self.assertEqual(len(self.unidades(e)), 1)


class NaturezasBloqueantes(Unidades):
    """Sentença ou acórdão sem unidade de análise impede a síntese (sintese/dados/naturezas_bloqueantes.toml)."""

    def sentenca(self, **campos):
        self.processo.documentos.filter(id_documento=DECISAO).update(descricao='Sentença', **campos)

    def test_decisao_nao_ingerida_so_avisa(self):
        self.com_paginas(INICIAL, ('Petição.', 'com_texto', 'nativo'))
        self.assertEqual(self.preparar(teto=2).estado, 'preparada')

    def test_sentenca_nao_ingerida_bloqueia(self):
        self.sentenca()
        e = self.preparar(teto=2)
        self.assertEqual(e.estado, 'falhou')
        alerta = self.alerta(e, 'peca_essencial_indisponivel')
        self.assertEqual((alerta.nivel, alerta.documentos), ('erro', [DECISAO]))
        self.assertIn('não ingerida', alerta.mensagem)
        self.assertIn('não ingerida', e.transicoes.get(para='falhou').motivo)

    def test_sentenca_acima_do_teto_bloqueia(self):
        self.sentenca(nivel_sigilo=2)
        self.com_paginas(DECISAO, ('Julgo procedente.', 'com_texto', 'nativo'))
        e = self.preparar(teto=1)
        self.assertEqual(e.estado, 'falhou')
        self.assertIn('acima do teto de sigilo', self.alerta(e, 'peca_essencial_indisponivel').mensagem)

    def test_sentenca_sem_texto_bloqueia(self):
        self.sentenca()
        self.ingerir(self.ana, DECISAO, situacao='sem_texto', sha=self.hash_do_tribunal(DECISAO), evento=2,
                     sequencia=1)
        e = self.preparar(teto=2)
        self.assertEqual(e.estado, 'falhou')
        self.assertIn('sem texto', self.alerta(e, 'peca_essencial_indisponivel').mensagem)

    def test_sentenca_com_texto_segue(self):
        self.sentenca()
        self.com_paginas(DECISAO, ('Julgo procedente.', 'com_texto', 'nativo'))
        self.assertEqual(self.preparar(teto=2).estado, 'preparada')
