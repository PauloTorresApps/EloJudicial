"""A árvore da TPU para o resto do sistema (ex.: as fases da síntese): {código: pai} e {código: nome} por tabela.

Lida do banco e guardada na memória do processo. Cada processo confere, no máximo a cada VERIFICAR_A_CADA
segundos, se houve sincronização nova; assim, os workers passam a usar a TPU nova sem reiniciar. Os itens
fora da TPU atual (removido_em) continuam na árvore: processos antigos ainda usam os códigos deles.
"""

from time import monotonic

from .models import Item, Sincronizacao, Tabela

VERIFICAR_A_CADA = 60  # segundos
NOMES_DAS_TABELAS = {'assuntos': Tabela.ASSUNTOS, 'classes': Tabela.CLASSES, 'movimentos': Tabela.MOVIMENTOS}

_memoria = {}  # tabela -> (marca, {código: pai}, {código: nome})
_conferido = {}  # tabela -> monotonic() da última conferência da marca


def _tabela(tabela):
    return NOMES_DAS_TABELAS.get(tabela, tabela)


def _marca():
    """Muda a cada sincronização concluída (e é None só com a carga inicial)."""
    return (Sincronizacao.objects.filter(situacao=Sincronizacao.Situacao.CONCLUIDA)
            .order_by('-pk').values_list('pk', flat=True).first())


def _carregar(tabela):
    tabela = _tabela(tabela)
    guardado = _memoria.get(tabela)
    if guardado is not None and monotonic() - _conferido.get(tabela, 0) < VERIFICAR_A_CADA:
        return guardado
    marca = _marca()
    _conferido[tabela] = monotonic()
    if guardado is not None and guardado[0] == marca:
        return guardado
    pais, nomes = {}, {}
    for codigo, pai, nome in Item.objects.filter(tabela=tabela).values_list('codigo', 'codigo_pai', 'nome'):
        pais[codigo] = pai
        nomes[codigo] = nome
    _memoria[tabela] = guardado = (marca, pais, nomes)
    return guardado


def pais(tabela):
    """{código: código do pai} da tabela ('movimentos', 'classes', 'assuntos' ou 'M', 'C', 'A')."""
    return _carregar(tabela)[1]


def nomes(tabela):
    """{código: nome} da tabela."""
    return _carregar(tabela)[2]


def ancestrais(tabela, codigo):
    """O código e os seus ancestrais, do próprio à raiz; [] se o código não existir."""
    arvore = pais(tabela)
    cadeia = []
    while codigo is not None and codigo in arvore and codigo not in cadeia:
        cadeia.append(codigo)
        codigo = arvore[codigo]
    return cadeia


def limpar():
    """Esquece a árvore guardada na memória deste processo (depois de uma sincronização, ou nos testes)."""
    _memoria.clear()
    _conferido.clear()
