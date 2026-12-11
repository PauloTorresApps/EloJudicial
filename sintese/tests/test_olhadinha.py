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
        quadro = olhadinha.markdown(e).split('### Termos usados')[0]  # o glossário não cita peça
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
        self.assertIn('Último ato relevante: decisão/despacho do evento 2.1, em 08/10/2025, resultado: pedido aceito', pe)
        self.assertIn('**aceito pelo juiz**: Liberdade provisória (defesa)', '\n'.join(secao(quadro, 2)))
        self.assertIn('**vale**: ', '\n'.join(secao(quadro, 2)))  # a decisão continua valendo
        self.assertIn('**aguardando decisão**: Diligência (defesa)', '\n'.join(secao(quadro, 3)))
        mudou = '\n'.join(secao(quadro, 4))
        self.assertIn('Na fase 1', mudou)
        self.assertIn('Novo: Diligência (**aguardando decisão**)', mudou)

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
        self.assertNotIn('**vale**', valendo)  # a única decisão deixou de valer
        mudou = '\n'.join(secao(quadro, 4))
        self.assertIn('Na fase 2', mudou)
        self.assertIn('**reconsiderada, o juiz voltou atrás** [doc:d3]', mudou)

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


# --- E6: perguntas 5 e 6 e perspectiva --------------------------------------------------------------

from sintese.tests.test_intimacoes import ComAvisos  # noqa: E402

SUSPENSAO_POR_DECISAO = 898
MARCAS = re.compile(r' \((do seu polo|dirigido ao seu polo)\)')


def com(base, **campos):
    return {**base, **campos}


class ComPolos(ComAvisos, BaseConsolidacao):
    """Uma execução com itens dirigidos aos polos ativo e passivo e uma intimação ligada ao ativo."""

    def gerar_com_polos(self):
        self.aviso('PESSOA AUTORA EXEMPLO', '11144477735', evento=2)  # intimação ligada ao polo ativo
        itens = [
            com(item('ordem-ao-reu', 'pendente', categoria='determinacao', polos=('PA',)), descricao='Apresentar defesa',
                prazo_dias=10),
            com(item('pagar-custas', 'em_aberto', categoria='obrigacao', polos=('AT',)), descricao='Pagar as custas'),
            com(item('pedido-do-autor', 'pendente', polos=('AT',)), descricao='Pedido de perícia'),
            com(item('cautelar', 'vigente', categoria='medida', polos=('PA',)), descricao='Proibição de contato'),
            com(item('pedido-do-reu', 'indeferido', polos=('PA',)), descricao='Pedido de liberdade'),
        ]
        e, _ = self.uma_fase(delta(itens), narrativa())
        return e

    def visao(self, e, polo):
        perspectiva = {} if polo is None else {'polo': polo, 'polo_descricao': {'AT': '', 'PA': ''}[polo]}
        Execucao.objects.filter(pk=e.pk).update(perspectiva=perspectiva)
        e.refresh_from_db()
        return olhadinha.markdown(e)



