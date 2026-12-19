"""Leitura vazia do MAP (sintese/docs/0056). Determinístico, sem LLM (regra R1).

A leitura de uma peça com texto não pode vir sem resumo. A de uma peça de várias páginas, lida inteira numa unidade,
não pode vir sem fatos e sem itens. Quando isso acontece, a conferência pede uma nova leitura uma vez. Se o modelo
insistir, a leitura é aceita com a ressalva CONFIRMADA nas incertezas: há peça que de fato não relata nada (uma lista
de anexos, uma tabela), e recusar de vez a faria falhar. A verificação da síntese avisa as que ficaram vazias
(alerta `leitura_vazia`), e a leitura vazia sem a ressalva, gravada antes desta regra, não é reaproveitada.

Os limites estão em sintese/dados/verificacao.toml, seção [leitura_vazia].
"""

from .tabelas import verificacao

CONFIRMADA = 'Lida de novo a pedido da conferência'


def _campo(extracao, nome, padrao):
    return extracao.get(nome, padrao) if isinstance(extracao, dict) else getattr(extracao, nome, padrao)


def faltas(extracao, paginas, tokens, peca_inteira):
    """O que falta na leitura ('o resumo', 'os fatos e os itens'), pelos limites da tabela. Leitura sem o campo
    resumo (registro incompleto) não é julgada."""
    if _campo(extracao, 'resumo', None) is None:
        return []
    regra = verificacao()['leitura_vazia']
    saida = []
    if not _campo(extracao, 'resumo', '').strip() and tokens >= regra['tokens_minimos_resumo']:
        saida.append('o resumo')
    if (peca_inteira and not _campo(extracao, 'fatos', []) and not _campo(extracao, 'itens', [])
            and paginas >= regra['paginas_minimas'] and tokens >= regra['tokens_minimos']):
        saida.append('os fatos e os itens')
    return saida


def faltas_da_unidade(extracao, unidade):
    return faltas(extracao, unidade.pagina_final - unidade.pagina_inicial + 1, unidade.tokens,
                  unidade.documento.unidades.count() == 1)


def confirmada(extracao):
    return any(i.startswith(CONFIRMADA) for i in _campo(extracao, 'incertezas', []) or [])


def aproveitavel(extracao, unidade):
    """A leitura gravada pode ser reaproveitada: não está vazia, ou o modelo já confirmou que está."""
    return confirmada(extracao) or not faltas_da_unidade(extracao, unidade)


def pedido(faltando, unidade):
    paginas = unidade.pagina_final - unidade.pagina_inicial + 1
    return (f'a leitura veio sem {" e sem ".join(faltando)}, mas a peça tem {paginas} página(s) de texto. Leia a peça '
            'inteira de novo e registre o que ela relata (fatos) e o que pede, determina, fixa como prazo ou impõe '
            '(itens), com o resumo. Se ela de fato não traz nada disso, responda de novo do mesmo jeito')


def ressalva(faltando):
    return f'{CONFIRMADA}: o texto não traz {" nem ".join(faltando)}.'
