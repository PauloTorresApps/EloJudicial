"""Perspectiva da síntese: o polo cujo interesse orienta a redação (sintese/docs/0012, 0014 e 0015).

O usuário sempre escolhe, ao gerar, um dos polos do processo (autor, réu, terceiro…, qualquer que seja o número de
partes e de representantes nele) ou a visão neutra. A escolha fica na execução (`Execucao.perspectiva`: polo e
descrição do polo; {} é a visão neutra). As execuções anteriores à 0015 guardam uma parte (nome, polo e descrição
do polo) e valem como o polo dessa parte.

Na narrativa de cada fase (consolidacao._narrar), a perspectiva só dá o destaque, por uma instrução do código, e
não o prompt do perfil: vale para os perfis já criados. A avaliação do ponto de vista (pendências e riscos do polo)
fica na Olhadinha (planos/olhadinha.md). A análise das peças (cache da 0006), o estado e a verificação continuam
neutros.
"""

from dataclasses import dataclass

from .fonte import POLOS

NEUTRA = 'neutra'


class PerspectivaInvalida(Exception):
    """A opção escolhida não é mais um polo do processo (o processo foi atualizado depois da tela)."""


@dataclass(frozen=True)
class Polo:
    """Uma opção da tela: o polo, como o tribunal o nomeia, e as partes dele, na ordem do processo."""
    codigo: str
    descricao: str
    partes: tuple[str, ...]


def polos(partes):
    """Os polos do processo, na ordem em que aparecem, cada um com as suas partes. `partes`: fonte.ParteDoProcesso
    ou os dicts de `Execucao.partes`."""
    por_codigo = {}
    for parte in partes:
        codigo, descricao, nome = _campos(parte)
        atual = por_codigo.get(codigo)
        por_codigo[codigo] = Polo(codigo, atual.descricao if atual else descricao,
                                  (atual.partes if atual else ()) + (nome,))
    return list(por_codigo.values())


def _campos(parte):
    if isinstance(parte, dict):
        return parte['polo'], parte['polo_descricao'], parte['nome']
    return parte.polo, parte.polo_descricao, parte.nome


def de_polo(polo):
    return {'polo': polo.codigo, 'polo_descricao': polo.descricao}


def chave(perspectiva):
    """O valor da opção na tela: o código do polo ou 'neutra'. A perspectiva de uma parte (anterior à 0015) dá o
    polo dela."""
    if not perspectiva:
        return NEUTRA
    return perspectiva['polo']


def escolher(partes, valor):
    """A perspectiva da opção `valor` entre os polos das partes; PerspectivaInvalida se ele não existir."""
    if valor == NEUTRA:
        return {}
    for polo in polos(partes):
        if polo.codigo == valor:
            return de_polo(polo)
    raise PerspectivaInvalida('Escolha a perspectiva da síntese entre os polos do processo.')


def opcoes(partes):
    """[{valor, nome, partes}] para a tela de escolha, na ordem do processo: o valor é o código do polo, que a tela
    não mostra; o nome é o do tribunal (nome_do_polo)."""
    return [{'valor': polo.codigo, 'nome': nome_do_polo(de_polo(polo)), 'partes': polo.partes} for polo in polos(partes)]


def nome_do_polo(perspectiva):
    """O polo como o usuário o lê: o nome dado pelo tribunal e, se ele não disser qual é o lado, o lado entre
    parênteses ("AUTOR (polo ativo)"). Nunca o código."""
    descricao, generico = perspectiva['polo_descricao'].strip(), POLOS.get(perspectiva['polo'], '')
    if not descricao:  # o tribunal manda polos sem descrição (V7); a leitura já completa, isto é defesa
        return generico or 'Outros participantes'
    if not generico or descricao.casefold() == generico.casefold():
        return descricao
    return f'{descricao} ({generico.lower()})'


def rotulo(perspectiva):
    if not perspectiva:
        return 'visão neutra (nenhum polo)'
    if 'nome' in perspectiva:  # execução anterior à 0015: o registro mostra a parte escolhida então
        return f'{perspectiva["nome"]} ({perspectiva["polo_descricao"].lower()})'
    return nome_do_polo(perspectiva)


def instrucao(perspectiva):
    """A mensagem que orienta o destaque da narrativa da fase para o interesse do polo; '' na visão neutra.

    Fala do polo pelo código e pelo nome que o índice usa, sem os nomes das partes: num processo acima do teto de
    sigilo, o índice não os traz, e a instrução não pode trazê-los."""
    if not perspectiva:
        return ''
    polo = f'{perspectiva["polo"]} · {perspectiva["polo_descricao"]}'
    return (
        'PERSPECTIVA DA SÍNTESE\n\n'
        f'Esta síntese é lida por quem acompanha o processo no interesse do polo "{polo}" (como aparece na lista de '
        'partes do índice), qualquer que seja o número de partes e de representantes nele. Redija a narrativa da '
        'fase sob essa perspectiva: dê destaque ao que esse polo precisa saber sobre o andamento: os pedidos das '
        'partes dele e os feitos contra elas, as decisões que as favorecem ou as prejudicam, as determinações, os '
        'prazos e as obrigações dirigidos a elas ou aos seus representantes, e o que ainda depende delas ou está '
        'pendente para elas. Os atos que não afetam o polo podem ser mencionados de forma breve.\n'
        'A perspectiva muda o destaque, não os fatos: mantenha a ordem cronológica, cite todas as decisões da '
        'fase, não opine sobre o mérito, não aconselhe e não invente nada que não esteja nas informações recebidas.'
    )