class Perspectiva(ComPolos):
    def test_mesmos_fatos_nas_tres_visoes(self):
        e = self.gerar_com_polos()
        visoes = [self.visao(e, polo) for polo in (None, 'AT', 'PA')]
        for n in (1, 2, 3, 4):
            fatos = [sorted(MARCAS.sub('', l) for l in secao(v, n) if LINHA.match(l)) for v in visoes]
            with self.subTest(pergunta=n):
                self.assertEqual(fatos[0], fatos[1])
                self.assertEqual(fatos[0], fatos[2])
        # O destaque: na visão do réu, o que é dele vem primeiro, marcado.
        primeira = next(l for l in secao(visoes[2], 3) if LINHA.match(l))
        self.assertIn('Apresentar defesa', primeira)
        self.assertIn('(dirigido ao seu polo)', primeira)
        self.assertNotIn('seu polo', visoes[0])

    def test_o_que_cada_polo_precisa_fazer(self):
        e = self.gerar_com_polos()
        autor = '\n'.join(secao(self.visao(e, 'AT'), 5))
        self.assertIn('Intimação, prazo de 10 dias', autor)  # a intimação ligada a ele vem primeiro
        self.assertIn('Pagar as custas', autor)
        self.assertNotIn('Apresentar defesa', autor)
        reu = '\n'.join(secao(self.visao(e, 'PA'), 5))
        self.assertIn('Apresentar defesa', reu)
        self.assertNotIn('Intimação, prazo', reu)
        self.assertIn('A síntese não substitui a leitura das intimações', reu)

    def test_pontos_de_atencao_por_regras(self):
        e = self.gerar_com_polos()
        reu = '\n'.join(secao(self.visao(e, 'PA'), 6))
        self.assertIn('Apoio à leitura, não é parecer jurídico.', reu)
        for esperado in ('**Prazo ou providência pendente**: Apresentar defesa', '**Medida em vigor**: Proibição de contato',
                         '**Pedido do polo negado, sem recurso registrado**: Pedido de liberdade',
                         '**Pedido de outro polo ainda sem decisão**: Pedido de perícia'):
            self.assertIn(esperado, reu)
        autor = '\n'.join(secao(self.visao(e, 'AT'), 6))
        self.assertIn('**Prazo ou providência pendente**: Intimação', autor)
        self.assertIn('**Obrigação em aberto**: Pagar as custas', autor)
        self.assertNotIn('Pedido de outro polo', autor)  # o réu não tem pedido pendente
        self.assertNotIn('Proibição de contato', autor)

    def test_grupo_do_polo_na_neutra_igual_a_visao_dele(self):
        e = self.gerar_com_polos()
        neutra = self.visao(e, None)
        for polo, nome in (('AT', 'Polo ativo'), ('PA', 'Polo passivo')):
            for n in (5, 6):
                linhas = [l for l in secao(self.visao(e, polo), n) if LINHA.match(l)]
                grupos = '\n'.join(secao(neutra, n)).split('\n**')
                grupo = next(g for g in grupos if g.startswith(f'{nome}**'))
                with self.subTest(polo=polo, pergunta=n):
                    self.assertTrue(linhas)
                    self.assertEqual(linhas, [l for l in grupo.splitlines() if LINHA.match(l)])

    def test_nunca_diz_que_nao_precisa_fazer_nada(self):
        e, _ = self.uma_fase(delta([item(situacao='deferido')]), narrativa())
        for polo in (None, 'AT', 'PA'):
            quadro = self.visao(e, polo)
            self.assertNotIn('não precisa', quadro.lower())
            self.assertIn('Nenhuma providência localizada nas peças analisadas.', '\n'.join(secao(quadro, 5)))

    def test_intimacao_sem_polo_aparece_a_parte(self):
        self.aviso('DEFENSORIA PÚBLICA', evento=2)
        e, _ = self.uma_fase(delta([item(situacao='deferido')]), narrativa())
        quinta = '\n'.join(secao(self.visao(e, 'PA'), 5))
        self.assertIn('**Intimações pendentes em seu nome, sem polo identificado**', quinta)

    def test_intimacao_ao_mp_que_nao_e_parte_tem_grupo_proprio(self):
        # docs/0036: em todas as visões, depois dos polos
        self.aviso('MINISTÉRIO PÚBLICO', evento=2)
        e, _ = self.uma_fase(delta([item(situacao='deferido')]), narrativa())
        for polo in (None, 'AT', 'PA'):
            quinta = '\n'.join(secao(self.visao(e, polo), 5))
            self.assertIn("**Intimações pendentes ao Ministério Público, que não é parte**", quinta)
            self.assertNotIn('sem polo identificado', quinta)

    def test_processo_suspenso(self):
        self.evento(3, complementos=[], codigo_tpu=SUSPENSAO_POR_DECISAO)  # evento sem documento
        e, _ = self.uma_fase(delta([item(situacao='deferido')]), narrativa())
        self.assertIn('**Processo parado (suspenso)** desde o evento 3', '\n'.join(secao(self.visao(e, 'AT'), 6)))
        self.assertIn('processo parado (suspenso) desde o evento 3', '\n'.join(secao(self.visao(e, 'AT'), 1)))

    def test_lacuna_numa_linha_por_tipo(self):
        self.com_paginas(INICIAL, 'Petição inicial.')
        e, _ = self.gerar(peca('inicial', trecho='Petição inicial.'), delta([item(documentos=(INICIAL,))]),
                          narrativa(f'A inicial [doc:{INICIAL}].'))
        sexta = [l for l in secao(self.visao(e, 'PA'), 6) if LINHA.match(l)]  # o pedido pendente é do réu
        self.assertEqual(sexta, [f'- **Lacuna nas peças analisadas**: 1 decisão(ões) não ingerida(s), que a síntese não '
                                 f'considera; a mais recente [doc:{DECISAO}]'])


