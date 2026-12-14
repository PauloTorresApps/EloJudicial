"""Vigência ampliada (planos/olhadinha.md, E3): movimentos do tribunal, efeitos da consolidação e recursos.

Sem banco: as peças, os movimentos e os vínculos são montados à mão sobre sintese.vinculos.Pecas.
"""
from types import SimpleNamespace

from django.test import SimpleTestCase

from sintese import vigencia
from sintese.tabelas import DADOS, efeitos_dos_movimentos, vigencia as tabela
from sintese.vinculos import Pecas

# Códigos da TPU usados nos casos (sintese/dados/vigencia.toml).
REVOGACAO_DECISAO_ANTERIOR = 945
RECONSIDERACAO = 190  # Reforma de decisão anterior
ANULACAO = 11373
EFEITO_SUSPENSIVO = 394  # Recurso recebido com efeito suspensivo
ACOLHIMENTO_EMBARGOS = 15162
NAO_ACOLHIMENTO_EMBARGOS = 200
DESISTENCIA_DE_RECURSO = 944
SUSPENSAO_POR_DECISAO = 898
LEVANTAMENTO_DA_SUSPENSAO = 12066
TRANSITO = 848
ARQUIVAMENTO_DEFINITIVO = 246
DESARQUIVAMENTO = 893
JUNTADA_DE_DOCUMENTO = 581  # "Juntada de certidão - suspensão do prazo" no dev: não suspende nada


class Doc(SimpleNamespace):
    __hash__ = object.__hash__  # como o modelo, serve de chave de dicionário


class Caso:
    """Um processo de mentira: add(evento, tipo) acrescenta a peça do evento; mov(evento, código, refer) o
    movimento; liga(origem, destino, relação) o vínculo."""

    def __init__(self):
        self.documentos, self.movimentos, self.vinculos, self.extracoes = [], {}, [], {}

    def add(self, evento, tipo, resultado='nao_se_aplica', natureza=None):
        d = Doc(pk=evento, id_documento=f'd{evento}', evento=evento, chave_ordem=evento,
                natureza=tipo if natureza is None else natureza, descricao=tipo)
        self.documentos.append(d)
        self.extracoes[d.pk] = {'tipo_de_ato': tipo, 'resultado': resultado}
        return d

    def mov(self, evento, codigo, refer=()):
        self.movimentos[evento] = SimpleNamespace(numero=evento, codigo_tpu=codigo, eventos_referidos=list(refer))

    def liga(self, origem, destino, relacao):
        o, d = self.doc(origem), self.doc(destino)
        self.vinculos.append(SimpleNamespace(origem_id=o.pk, origem=o, destino_id=d.pk, destino=d, relacao=relacao,
                                             resultado=''))

    def doc(self, evento):
        return next(d for d in self.documentos if d.evento == evento)

    def pecas(self):
        p = Pecas.__new__(Pecas)
        p.documentos = sorted(self.documentos, key=lambda d: d.chave_ordem)
        p.por_id = {d.id_documento: d for d in p.documentos}
        p.por_evento = {}
        for d in p.documentos:
            p.por_evento.setdefault(d.evento, []).append(d)
        for numero in p.por_evento:
            self.movimentos.setdefault(numero, SimpleNamespace(numero=numero, codigo_tpu=None, eventos_referidos=[]))
        p.movimentos, p.formais, p.extracoes = self.movimentos, set(), self.extracoes
        return p

    def calcular(self, efeitos=(), **limites):
        return vigencia.calcular(self.pecas(), self.vinculos, efeitos, **limites)

    def situacao(self, evento, efeitos=()):
        return self.calcular(efeitos).decisoes[self.doc(evento)].situacao


def efeito(decisao, tipo, produtor):
    return {'decisao': f'd{decisao}', 'efeito': tipo, 'documentos': [f'd{produtor}'], 'observacao': None, 'fase': 1}


class Tabela(SimpleTestCase):
    def test_nomes_conferem_com_a_tpu(self):
        """Cada código da tabela existe na TPU, com o nome escrito (pai > código), e só tem um efeito por seção."""
        nomes, pais = {}, {}
        with open(DADOS / 'tpu' / 'movimentos.tsv', encoding='utf-8') as f:
            for linha in f:
                if linha.startswith('#') or not linha.strip():
                    continue
                codigo, pai, _, nome = linha.rstrip('\n').split('\t')[:4]
                nomes[int(codigo)], pais[int(codigo)] = nome, int(pai) if pai else None
        for secao in ('decisao', 'processo'):
            vistos = []
            for efeito_, itens in tabela()[secao].items():
                for item in itens:
                    with self.subTest(secao=secao, codigo=item['codigo']):
                        c = item['codigo']
                        esperado = f'{nomes[pais[c]]} > {nomes[c]}' if pais[c] else nomes[c]
                        self.assertEqual(item['nome'], esperado)
                        self.assertNotIn(c, vistos)
                        vistos.append(c)

    def test_efeitos_cobrem_o_esquema(self):
        from typing import get_args
        from sintese.esquemas import EfeitoSobreDecisao
        self.assertEqual(set(tabela()['efeitos']), set(get_args(EfeitoSobreDecisao)))
        validos = set(tabela()['efeitos']) | {vigencia.NENHUM}
        self.assertLessEqual(set(tabela()['decisao']), validos)
        self.assertLessEqual(set(tabela()['processo']), set(tabela()['situacoes_do_processo']))


