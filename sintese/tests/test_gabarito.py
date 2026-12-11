"""Conferência do quadro da Olhadinha contra o gabarito (planos/olhadinha.md, E9)."""
import tempfile
import tomllib
from io import StringIO
from pathlib import Path

from django.core.management import call_command

from sintese import gabarito
from sintese.tests.test_olhadinha import ComPolos

EXEMPLO = Path(gabarito.__file__).resolve().parent / 'avaliacao' / 'exemplo.toml'


class Gabarito(ComPolos):
    def caso(self, texto):
        arquivo = tempfile.NamedTemporaryFile('w', suffix='.toml', delete=False, encoding='utf-8')
        arquivo.write(texto)
        arquivo.close()
        self.addCleanup(Path(arquivo.name).unlink)
        return arquivo.name

    def test_exemplo_e_toml_valido(self):
        dados = tomllib.loads(EXEMPLO.read_text(encoding='utf-8'))
        self.assertEqual({'caso', 'processo', 'visoes', 'decisoes', 'esperado', 'proibido'} - set(dados), set())

    def test_caso_que_confere(self):
        e = self.gerar_com_polos()
        numero = e.sintese.processo.numero
        r = gabarito.conferir(self.caso(f'''
caso = 9
processo = "{numero}"
visoes = ["neutra", "AT", "PA"]
situacao_do_processo = "em_andamento"
[decisoes]
"2.1" = "vigente"
[[esperado]]
pergunta = 5
visao = "PA"
contem = "Apresentar defesa"
[[proibido]]
pergunta = 5
contem = "não precisa"
'''))
        self.assertEqual(r.falhas, [])
        self.assertEqual(r.conferidos, 2 + 1 + 3)

    def test_caso_que_falha(self):
        e = self.gerar_com_polos()
        r = gabarito.conferir(self.caso(f'''
caso = 1
execucao = {e.pk}
visoes = ["AT"]
situacao_do_processo = "suspenso"
[decisoes]
"2.1" = "modificada_por_embargos"
[[esperado]]
pergunta = 5
contem = "Apresentar defesa"
'''))
        self.assertEqual(len(r.falhas), 3)
        self.assertIn('esperada suspenso, obtida em_andamento', r.falhas[0])
        self.assertIn('pergunta 5, visão AT: falta "Apresentar defesa"', r.falhas[2])

    def test_processo_sem_execucao(self):
        r = gabarito.conferir(self.caso('caso = 2\nprocesso = "0000000-00.0000.0.00.0000"\n'))
        self.assertIn('nenhuma execução', r.falhas[0])

    def test_comando_sai_com_erro_quando_falha(self):
        e = self.gerar_com_polos()
        saida = StringIO()
        with self.assertRaises(SystemExit) as fim:
            call_command('conferir_olhadinha', self.caso(f'caso = 3\nexecucao = {e.pk}\n'
                                                         'situacao_do_processo = "extinto"\n'), stdout=saida)
        self.assertEqual(fim.exception.code, 1)
        self.assertIn('0 de 1 caso(s) conferem.', saida.getvalue())