class DecisaoFavoravel(BaseConsolidacao):
    """Pedido do polo deferido cuja decisão está atacada por recurso ou foi desfeita no julgamento."""

    def gerar(self, resultado):
        self.com_paginas(DECISAO, TEXTO_DECISAO)
        d3 = self.evento(3, 'APELAÇÃO', texto='Recorre da decisão.')
        respostas = [peca('decisao', resultado='deferido', trecho=TEXTO_DECISAO),
                     peca('recurso', [(DECISAO, 'recorre')], trecho='Recorre da decisão.')]
        if resultado:
            self.evento(4, 'DECISÃO', texto='Dou provimento.')
            respostas.append(peca('decisao', [(d3, 'aprecia')], resultado, trecho='Dou provimento.'))
        respostas += [residuo('sem_vinculo'), delta([item(situacao='deferido', polos=('AT',))]), narrativa()]
        e, _ = super().gerar(*respostas)
        Execucao.objects.filter(pk=e.pk).update(perspectiva={'polo': 'AT', 'polo_descricao': ''})
        e.refresh_from_db()
        return '\n'.join(secao(olhadinha.markdown(e), 6))

    def test_com_recurso_pendente(self):
        self.assertIn('**Decisão favorável ao polo com recurso pendente ou suspensa**: Liberdade provisória',
                      self.gerar(None))

    def test_reformada(self):
        sexta = self.gerar('provido')
        self.assertIn('**Decisão favorável ao polo desfeita**: Liberdade provisória', sexta)
        self.assertNotIn('recurso pendente', sexta)


# --- E7: linguagem simples e glossário --------------------------------------------------------------

from typing import get_args  # noqa: E402

from django.test import SimpleTestCase  # noqa: E402

from judicial.mni.comum import POLOS  # noqa: E402
from sintese import documento  # noqa: E402
from sintese.esquemas import POLOS_FIXOS, SITUACOES_POR_CATEGORIA, EfeitoSobreDecisao, Resultado  # noqa: E402
from sintese.models import StatusDecisao  # noqa: E402
from sintese.tabelas import glossario, vigencia  # noqa: E402


class Glossario(SimpleTestCase):
    def test_todos_os_rotulos_cobertos(self):
        r = glossario()['rotulos']
        for categoria, situacoes in SITUACOES_POR_CATEGORIA.items():
            self.assertEqual(set(r['item'][categoria]), situacoes, categoria)
        self.assertEqual(set(r['decisao']), set(StatusDecisao.Situacao.values))
        self.assertEqual(set(r['efeito']), set(get_args(EfeitoSobreDecisao)))
        self.assertEqual(set(r['processo']), set(vigencia()['situacoes_do_processo']))
        self.assertEqual(set(r['resultado']), set(get_args(Resultado)) - {'nao_se_aplica', 'indeterminado'})
        self.assertEqual(set(r['polo']), set(POLOS_FIXOS) | set(POLOS))

    def test_so_caracteres_do_pdf(self):
        """O PDF usa as fontes padrão (Windows-1252): nada do glossário pode virar "?"."""
        g = glossario()
        textos = [v for tipo in g['rotulos'].values() for v in
                  (x for valor in tipo.values() for x in (valor.values() if isinstance(valor, dict) else [valor]))]
        textos += [t for par in g['termos'].items() for t in par]
        for texto in textos:
            with self.subTest(texto=texto):
                texto.encode('cp1252')