class Movimentos(SimpleTestCase):
    def caso(self, codigo, tipo_do_referido='decisao'):
        c = Caso()
        c.add(1, 'peticao')
        c.add(2, tipo_do_referido)
        c.add(5, 'decisao')
        c.mov(5, codigo, refer=[2])
        return c

    def test_revogacao_de_decisao_anterior(self):
        r = self.caso(REVOGACAO_DECISAO_ANTERIOR).calcular()
        v = r.decisoes[next(d for d in r.decisoes if d.evento == 2)]
        self.assertEqual((v.situacao, v.origem, v.evento, v.alterada_por.evento), ('revogada', 'movimento', 5, 5))

    def test_um_por_efeito(self):
        for codigo, esperado in ((RECONSIDERACAO, 'reconsiderada'), (ANULACAO, 'anulada'),
                                 (ACOLHIMENTO_EMBARGOS, 'modificada_por_embargos')):
            with self.subTest(codigo=codigo):
                self.assertEqual(self.caso(codigo).situacao(2), esperado)

    def test_fora_da_tabela_nao_muda_nada(self):
        self.assertEqual(self.caso(JUNTADA_DE_DOCUMENTO).situacao(2), 'vigente')
        self.assertEqual(self.caso(NAO_ACOLHIMENTO_EMBARGOS).situacao(2), 'vigente')

    def test_codigo_filho_de_codigo_da_tabela_nao_muda_nada(self):
        """Sem herança pela árvore (decisão de 2026-12-10): o 1016, filho do 157 "Revogação", não está na tabela
        como filho, e um filho fora dela não vale pelo pai."""
        nos = efeitos_dos_movimentos()
        pais = {}
        with open(DADOS / 'tpu' / 'movimentos.tsv', encoding='utf-8') as f:
            for linha in f:
                if not linha.startswith('#') and linha.strip():
                    codigo, pai = linha.split('\t')[:2]
                    pais[int(codigo)] = int(pai) if pai else None
        tabelados = set(nos['decisao']) | set(nos['processo'])
        filhos = sorted(c for c, p in pais.items() if p in tabelados and c not in tabelados)
        self.assertTrue(filhos)
        for codigo in filhos[:20]:
            with self.subTest(codigo=codigo):
                c = self.caso(codigo)
                r = c.calcular()
                self.assertEqual(r.decisoes[c.doc(2)].situacao, 'vigente')
                self.assertEqual(r.processo['situacao'], 'em_andamento')

    def test_sem_referencia_nao_afeta_decisao(self):
        c = self.caso(REVOGACAO_DECISAO_ANTERIOR)
        c.movimentos[5].eventos_referidos = []
        self.assertEqual(c.situacao(2), 'vigente')

    def test_referencia_a_evento_posterior_nao_vale(self):
        c = self.caso(REVOGACAO_DECISAO_ANTERIOR)
        c.add(7, 'decisao')
        c.movimentos[5].eventos_referidos = [7]
        self.assertEqual(c.situacao(7), 'vigente')

    def test_recurso_com_efeito_suspensivo_suspende_a_decisao_recorrida(self):
        """O movimento cita o recurso; o efeito vai para a decisão que o recurso recorre."""
        c = Caso()
        c.add(2, 'sentenca')
        c.add(3, 'recurso')
        c.add(4, 'despacho')
        c.liga(3, 2, 'recorre')
        c.mov(4, EFEITO_SUSPENSIVO, refer=[3])
        self.assertEqual(c.situacao(2), 'suspensa')

    def test_desistencia_do_recurso_restabelece(self):
        c = Caso()
        c.add(2, 'sentenca')
        c.add(3, 'recurso')
        c.add(4, 'decisao')
        c.liga(3, 2, 'recorre')
        self.assertEqual(c.situacao(2), 'recurso_pendente')
        c.mov(4, DESISTENCIA_DE_RECURSO, refer=[3])
        self.assertEqual(c.situacao(2), 'vigente')


