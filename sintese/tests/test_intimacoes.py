"""Intimações pendentes do dono na síntese (planos/olhadinha.md, E4)."""
from datetime import datetime, timezone as tz

from judicial.models import AvisoPendente, ConsultaAvisos
from sintese import fonte, intimacoes
from sintese.tests.test_consolidacao import BaseConsolidacao, delta, item, narrativa
from sintese.tests.test_fonte import DECISAO, NUMERO, Base

DISPONIBILIZADA = datetime(2026, 12, 8, 13, 0, tzinfo=tz.utc)
FINAL = '22/12/2026'  # o eproc manda a data final em outroParametro: nunca pode aparecer


class ComAvisos:
    def consulta(self, usuario, quando=None, tipos='', sucesso=True):
        c = ConsultaAvisos.objects.create(usuario=usuario, ambiente=self.ambiente, login='x', resposta=b'',
                                          tipos_aviso=tipos, sucesso=sucesso)
        if quando:
            ConsultaAvisos.objects.filter(pk=c.pk).update(realizada_em=quando)
        return c

    def aviso(self, destinatario, documento='', usuario=None, evento=2, pendente=True, processo=True, **campos):
        usuario = usuario or self.ana
        return AvisoPendente.objects.create(
            usuario=usuario, ambiente=self.ambiente, consulta=self.consulta(usuario, sucesso=None), login='x',
            processo=self.processo if processo else None, numero_processo=NUMERO, tipo_codigo='INT',
            destinatario=destinatario, destinatario_documento=documento, data_disponibilizacao=DISPONIBILIZADA,
            tipo_prazo='DIA', prazo=10, evento=evento, pendente=pendente, situacao_tribunal='Aberto',
            parametros=[['dataFinalPrazo', FINAL], ['status', 'Aberto']], **campos)


class Fonte(ComAvisos, Base):
    def ligacoes(self):
        return [(i.destinatario, i.polo, i.ligacao) for i in fonte.intimacoes(self.ana, self.processo.pk).pendentes]

    def test_so_as_pendentes_do_dono(self):
        self.aviso('PESSOA AUTORA EXEMPLO')
        self.aviso('PESSOA AUTORA EXEMPLO', pendente=False)
        self.aviso('PESSOA AUTORA EXEMPLO', usuario=self.beto)
        self.aviso('PESSOA RE EXEMPLO', processo=False)  # aviso ainda sem processo: vale pelo número
        self.assertEqual([p for _, p, _ in self.ligacoes()], ['AT', 'PA'])

    def test_processo_de_outro_usuario(self):
        with self.assertRaises(fonte.NaoEncontrado):
            fonte.intimacoes(self.beto, self.processo.pk)

    def test_ligacao_por_documento_representante_e_nome(self):
        self.aviso('Nome diferente no aviso', '11144477735')  # documento da parte autora
        self.aviso('ADVOGADO EXEMPLO DOIS', '55566677708')  # documento do advogado da parte ré
        self.aviso('  pessoa   ré exemplo ')  # sem documento: pelo nome, sem acento nem espaços
        self.aviso('MINISTÉRIO PÚBLICO', '01786029000103')  # não é parte cadastrada
        self.assertEqual(self.ligacoes(), [
            ('Nome diferente no aviso', 'AT', 'documento'), ('ADVOGADO EXEMPLO DOIS', 'PA', 'representante'),
            ('  pessoa   ré exemplo ', 'PA', 'nome'),
            ('MINISTÉRIO PÚBLICO', 'ministerio_publico', 'ministerio_publico')])  # docs/0036

    def test_outro_destinatario_fora_das_partes_fica_sem_polo(self):
        self.aviso('DEFENSORIA PÚBLICA DO ESTADO')
        self.aviso('Ministério Público do Estado do Tocantins')
        self.assertEqual([p for _, p, _ in self.ligacoes()], ['', 'ministerio_publico'])

    def test_destinatario_em_dois_polos_fica_sem_ligacao(self):
        from judicial.models import Parte, Representacao
        advogado = Representacao.objects.filter(representante__nome='ADVOGADO EXEMPLO UM').first().representante
        re = Parte.objects.get(polo__processo=self.processo, polo__codigo='PA')
        Representacao.objects.create(parte=re, representante=advogado)
        self.aviso('ADVOGADO EXEMPLO UM', '22233344405')
        self.assertEqual(self.ligacoes(), [('ADVOGADO EXEMPLO UM', '', '')])

    def test_o_que_o_tribunal_informou_sem_data_final(self):
        self.aviso('PESSOA AUTORA EXEMPLO')
        [i] = fonte.intimacoes(self.ana, self.processo.pk).pendentes
        self.assertEqual((i.tipo, i.prazo, i.disponibilizada_em, i.evento, i.prazo_aberto, i.polo_descricao),
                         ('Intimação', '10 dias', DISPONIBILIZADA, 2, True, 'Polo ativo'))
        self.assertNotIn(FINAL, repr(i))
        self.assertFalse(any('documento' in campo for campo in vars(i)))  # o número do documento não sai do fonte

    def test_hora_da_ultima_consulta_completa(self):
        self.aviso('PESSOA AUTORA EXEMPLO')  # a consulta de origem dele não foi interpretada: não conta
        self.consulta(self.ana, datetime(2026, 12, 10, 17, tzinfo=tz.utc))
        self.consulta(self.ana, datetime(2026, 12, 10, 18, tzinfo=tz.utc), tipos='URG')  # só urgentes: não conta
        self.consulta(self.ana, datetime(2026, 12, 10, 19, tzinfo=tz.utc), sucesso=False)
        self.consulta(self.beto, datetime(2026, 12, 10, 20, tzinfo=tz.utc))
        self.assertEqual(fonte.intimacoes(self.ana, self.processo.pk).consultadas_em,
                         datetime(2026, 12, 10, 17, tzinfo=tz.utc))