class LinguagemSimples(BaseConsolidacao):
    def test_rotulos_simples_e_termos_usados(self):
        e, _ = self.uma_fase(delta([item(situacao='deferido'),
                                    com(item('ordem', 'pendente', categoria='determinacao', polos=('juizo',)),
                                        envolvido=None, descricao='Designar audiência')]), narrativa())
        quadro = olhadinha.markdown(e)
        self.assertIn('**aceito pelo juiz**: Liberdade provisória', quadro)
        self.assertIn('**ainda não cumprida**: Designar audiência (para o juízo)', quadro)
        self.assertIn('**vale**: decisão/despacho do evento 2.1, resultado: pedido aceito', quadro)
        self.assertNotIn('**deferido**', quadro)
        termos = quadro.split('### Termos usados')[1]
        self.assertIn('- **evento**: cada registro numerado', termos)
        self.assertIn('- **juízo**: ', termos)
        self.assertNotIn('trânsito em julgado', termos)  # só os termos que aparecem no quadro
        nomes = [l.split('**')[1] for l in termos.splitlines() if l.startswith('- **')]
        self.assertEqual(nomes, sorted(nomes))

    def test_quadro_sem_caracter_trocado_no_pdf(self):
        e, _ = self.uma_fase(delta([item(situacao='deferido')]), narrativa())
        quadro = olhadinha.markdown(e)
        self.assertEqual(documento._cp1252(quadro), quadro)


# --- E9: polos e classes da seção 11 do plano --------------------------------------------------------

from judicial.models import Parte, Pessoa, Polo  # noqa: E402
from sintese.fonte import OUTROS_PARTICIPANTES  # noqa: E402


def partes(*polos):
    """[(polo, descrição, nome)] → Execucao.partes."""
    return [{'polo': p, 'polo_descricao': d, 'nome': n} for p, d, n in polos]


