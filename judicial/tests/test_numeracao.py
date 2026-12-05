"""Número oficial do evento e ordem dos documentos no evento (judicial/docs/0007).

As amostras do eproc vêm de processos reais do TJTO, anonimizadas: só rótulos, números e horários.
"""
from datetime import datetime, timedelta, timezone

from django.test import SimpleTestCase

from judicial.mni.comum import (
    Documento, Movimento, Processo, conferir_numeracao, numeracao_oficial, ordinais_dos_rotulos, organizar_processo,
)

FUSO = timezone(timedelta(hours=-3))


def hora(texto):
    return datetime.strptime(f'2026-06-15 {texto}', '%Y-%m-%d %H:%M:%S').replace(tzinfo=FUSO)


def processo(movimentos, documentos):
    p = Processo(numero='00000000000000000000', movimentos=movimentos)
    organizar_processo(p, documentos)
    return p


def evento(id_movimento, documentos, quando='10:00:00'):
    """Um movimento com os documentos dados como [(rótulo, hora)], na ordem em que o tribunal os enviou."""
    docs = [Documento(id=f'{id_movimento}-{i}', rotulo=r, data_hora=hora(h), id_movimento=id_movimento)
            for i, (r, h) in enumerate(documentos)]
    return Movimento(hora(quando), 'Evento', id=id_movimento), docs


class OrdinaisDosRotulos(SimpleTestCase):
    def test_sigla_terminada_em_digito(self):
        """AUDIO_MP3 + 2 = AUDIO_MP32: o ordinal é 2, não 32 (o exemplo do plano)."""
        rotulos = ['P_FLAGRANTE1', *(f'AUDIO_MP3{n}' for n in range(2, 9)), 'P_FLAGRANTE9']
        self.assertEqual(ordinais_dos_rotulos(rotulos), list(range(1, 10)))

    def test_ordinais_de_dois_digitos(self):
        rotulos = [f'DOC{n}' for n in range(1, 10)] + ['VIDEO10', 'VIDEO11', 'AUDIO_MP312']
        self.assertEqual(ordinais_dos_rotulos(rotulos), list(range(1, 13)))

    def test_em_qualquer_ordem(self):
        self.assertEqual(ordinais_dos_rotulos(['ANEXO3', 'PET1', 'ANEXO2']), [3, 1, 2])

    def test_sem_corte_unico_nao_ha_ordinal(self):
        self.assertIsNone(ordinais_dos_rotulos(['INIC1', 'PROC1']))  # vinculado numerado à parte
        self.assertIsNone(ordinais_dos_rotulos(['PET1', 'ANEXO3']))  # documento faltando (sigiloso?)
        self.assertIsNone(ordinais_dos_rotulos(['PET1', '']))  # sem rótulo (outros sistemas)
        self.assertIsNone(ordinais_dos_rotulos(['A11', 'B1']))  # os dois dão 1
        # X12 e Y12 podem ser 2 ou 12: duas soluções, nenhuma escolhida.
        outros = ['D1', *(f'D{n}' for n in range(3, 12))]
        self.assertIsNone(ordinais_dos_rotulos(['X12', 'Y12', *outros]))
        self.assertEqual(ordinais_dos_rotulos(['X12', 'Y21']), [2, 1])  # 21 não cabe em 1..2: corte único
        self.assertIsNone(ordinais_dos_rotulos([]))


class NumeroDoEvento(SimpleTestCase):
    def test_numero_oficial_pelo_id_movimento(self):
        """Empate de horário entre eventos: a posição por data dependia da ordem da resposta."""
        (m3, _), (m2, _), (m1, _) = evento('3', [], '10:00:00'), evento('2', [], '10:00:00'), evento('1', [], '09:00:00')
        p = processo([m2, m3, m1], [])
        self.assertTrue(p.numeracao_oficial)
        self.assertEqual([(m.numero, m.id) for m in p.movimentos], [(3, '3'), (2, '2'), (1, '1')])

    def test_evento_excluido_os_demais_mantem_o_numero(self):
        movs = [evento(i, [], f'1{i}:00:00')[0] for i in ('1', '2', '4', '5')]
        p = processo(movs, [])
        self.assertEqual([m.numero for m in p.movimentos], [5, 4, 2, 1])
        self.assertEqual([regra for regra, _ in conferir_numeracao(p)], ['lacuna_na_numeracao'])
        self.assertIn('3', conferir_numeracao(p)[0][1])

    def test_ids_internos_ficam_com_a_posicao_por_data(self):
        """Identificadores do banco do tribunal (como no PJe) não são número de evento."""
        movs = [evento('987654', [], '09:00:00')[0], evento('123456', [], '10:00:00')[0]]
        p = processo(movs, [])
        self.assertFalse(p.numeracao_oficial)
        self.assertEqual([(m.numero, m.id) for m in p.movimentos], [(2, '123456'), (1, '987654')])

    def test_ids_contra_as_datas_ficam_com_a_posicao_e_alertam(self):
        movs = [evento('1', [], '11:00:00')[0], evento('2', [], '10:00:00')[0]]
        p = processo(movs, [])
        self.assertFalse(p.numeracao_oficial)
        self.assertEqual([(m.numero, m.id) for m in p.movimentos], [(2, '1'), (1, '2')])
        self.assertEqual([regra for regra, _ in conferir_numeracao(p)], ['numeracao_nao_oficial'])

    def test_criterios(self):
        def movs(*ids):
            return [Movimento(None, '', id=i) for i in ids]
        self.assertTrue(numeracao_oficial(movs('1', '2', '3')))
        self.assertFalse(numeracao_oficial(movs('1', '1')))  # repetido
        self.assertFalse(numeracao_oficial(movs('01', '2')))  # zero à esquerda
        self.assertFalse(numeracao_oficial(movs('1', 'm2')))
        self.assertFalse(numeracao_oficial(movs('1', '9')))  # lacunas demais
        self.assertFalse(numeracao_oficial([]))


