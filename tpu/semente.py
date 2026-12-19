"""Carga inicial da TPU (tpu/docs/0001 e 0002): movimentos e classes de dados/semente/, que a síntese usava até
2026-12-18.

Assim o sistema funciona logo depois do migrate, sem acesso ao CNJ (inclusive nos testes). Os arquivos são da versão
de 2026-11-05 da TPU e não mudam mais: as atualizações vêm do SGT pelo admin. A carga só preenche uma tabela vazia;
o que já veio do SGT não é tocado. Roda a cada `migrate` (sinal post_migrate).
"""

from pathlib import Path

SEMENTE = Path(__file__).resolve().parent / 'dados' / 'semente'
ARQUIVOS = {'M': 'movimentos.tsv', 'C': 'classes.tsv'}


def carregar(apps=None) -> dict[str, int]:
    """{tabela: itens carregados}, só das tabelas que estavam vazias."""
    if apps is None:
        from django.apps import apps
    Item = apps.get_model('tpu', 'Item')
    carregados = {}
    for tabela, arquivo in ARQUIVOS.items():
        if Item.objects.filter(tabela=tabela).exists():
            continue
        itens = []
        with open(SEMENTE / arquivo, encoding='utf-8') as f:
            for linha in f:
                if linha.startswith('#') or not linha.strip():
                    continue
                codigo, pai, situacao, nome = (linha.rstrip('\n').split('\t') + [''] * 4)[:4]
                itens.append(Item(tabela=tabela, codigo=int(codigo), codigo_pai=int(pai) if pai else None,
                                  situacao=situacao[:1], nome=nome[:500]))
        Item.objects.bulk_create(itens, batch_size=1000)
        carregados[tabela] = len(itens)
    return carregados


def ao_migrar(sender, apps=None, plan=None, **kwargs):
    """post_migrate da TPU: carrega a semente nas tabelas vazias, se a tabela já existe no estado migrado."""
    if plan and all(recuar for _, recuar in plan):
        return
    try:
        apps.get_model('tpu', 'Item')
    except LookupError:
        return
    carregados = carregar(apps)
    if carregados and kwargs.get('verbosity', 1) >= 1:
        print(f'  TPU: carga inicial de dados/semente/ ({carregados}).')