class Processo(SimpleTestCase):
    def test_suspensao_e_retomada(self):
        c = Caso()
        c.add(1, 'peticao')
        c.mov(3, SUSPENSAO_POR_DECISAO)
        self.assertEqual(c.calcular().processo, {'situacao': 'suspenso', 'evento': 3, 'transito': None})
        c.mov(6, LEVANTAMENTO_DA_SUSPENSAO)
        self.assertEqual(c.calcular().processo['situacao'], 'em_andamento')

    def test_transito_continua_registrado_depois_do_arquivamento(self):
        c = Caso()
        c.add(1, 'sentenca')
        c.mov(4, TRANSITO)
        c.mov(5, ARQUIVAMENTO_DEFINITIVO)
        self.assertEqual(c.calcular().processo, {'situacao': 'arquivado', 'evento': 5, 'transito': 4})
        c.mov(9, DESARQUIVAMENTO)
        self.assertEqual(c.calcular().processo, {'situacao': 'em_andamento', 'evento': 9, 'transito': 4})

    def test_ate_o_fim_da_fase(self):
        c = Caso()
        c.add(1, 'peticao')
        c.add(8, 'peticao')
        c.mov(5, SUSPENSAO_POR_DECISAO)
        self.assertEqual(c.calcular(ate=1, ate_evento=4).processo['situacao'], 'em_andamento')
        self.assertEqual(c.calcular(ate=1, ate_evento=6).processo['situacao'], 'suspenso')
        self.assertEqual(c.calcular(ate=1).processo['situacao'], 'em_andamento')  # até o evento do último documento


class Consolidacao(SimpleTestCase):
    def caso(self):
        c = Caso()
        c.add(2, 'decisao')
        c.add(5, 'decisao')
        return c

    def test_um_por_efeito(self):
        for tipo in tabela()['efeitos']:
            with self.subTest(efeito=tipo):
                esperado = 'vigente' if tipo == 'restabelecida' else tipo
                r = self.caso().calcular([efeito(2, tipo, 5)])
                v = next(v for d, v in r.decisoes.items() if d.evento == 2)
                self.assertEqual(v.situacao, esperado)
                self.assertEqual((v.origem, v.evento), ('consolidacao', 5))

    def test_suspensa_e_depois_restabelecida(self):
        c = self.caso()
        c.add(7, 'acordao')
        self.assertEqual(c.situacao(2, [efeito(2, 'suspensa', 5), efeito(2, 'restabelecida', 7)]), 'vigente')
        self.assertEqual(c.situacao(2, [efeito(2, 'suspensa', 5)]), 'suspensa')

    def test_efeito_alem_do_fim_da_fase_nao_vale(self):
        r = self.caso().calcular([efeito(2, 'revogada', 5)], ate=2)
        self.assertEqual([v.situacao for v in r.decisoes.values()], ['vigente'])

    def test_efeito_sobre_peca_que_nao_e_decisao_e_ignorado(self):
        c = self.caso()
        c.add(1, 'peticao')
        r = c.calcular([efeito(1, 'revogada', 5)])
        self.assertTrue(all(v.situacao == 'vigente' for v in r.decisoes.values()))


    def test_termo_que_decide_tem_vigencia(self):
        """Avaliação, caso 3 (docs/0035): a liberdade provisória concedida no termo da audiência de custódia é revogada
        pela decisão da preventiva."""
        c = Caso()
        c.add(2, 'termo_ou_ata', resultado='deferido', natureza='decisao')
        c.add(4, 'decisao')
        self.assertEqual(c.situacao(2, [efeito(2, 'revogada', 4)]), 'revogada')

    def test_termo_sem_resultado_ou_de_tipo_nao_decisorio_nao_tem_vigencia(self):
        for resultado, natureza in (('nao_se_aplica', 'decisao'), ('deferido', '')):
            with self.subTest(resultado=resultado, natureza=natureza):
                c = Caso()
                c.add(2, 'termo_ou_ata', resultado=resultado, natureza=natureza)
                c.add(4, 'decisao')
                r = c.calcular([efeito(2, 'revogada', 4)])
                self.assertEqual([d.evento for d in r.decisoes], [4])