class SequenciaNoEvento(SimpleTestCase):
    def test_amostra_real_todos_no_mesmo_segundo(self):
        """TJTO, evento com 7 documentos anexados no mesmo segundo; a resposta veio fora de ordem."""
        mov, docs = evento('12', [('COTA6', '18:24:02'), ('AUDIO_MP33', '18:24:02'), ('PET1', '18:24:02'),
                                  ('DECDESPA7', '18:24:02'), ('AUDIO_MP35', '18:24:02'), ('AUDIO_MP32', '18:24:02'),
                                  ('AUDIO_MP34', '18:24:02')], '18:24:02')
        anteriores = [evento(str(i), [], f'{i:02d}:00:00')[0] for i in range(1, 12)]
        p = processo([mov, *anteriores], docs)
        mov = next(m for m in p.movimentos if m.numero == 12)
        self.assertTrue(mov.sequencia_pelo_rotulo)
        self.assertEqual([d.rotulo for d in sorted(docs, key=lambda d: d.sequencia)],
                         ['PET1', 'AUDIO_MP32', 'AUDIO_MP33', 'AUDIO_MP34', 'AUDIO_MP35', 'COTA6', 'DECDESPA7'])
        self.assertEqual({d.evento for d in docs}, {12})

    def test_amostra_real_ordinal_contra_a_hora_do_upload(self):
        """TJTO: a petição vem antes dos anexos, mesmo enviada depois deles (o dataHora é o do upload)."""
        mov, docs = evento('351', [('PET1', '16:43:06'), ('ANEXO2', '16:17:46'), ('ANEXO3', '16:44:22'),
                                   ('AUDIO_MP34', '16:33:18'), ('AUDIO_MP35', '16:33:18'), ('ANEXO6', '16:22:35')])
        processo([mov], docs)
        self.assertEqual([(d.rotulo, d.sequencia) for d in docs],
                         [('PET1', 1), ('ANEXO2', 2), ('ANEXO3', 3), ('AUDIO_MP34', 4), ('AUDIO_MP35', 5), ('ANEXO6', 6)])

    def test_sem_ordinal_fica_a_data_e_alerta(self):
        mov, docs = evento('1', [('PET1', '10:00:00'), ('ANEXO3', '09:00:00')])  # falta o 2
        p = processo([mov], docs)
        self.assertFalse(p.movimentos[0].sequencia_pelo_rotulo)
        self.assertEqual([(d.rotulo, d.sequencia) for d in docs], [('PET1', 2), ('ANEXO3', 1)])
        self.assertEqual([regra for regra, _ in conferir_numeracao(p)], ['ordinal_ambiguo'])

    def test_sem_rotulo_nao_alerta(self):
        mov, docs = evento('1', [('', '10:00:00'), ('', '09:00:00')])
        p = processo([mov], docs)
        self.assertEqual([d.sequencia for d in docs], [2, 1])
        self.assertEqual(conferir_numeracao(p), [])


class EventoDoDocumento(SimpleTestCase):
    def test_documento_citado_por_eventos_anteriores_fica_no_seu(self):
        """TJTO: três "Expedida/certificada a intimação" no mesmo segundo citam a intimação, juntada no último."""
        movs = [Movimento(hora('19:27:58'), 'Expedida/certificada a intimação eletrônica', id=i, ids_documentos=['int'])
                for i in ('2', '3', '4')]
        intimacao = Documento(id='int', rotulo='INT1', data_hora=hora('19:27:50'), id_movimento='4')
        anexo = Documento(id='anx', rotulo='ANEXO2')
        intimacao.vinculados.append(anexo)
        p = processo([Movimento(hora('09:00:00'), 'Distribuição', id='1'), *movs], [intimacao])
        self.assertEqual((intimacao.evento, intimacao.sequencia, anexo.evento, anexo.sequencia), (4, 1, 4, 2))
        self.assertEqual(conferir_numeracao(p), [])