class PolosDoProcesso(ComPolos):
    """O quadro com os polos como o tribunal os manda: duas partes no mesmo polo, polo sem descrição, código fora
    do MNI e as classes cujos polos não se chamam autor e réu."""

    CLASSES = {
        'execução fiscal': (('AT', 'EXEQUENTE', 'Fazenda Pública'), ('PA', 'EXECUTADO', 'Empresa Exemplo')),
        'inquérito': (('AT', 'AUTOR', 'Delegacia de Polícia'), ('PA', 'INVESTIGADO', 'Pessoa Investigada')),
        'reclamação': (('AT', 'RECLAMANTE', 'Pessoa Reclamante'), ('PA', 'RECLAMADO', 'Empresa Reclamada')),
        'mandado de segurança': (('AT', 'IMPETRANTE', 'Pessoa Impetrante'), ('PA', 'IMPETRADO', 'Autoridade Coatora'),
                                 ('TC', '', 'Ente Público')),
    }

    def com_partes(self, e, lista):
        Execucao.objects.filter(pk=e.pk).update(partes=lista)
        e.refresh_from_db()

    def grupos(self, quadro, n):
        return [l.strip('*') for l in secao(quadro, n) if re.fullmatch(r'\*\*[^*]+\*\*', l)]

    def test_duas_partes_no_mesmo_polo_dao_um_grupo(self):
        e = self.gerar_com_polos()
        self.com_partes(e, partes(('AT', 'AUTOR', 'Pessoa A'), ('PA', 'RÉU', 'Pessoa B'), ('PA', 'RÉU', 'Pessoa C')))
        neutra = self.visao(e, None)
        self.assertEqual(self.grupos(neutra, 5), ['AUTOR (polo ativo)', 'RÉU (polo passivo)'])
        self.assertEqual(self.grupos(neutra, 6), ['AUTOR (polo ativo)', 'RÉU (polo passivo)'])

    def test_polo_sem_descricao_e_codigo_fora_do_mni(self):
        e = self.gerar_com_polos()
        self.com_partes(e, partes(('AT', 'AUTOR', 'Pessoa A'), ('PA', 'RÉU', 'Pessoa B'),
                                  ('TC', 'Terceiro', 'Pessoa C'), ('CI', OUTROS_PARTICIPANTES, 'Pessoa D')))
        neutra = self.visao(e, None)
        grupos = self.grupos(neutra, 5)
        self.assertEqual(len(grupos), 4)
        self.assertTrue(any('Terceiro' in g for g in grupos))
        self.assertTrue(any(OUTROS_PARTICIPANTES in g for g in grupos))
        # Nada se dirige ao terceiro nem ao CI: o grupo diz que não localizou, nunca que não há o que fazer.
        quinta = '\n'.join(secao(neutra, 5))
        self.assertEqual(quinta.count('Nenhuma providência localizada nas peças analisadas.'), 2)
        cinco_ci = '\n'.join(secao(self.visao_de(e, 'CI', OUTROS_PARTICIPANTES), 5))
        self.assertIn('Nenhuma providência localizada', cinco_ci)

    def visao_de(self, e, polo, descricao):
        Execucao.objects.filter(pk=e.pk).update(perspectiva={'polo': polo, 'polo_descricao': descricao})
        e.refresh_from_db()
        return olhadinha.markdown(e)

    def test_classes_com_os_nomes_do_tribunal(self):
        e = self.gerar_com_polos()
        for classe, lista in self.CLASSES.items():
            with self.subTest(classe=classe):
                self.com_partes(e, partes(*lista))
                for polo, descricao, _ in lista:
                    quadro = self.visao_de(e, polo, descricao)
                    titulo = next(l for l in quadro.splitlines() if l.startswith('### 5.'))
                    self.assertIn(descricao or 'Terceiro', titulo)
                    linhas = [l for l in quadro.split('### Termos usados')[0].splitlines() if LINHA.match(l)]
                    self.assertTrue(all('[doc:' in l or 'Não foi possível localizar' in l for l in linhas))
                neutra = self.visao(e, None)
                self.assertEqual(len(self.grupos(neutra, 6)), len(lista))
                # O que é dirigido ao polo passivo continua dele, seja qual for o nome do polo.
                self.assertIn('Apresentar defesa', '\n'.join(secao(self.visao_de(e, 'PA', lista[1][1]), 5)))


class OrdemDosPontos(ComPolos):
    def test_situacao_do_processo_vem_primeiro(self):
        """No 5000976-87.2013.8.27.2733 (E9), "Processo arquivado" era o 9º ponto e o limite de 5 o cortava."""
        self.evento(3, complementos=[], codigo_tpu=SUSPENSAO_POR_DECISAO)
        e = self.gerar_com_polos()
        sexta = [l for l in secao(self.visao(e, 'PA'), 6) if LINHA.match(l)]
        self.assertTrue(sexta[0].startswith('- **Processo parado (suspenso)**'), sexta[0])


