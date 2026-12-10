"""Olhadinha, perguntas 1 a 4 (planos/olhadinha.md, E5)."""
import re

from django.urls import reverse

from sintese import olhadinha
from sintese.models import Execucao
from sintese.tests.test_consolidacao import (AUDIENCIA_INSTRUCAO, TEXTO_AUDIENCIA, TEXTO_DECISAO, BaseConsolidacao,
                                             delta, efeito, item, narrativa)
from sintese.tests.test_fonte import DECISAO, INICIAL
from sintese.tests.test_vinculos import peca, residuo

LINHA = re.compile(r'^- ')


def secao(texto, numero):
    """As linhas da pergunta `numero` (até a próxima pergunta)."""
    blocos = re.split(r'^### ', texto, flags=re.M)
    return next(b for b in blocos if b.startswith(f'{numero}.')).strip().splitlines()[1:]


class Quadro(BaseConsolidacao):
    def test_toda_linha_cita_ou_diz_que_nao_localizou(self):
        e, _ = self.uma_fase(delta([item(situacao='deferido')]), narrativa())
        quadro = olhadinha.markdown(e)
        linhas = [l for l in quadro.splitlines() if LINHA.match(l)]
        self.assertTrue(linhas)
        for linha in linhas:
            with self.subTest(linha=linha):
                self.assertTrue(linha.endswith(']') or linha.endswith('Não foi possível localizar o documento.'))
        self.assertIn(f'[doc:{DECISAO}]', quadro)

    def test_perguntas_1_a_4(self):
        diligencia = {**item('pedido-diligencia', 'pendente'), 'descricao': 'Diligência'}
        e, _ = self.uma_fase(delta([item(situacao='deferido'), diligencia]), narrativa())
        quadro = olhadinha.markdown(e)
        pe = '\n'.join(secao(quadro, 1))
        self.assertIn('Fase atual:', pe)
        self.assertIn('processo em andamento', pe)
        self.assertIn('Último ato relevante: decisão/despacho do evento 2.1, em 08/10/2025, resultado: deferido', pe)
        self.assertIn('**deferido**: Liberdade provisória (defesa)', '\n'.join(secao(quadro, 2)))
        self.assertIn('**vigente**: ', '\n'.join(secao(quadro, 2)))  # a decisão continua valendo
        self.assertIn('**pendente**: Diligência (defesa)', '\n'.join(secao(quadro, 3)))
        mudou = '\n'.join(secao(quadro, 4))
        self.assertIn('Na fase 1', mudou)
        self.assertIn('Novo: Diligência (**pendente**)', mudou)

    def test_ate_cinco_por_pergunta(self):
        itens = [item(f'pedido-{n}', 'pendente') for n in range(7)]
        e, _ = self.uma_fase(delta(itens), narrativa())
        pendente = secao(olhadinha.markdown(e), 3)
        self.assertEqual(len([l for l in pendente if LINHA.match(l)]), 5)
        self.assertIn('E mais 2 na Situação atual.', pendente)

    def test_prazo_primeiro_no_pendente(self):
        com_prazo = {**item('ordem-com-prazo', 'pendente', categoria='determinacao'), 'prazo_dias': 5}
        e, _ = self.uma_fase(delta([item('pedido-sem-prazo', 'pendente'), com_prazo]), narrativa())
        primeira = next(l for l in secao(olhadinha.markdown(e), 3) if LINHA.match(l))
        self.assertIn('prazo de 5 dias', primeira)

    def test_nada_localizado(self):
        e, _ = self.uma_fase(delta([item(situacao='deferido')]), narrativa())
        self.assertEqual(secao(olhadinha.markdown(e), 3), ['', 'Nada localizado nas peças analisadas.'])

    def test_decisao_que_deixou_de_valer_e_o_que_mudou(self):
        """A audiência reconsidera a decisão: ela sai de "continua valendo" e aparece em "mudou por último"."""
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        self.evento(3, 'TERMO DE AUDIÊNCIA', codigo_tpu=AUDIENCIA_INSTRUCAO, texto=TEXTO_AUDIENCIA)
        e, _ = self.gerar(peca('decisao', resultado='deferido', trecho=TEXTO_DECISAO),
                          peca('termo_ou_ata', trecho=TEXTO_AUDIENCIA), residuo('sem_vinculo'), residuo('sem_vinculo'),
                          delta([item()]), narrativa(),
                          delta(efeitos=[efeito()]),
                          narrativa('Reconsiderada a decisão [doc:d3].'))
        quadro = olhadinha.markdown(e)
        valendo = '\n'.join(secao(quadro, 2))
        self.assertNotIn('reconsiderada', valendo)
        self.assertNotIn('**vigente**', valendo)  # a única decisão deixou de valer
        mudou = '\n'.join(secao(quadro, 4))
        self.assertIn('Na fase 2', mudou)
        self.assertIn('**reconsiderada** [doc:d3]', mudou)

    def test_ultimo_ato_nao_analisado(self):
        """A decisão do evento 2 não foi ingerida: aparece pelos metadados, com o aviso."""
        self.com_paginas(INICIAL, 'Petição inicial.')
        e, _ = self.gerar(peca('inicial', trecho='Petição inicial.'), delta([item(documentos=(INICIAL,))]), narrativa(
            f'A inicial [doc:{INICIAL}].'))
        pe = '\n'.join(secao(olhadinha.markdown(e), 1))
        self.assertIn('evento 2.1', pe)
        self.assertIn('peça não analisada', pe)
        self.assertIn('**Esta resposta pode estar incompleta:** 1 decisão(ões) não ingerida(s)', olhadinha.markdown(e))

    def test_execucao_anterior_nao_tem_olhadinha(self):
        e, _ = self.uma_fase(delta([item(situacao='deferido')]), narrativa())
        Execucao.objects.filter(pk=e.pk).update(intimacoes=None)
        e.refresh_from_db()
        self.assertEqual(olhadinha.markdown(e), '')
        self.assertEqual(olhadinha.com_olhadinha('# T\n\n## A\n', e), '# T\n\n## A\n')


class Exibicao(BaseConsolidacao):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.ana)

    def test_na_tela_acima_do_texto_e_fora_da_edicao(self):
        e, _ = self.uma_fase(delta([item(situacao='deferido')]), narrativa())
        self.assertNotIn('Olhadinha', e.versoes.get().markdown)
        pagina = self.client.get(reverse('sintese:execucao', args=[e.pk])).content.decode()
        self.assertIn('Olhadinha', pagina)
        self.assertLess(pagina.index('Olhadinha'), pagina.index('Situação atual'))
        editavel = pagina[pagina.index('<textarea name="texto"'):]
        self.assertNotIn('Olhadinha', editavel[:editavel.index('</textarea>')])
        self.assertNotIn(DECISAO, pagina)

    def test_nos_arquivos_baixados(self):
        e, _ = self.uma_fase(delta([item(situacao='deferido')]), narrativa())
        self.client.post(reverse('sintese:decidir', args=[e.pk]), {'decisao': 'confirmar', 'versao': 1})
        md = self.client.get(reverse('sintese:baixar', args=[e.pk, 'md'])).content.decode()
        self.assertLess(md.index('## Olhadinha'), md.index('## Situação atual'))
        self.assertTrue(md.startswith('# Síntese do processo'))
        self.assertIn('[evento 2.1, 0002_001_DECDESPA1]', md)
        self.assertNotIn(DECISAO, md)
        self.assertTrue(self.client.get(reverse('sintese:baixar', args=[e.pk, 'pdf'])).content.startswith(b'%PDF-'))