class NaExecucao(ComAvisos, BaseConsolidacao):
    def test_copiadas_na_montagem(self):
        self.consulta(self.ana, datetime(2026, 12, 10, 17, tzinfo=tz.utc))
        self.aviso('PESSOA AUTORA EXEMPLO', '11144477735', evento=2)
        self.aviso('MINISTÉRIO PÚBLICO', evento=9)  # evento sem documento
        e, _ = self.uma_fase(delta([item(situacao='deferido')]), narrativa())
        e.refresh_from_db()
        com, sem = e.intimacoes
        self.assertEqual((com['polo'], com['ligacao'], com['documento']), ('AT', 'documento', DECISAO))
        self.assertEqual((sem['polo'], sem['documento']), ('ministerio_publico', None))  # docs/0036
        self.assertNotIn(FINAL, str(e.intimacoes))
        self.assertEqual(intimacoes.consultadas(e), 'Intimações consultadas em 10/12/2026 14:00.')
        self.assertEqual(intimacoes.linha(com), 'Intimação, prazo de 10 dias, prazo já aberto no tribunal, '
                                                f'disponibilizada em 08/12/2026, evento 2 [doc:{DECISAO}]')
        self.assertEqual(intimacoes.linha(sem), 'Intimação, prazo de 10 dias, prazo já aberto no tribunal, '
                                                'disponibilizada em 08/12/2026, evento 9. Não foi possível localizar '
                                                'o documento do evento.')
        self.assertEqual(set(intimacoes.por_polo(e)), {'AT', 'ministerio_publico'})
        self.assertNotIn('Intimação', e.versoes.get().markdown)  # fora do texto editável (P5)

    def test_copia_nao_muda_depois(self):
        e, _ = self.uma_fase(delta([item(situacao='deferido')]), narrativa())
        e.refresh_from_db()
        self.assertEqual((e.intimacoes, e.intimacoes_consultadas_em), ([], None))
        self.assertIn('nenhuma consulta completa', intimacoes.consultadas(e))
        self.aviso('PESSOA AUTORA EXEMPLO')
        intimacoes.copiar(e, fonte.intimacoes(self.ana, self.processo.pk))
        e.refresh_from_db()
        self.assertEqual(e.intimacoes, [])