class Conflitos(SimpleTestCase):
    def test_movimento_prevalece_sobre_a_leitura(self):
        c = Caso()
        c.add(2, 'decisao')
        c.add(5, 'decisao')
        c.mov(5, ANULACAO, refer=[2])
        r = c.calcular([efeito(2, 'revogada', 5)])
        self.assertEqual(r.decisoes[c.doc(2)].situacao, 'anulada')
        [conflito] = r.conflitos
        self.assertEqual((conflito.escolhida.origem, [p.situacao for p in conflito.descartadas]), ('movimento', ['revogada']))

    def test_tribunal_diz_que_nada_mudou(self):
        """Embargos não acolhidos pelo movimento: a leitura de "modificada por embargos" cai."""
        c = Caso()
        c.add(2, 'sentenca')
        c.add(3, 'recurso')
        c.add(5, 'decisao')
        c.liga(3, 2, 'recorre')
        c.mov(5, NAO_ACOLHIMENTO_EMBARGOS, refer=[3])
        r = c.calcular([efeito(2, 'modificada_por_embargos', 5)])
        self.assertEqual(r.decisoes[c.doc(2)].situacao, 'recurso_pendente')
        self.assertEqual(len(r.conflitos), 1)

    def test_equivalentes_nao_conflitam(self):
        """Gabarito 1: embargos de declaração que alteram a sentença. O recurso registra "reformada"; o movimento,
        "modificada por embargos": vale o movimento, sem conflito."""
        c = Caso()
        c.add(2, 'sentenca')
        c.add(3, 'recurso')
        c.add(5, 'sentenca', resultado='provido')
        c.liga(3, 2, 'recorre')
        c.liga(5, 3, 'aprecia')
        c.mov(5, ACOLHIMENTO_EMBARGOS, refer=[3])
        r = c.calcular()
        v = r.decisoes[c.doc(2)]
        self.assertEqual((v.situacao, v.origem, r.conflitos), ('modificada_por_embargos', 'movimento', []))

    def test_situacao_generica_cede_a_precisa(self):
        """Avaliação, caso 5 (docs/0035): o acórdão que absolve "substitui" a sentença (leitura) e, pelo julgamento do
        recurso, a reforma: fica "reformada", com a origem da leitura, sem conflito."""
        c = Caso()
        c.add(4, 'sentenca', resultado='procedente')
        c.add(5, 'recurso')
        c.add(7, 'acordao', resultado='provido')
        c.liga(5, 4, 'impugna')
        c.liga(7, 5, 'aprecia')
        r = c.calcular([efeito(4, 'substituida', 7)])
        v = r.decisoes[c.doc(4)]
        self.assertEqual((v.situacao, v.origem, r.conflitos), ('reformada', 'consolidacao', []))
        self.assertEqual(Caso().calcular().decisoes, {})
        sozinha = Caso()
        sozinha.add(4, 'sentenca')
        sozinha.add(7, 'acordao')
        self.assertEqual(sozinha.situacao(4, [efeito(4, 'substituida', 7)]), 'substituida')

    def test_leitura_prevalece_sobre_o_recurso(self):
        c = Caso()
        c.add(2, 'decisao')
        c.add(3, 'recurso')
        c.add(5, 'acordao', resultado='nao_provido')
        c.liga(3, 2, 'recorre')
        c.liga(5, 3, 'aprecia')
        r = c.calcular([efeito(2, 'cassada', 5)])
        self.assertEqual(r.decisoes[c.doc(2)].situacao, 'cassada')
        self.assertEqual(r.conflitos[0].escolhida.origem, 'consolidacao')


class Gabarito(SimpleTestCase):
    """Casos 2 e 3 do gabarito (planos/olhadinha.md §11), sintéticos; o 1 está em Conflitos."""

    def test_recurso_nao_conhecido_mantem_a_decisao(self):
        c = Caso()
        c.add(2, 'sentenca')
        c.add(3, 'recurso')
        c.add(6, 'acordao', resultado='nao_conhecido')
        c.liga(3, 2, 'recorre')
        c.liga(6, 3, 'aprecia')
        self.assertEqual(c.situacao(2), 'mantida')

    def test_liminar_cassada_decisao_reconsiderada_processo_suspenso(self):
        c = Caso()
        c.add(2, 'decisao')   # liminar
        c.add(3, 'decisao')   # outra decisão
        c.add(4, 'recurso')   # agravo contra a liminar
        c.add(6, 'acordao', resultado='provido')
        c.add(8, 'decisao')   # reconsidera a decisão do evento 3
        c.liga(4, 2, 'recorre')
        c.liga(6, 4, 'aprecia')
        c.mov(8, RECONSIDERACAO, refer=[3])
        c.mov(9, SUSPENSAO_POR_DECISAO)
        r = c.calcular([efeito(2, 'cassada', 6)])
        self.assertEqual(r.decisoes[c.doc(2)].situacao, 'cassada')
        self.assertEqual(r.decisoes[c.doc(3)].situacao, 'reconsiderada')
        self.assertEqual(r.processo['situacao'], 'suspenso')
        # "cassada" (leitura) e "reformada" (recurso provido) dizem o mesmo: vale a leitura, sem alerta.
        self.assertEqual((r.decisoes[c.doc(2)].origem, r.conflitos), ('consolidacao', []))
