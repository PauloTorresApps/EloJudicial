"""Perspectiva da síntese (sintese/docs/0012): a parte cujo interesse orienta a redação, escolhida pelo usuário.

O usuário sempre escolhe, ao gerar, uma das partes do processo (fonte.partes) ou a visão neutra. A escolha fica
na execução (`Execucao.perspectiva`: nome, polo e descrição do polo; {} é a visão neutra). Ela orienta só a
narrativa de cada fase (consolidacao._narrar), por uma instrução do código, e não o prompt do perfil: vale para
os perfis já criados. A análise das peças (cache da 0006), o estado e a verificação continuam neutros.
"""

NEUTRA = 'neutra'


class PerspectivaInvalida(Exception):
    """A opção escolhida não é mais uma parte do processo (o processo foi atualizado depois da tela)."""


def chave(perspectiva):
    """O valor da opção na tela: 'polo|nome' ou 'neutra'."""
    if not perspectiva:
        return NEUTRA
    return f'{perspectiva["polo"]}|{perspectiva["nome"]}'


def de_parte(parte):
    return {'nome': parte.nome, 'polo': parte.polo, 'polo_descricao': parte.polo_descricao}


def escolher(partes, valor):
    """A perspectiva da opção `valor` entre as partes; PerspectivaInvalida se ela não existir."""
    if valor == NEUTRA:
        return {}
    for parte in partes:
        if chave(de_parte(parte)) == valor:
            return de_parte(parte)
    raise PerspectivaInvalida('Escolha a perspectiva da síntese entre as partes do processo.')


def opcoes(partes):
    """[(descrição do polo, [(valor, nome)])], na ordem do processo, para a tela de escolha."""
    grupos = {}
    for parte in partes:
        grupos.setdefault(parte.polo_descricao, []).append((chave(de_parte(parte)), parte.nome))
    return list(grupos.items())


def rotulo(perspectiva):
    if not perspectiva:
        return 'visão neutra (nenhuma parte)'
    return f'{perspectiva["nome"]} ({perspectiva["polo_descricao"].lower()})'


def instrucao(perspectiva):
    """A mensagem que orienta a narrativa da fase para o interesse da parte; '' na visão neutra."""
    if not perspectiva:
        return ''
    return (
        'PERSPECTIVA DA SÍNTESE\n\n'
        f'Esta síntese é lida por quem acompanha o processo no interesse de {perspectiva["nome"]}, '
        f'parte no polo "{perspectiva["polo_descricao"]}". Redija a narrativa da fase sob essa perspectiva: '
        'dê destaque ao que essa parte precisa saber sobre o andamento: os pedidos dela e os feitos contra ela, '
        'as decisões que a favorecem ou a prejudicam, as determinações, os prazos e as obrigações dirigidos a ela, '
        'e o que ainda depende dela ou está pendente para ela. Os atos que não a afetam podem ser mencionados '
        'de forma breve.\n'
        'A perspectiva muda o destaque, não os fatos: mantenha a ordem cronológica, cite todas as decisões da '
        'fase, não opine sobre o mérito, não aconselhe e não invente nada que não esteja nas informações recebidas.'
    )
