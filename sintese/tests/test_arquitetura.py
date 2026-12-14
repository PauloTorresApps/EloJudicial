"""Regras de arquitetura do módulo (planos/sintese.md, S0.4), verificadas pelos imports de cada arquivo.

- R1: etapas determinísticas não chamam LLM. Só os módulos de MODULOS_COM_LLM importam `sintese.llm`.
- Só `fonte.py` lê `judicial` e `ingestao`.
- Só `llm.py` importa `openrouter`.

Os modelos se referem aos de outros apps por texto ('judicial.Processo'), sem import. Abrir uma exceção
aqui é mudar o plano: registre o motivo em sintese/docs.
"""
import ast
from pathlib import Path

from django.test import SimpleTestCase

RAIZ = Path(__file__).resolve().parent.parent  # sintese/
PACOTE = 'sintese'
IGNORADOS = {'tests', 'migrations'}

MODULOS_COM_LLM = {
    'sintese.llm', 'sintese.ordenacao', 'sintese.mapeamento', 'sintese.residuo', 'sintese.consolidacao', 'sintese.tasks',
    # Não é etapa do pipeline nem chama o modelo: só cria os perfis (llm.criar_perfis).
    'sintese.management.commands.criar_perfis_sintese',
    # Também não chama o modelo: só soma o uso registrado nas gerações (llm.uso_por_etapa).
    'sintese.management.commands.estatisticas_sintese',
    # Também não chama o modelo: mostra a estimativa (llm.estimar_execucao) e enfileira pelas tarefas.
    'sintese.management.commands.replay_sintese',
    # Também não chama o modelo direto: mostra a estimativa, enfileira pelas tarefas e soma o gasto; o hash do retrato
    # dos perfis vem de llm.hash_do_retrato.
    'sintese.management.commands.avaliar_sintese',
    # As telas não chamam o modelo: só leem a estimativa e o gasto (llm.estimar_execucao, llm.gasto_da_execucao)
    # e enfileiram pelas tarefas.
    'sintese.views',
}
LEITURA_DO_SISTEMA = {'judicial', 'ingestao'}
SO_FONTE = {'sintese.fonte'}
SO_LLM = {'sintese.llm'}


def nome_do_modulo(caminho):
    partes = caminho.relative_to(RAIZ).with_suffix('').parts
    if partes[-1] == '__init__':
        partes = partes[:-1]
    return '.'.join((PACOTE, *partes))


def importados(fonte, modulo, pacote_do_arquivo):
    """Nomes completos de tudo o que o código importa (imports relativos resolvidos)."""
    nomes = set()
    for no in ast.walk(ast.parse(fonte)):
        if isinstance(no, ast.Import):
            nomes.update(a.name for a in no.names)
        elif isinstance(no, ast.ImportFrom):
            if no.level:
                base = pacote_do_arquivo.split('.')
                base = base[:len(base) - (no.level - 1)]
                origem = '.'.join(base + ([no.module] if no.module else []))
            else:
                origem = no.module
            nomes.add(origem)
            nomes.update(f'{origem}.{a.name}' for a in no.names)  # "from . import llm"
    return nomes


def violacoes(modulo, nomes):
    erros = []

    def usa(alvo):
        return any(n == alvo or n.startswith(alvo + '.') for n in nomes)

    if modulo not in MODULOS_COM_LLM and (usa('sintese.llm') or usa('openrouter')):
        erros.append(f'{modulo}: etapa determinística importando a LLM (R1)')
    if modulo not in SO_FONTE:
        erros.extend(f'{modulo}: só sintese/fonte.py lê {app}' for app in sorted(LEITURA_DO_SISTEMA) if usa(app))
    if modulo not in SO_LLM and usa('openrouter'):
        erros.append(f'{modulo}: só sintese/llm.py importa openrouter')
    return erros


def arquivos():
    for caminho in sorted(RAIZ.rglob('*.py')):
        if not IGNORADOS & set(caminho.relative_to(RAIZ).parts):
            yield caminho


class Arquitetura(SimpleTestCase):
    def test_regras_de_import(self):
        erros = []
        for caminho in arquivos():
            modulo = nome_do_modulo(caminho)
            pacote = modulo if caminho.name == '__init__.py' else modulo.rpartition('.')[0]
            erros.extend(violacoes(modulo, importados(caminho.read_text(encoding='utf-8'), modulo, pacote)))
        self.assertEqual(erros, [])

    def test_verificador_acha_as_violacoes(self):
        """Garante que o teste acima não passa por não enxergar nada."""
        casos = {
            'from . import llm': 'R1',
            'from .llm import completar': 'R1',
            'import sintese.llm': 'R1',
            'from openrouter.servico import completar': 'R1',
            'from judicial.models import Processo': 'fonte.py',
            'from ingestao import models': 'fonte.py',
        }
        for codigo, esperado in casos.items():
            with self.subTest(codigo=codigo):
                erros = violacoes('sintese.ordem', importados(codigo, 'sintese.ordem', 'sintese'))
                self.assertTrue(any(esperado in e for e in erros), erros)

    def test_excecoes_previstas(self):
        self.assertEqual(violacoes('sintese.fonte', importados('from judicial import models', '', 'sintese')), [])
        self.assertEqual(violacoes('sintese.llm', importados('from openrouter import servico', '', 'sintese')), [])
        self.assertEqual(violacoes('sintese.mapeamento', importados('from . import llm', '', 'sintese')), [])
        self.assertTrue(violacoes('sintese.mapeamento', importados('from openrouter import servico', '', 'sintese')))