class AudienciaMarcada(ComPolos):
    """A ordem de marcar a audiência cumprida não é a audiência realizada (sintese/docs/0029)."""

    INSTRUCAO_E_JULGAMENTO, CUSTODIA = 12750, 12742

    def audiencia(self, numero, situacao, codigo=INSTRUCAO_E_JULGAMENTO, nome='de Instrução e Julgamento',
                  complementos=()):
        self.evento(numero, codigo_tpu=codigo, movimento=f'Audiência - {nome} - {situacao}', complementos=complementos)

    def quadro(self, polo='PA'):
        e = self.gerar_com_polos()
        return self.visao(e, polo)

    def test_designada_fica_pendente_nas_perguntas_3_5_e_6(self):
        self.audiencia(3, 'designada')
        quadro = self.quadro()
        # docs/0036: sem documento no evento, a movimentação é a fonte
        esperado = ('**Audiência marcada**: Audiência de Instrução e Julgamento, designada, conforme a movimentação do '
                    'evento 3.')
        for n in (3, 5, 6):
            with self.subTest(pergunta=n):
                self.assertIn(f'- {esperado}', secao(quadro, n))

    def test_realizada_cancelada_ou_nao_realizada_encerra(self):
        for situacao in ('realizada', 'cancelada', 'não-realizada - meio eletrônico'):
            with self.subTest(situacao=situacao):
                Movimento = type(self.processo.movimentos.first())
                Movimento.objects.filter(processo=self.processo, id_movimento__in=['3', '4']).delete()
                self.audiencia(3, 'designada')
                self.audiencia(4, situacao)
                e = self.gerar_com_polos()
                self.assertNotIn('Audiência marcada', self.visao(e, None))

    def test_redesignada_vale_a_ultima(self):
        self.audiencia(3, 'designada')
        self.audiencia(4, 'redesignada')
        self.assertIn('Audiência de Instrução e Julgamento, redesignada, conforme a movimentação do evento 4', self.quadro())

    def test_cada_tipo_pela_sua_ultima_movimentacao(self):
        self.audiencia(3, 'designada', self.CUSTODIA, 'de Custódia')
        self.audiencia(4, 'realizada', self.CUSTODIA, 'de Custódia')
        self.audiencia(5, 'designada')
        terceira = '\n'.join(secao(self.quadro(), 3))
        self.assertIn('Audiência de Instrução e Julgamento, designada, conforme a movimentação do evento 5', terceira)
        self.assertNotIn('Custódia', terceira)

    def test_data_hora_e_local_marcados(self):
        # docs/0036: dos complementos da movimentação; o nome de quem movimentou não entra
        self.audiencia(3, 'designada', complementos=[
            'Local Sala de Audiências da 2ª Vara Criminal - 05/08/2026 15:00',
            'Movimentado por: SERVIDOR EXEMPLO - SERVIDOR DE SECRETARIA (VARA)'])
        self.audiencia(4, 'designada - meio eletrônico', self.CUSTODIA, 'de Custódia', complementos=['18/07/2026 13:00'])
        quadro = self.quadro()
        self.assertIn('Audiência de Instrução e Julgamento, designada, para 05/08/2026 às 15:00, em Sala de Audiências '
                      'da 2ª Vara Criminal, conforme a movimentação do evento 3.', quadro)
        self.assertIn('Audiência de Custódia, designada, para 18/07/2026 às 13:00, conforme a movimentação do evento 4.',
                      quadro)
        self.assertNotIn('SERVIDOR EXEMPLO', quadro)

    def test_com_documento_no_evento_cita_o_documento(self):
        self.audiencia(3, 'designada', complementos=['05/08/2026 15:00'])
        self.processo.documentos.create(id_documento='d3', id_movimento='3', rotulo='CERT1', descricao='CERTIDÃO',
                                        nivel_sigilo=0)
        self.assertIn('Audiência de Instrução e Julgamento, designada no evento 3, para 05/08/2026 às 15:00 [doc:d3]',
                      self.quadro())

    def test_mesma_linha_em_todas_as_visoes(self):
        self.audiencia(3, 'designada')
        e = self.gerar_com_polos()
        linhas = {polo: [l for l in secao(self.visao(e, polo), 3) if 'Audiência marcada' in l] for polo in (None, 'AT', 'PA')}
        self.assertEqual(linhas[None], linhas['AT'])
        self.assertEqual(linhas[None], linhas['PA'])
        self.assertEqual(len(linhas[None]), 1)


class CasosDeExemplo(ComPolos):
    """Casos da seção 11 do plano sem processo real no banco (E9, sintese/docs/0030): 1, 5, 7 e 8 no quadro; os
    casos 2 e 3 estão em test_vigencia (recurso não conhecido; liminar cassada, decisão reconsiderada, processo
    suspenso) e o 4 em test_juncao (vale a última faixa que decide)."""

    EMBARGOS_ACOLHIDOS_COM_EFEITO_MODIFICATIVO = 198

    def test_caso_1_embargos_que_alteram_a_decisao(self):
        self.evento(3, complementos=['Refer. ao Evento 2'], codigo_tpu=self.EMBARGOS_ACOLHIDOS_COM_EFEITO_MODIFICATIVO)
        e, _ = self.uma_fase(delta([item(situacao='deferido')]), narrativa())
        quadro = self.visao(e, None)
        self.assertIn('**mudada após embargos de declaração**: decisão/despacho do evento 2.1',
                      '\n'.join(secao(quadro, 2)))
        self.assertNotIn('**vale**: decisão/despacho do evento 2.1', quadro)
        self.assertIn('- **embargos de declaração**: ', quadro.split('### Termos usados')[1])

    def test_caso_5_prazo_comum_e_prazo_so_do_mp_fiscal_da_lei(self):
        comum = {**item('manifestar', 'pendente', categoria='determinacao', polos=('todos_os_polos',)),
                 'descricao': 'Manifestar sobre o laudo', 'envolvido': None, 'prazo_dias': 15}
        do_mp = {**item('parecer', 'pendente', categoria='determinacao', polos=('FL',)),
                 'descricao': 'Emitir parecer', 'envolvido': None, 'prazo_dias': 10}
        # O MP como fiscal da lei é parte do processo (polo FL): a consolidação só aceita polos do processo.
        fiscal = Polo.objects.create(processo=self.processo, codigo='FL', descricao='FISCAL DA LEI', ordem=9)
        Parte.objects.create(polo=fiscal, pessoa=Pessoa.objects.create(processo=self.processo,
                                                                        nome='MINISTÉRIO PÚBLICO EXEMPLO'))
        e, _ = self.uma_fase(delta([comum, do_mp]), narrativa())
        for polo, descricao in (('AT', 'AUTOR'), ('PA', 'RÉU'), ('FL', 'FISCAL DA LEI')):
            quinta = '\n'.join(secao(self.visao_de(e, polo, descricao), 5))
            with self.subTest(polo=polo):
                self.assertIn('Manifestar sobre o laudo (para todas as partes), prazo de 15 dias', quinta)
                self.assertEqual('Emitir parecer' in quinta, polo == 'FL')

    def visao_de(self, e, polo, descricao):
        Execucao.objects.filter(pk=e.pk).update(perspectiva={'polo': polo, 'polo_descricao': descricao})
        e.refresh_from_db()
        return olhadinha.markdown(e)

    def test_caso_7_sem_pendencias_com_decisao_nao_ingerida(self):
        self.com_paginas(INICIAL, 'Petição inicial.')
        e, _ = self.gerar(peca('inicial', trecho='Petição inicial.'),
                          delta([item(situacao='deferido', documentos=(INICIAL,))]),
                          narrativa(f'A inicial [doc:{INICIAL}].'))
        quadro = self.visao(e, 'PA')
        self.assertIn('**Esta resposta pode estar incompleta:**', quadro.split('### 1.')[0])
        quinta = '\n'.join(secao(quadro, 5))
        self.assertIn('Nenhuma providência localizada nas peças analisadas.', quinta)
        self.assertIn('Esta resposta pode estar incompleta', quinta)
        self.assertNotIn('não precisa', quadro.lower())
        self.assertIn('Lacuna nas peças analisadas', '\n'.join(secao(quadro, 6)))

    def test_caso_8_intimacao_com_e_sem_documento_no_evento(self):
        self.aviso('PESSOA AUTORA EXEMPLO', '11144477735', evento=2)  # o evento 2 tem a decisão
        self.aviso('PESSOA AUTORA EXEMPLO', '11144477735', evento=9)  # evento sem documento no retrato
        e, _ = self.uma_fase(delta([item(situacao='deferido')]), narrativa())
        quinta = [l for l in secao(self.visao(e, 'AT'), 5) if l.startswith('- Intimação')]
        self.assertEqual(len(quinta), 2)
        self.assertTrue(any('evento 2 [doc:' in l for l in quinta))
        self.assertTrue(any('evento 9' in l and 'Não foi possível localizar' in l for l in quinta))
