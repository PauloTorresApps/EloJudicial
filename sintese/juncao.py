"""Junção das extrações de um documento dividido em faixas de páginas (sintese/docs/0013). Sem LLM (regra R1).

Um documento maior que SINTESE['UNIDADES']['MAX_TOKENS'] vira várias unidades (sintese.unidades), em faixas de
páginas com sobreposição, e cada faixa é analisada sozinha pelo MAP. Antes da vinculação, as extrações das faixas
viram uma só extração do documento, que é o que as etapas seguintes leem (vinculos.Pecas, residuo):

- tipo de ato e autor: os da primeira faixa que os identifica (o cabeçalho da peça fica no começo);
- resultado: o da última faixa que decide algo (o dispositivo fica no fim). Duas faixas que decidem de modo
  diferente, ou a última indeterminada depois de outra que decidiu, são divergência: a segunda vira resultado
  indeterminado (falha fechada: o resultado de uma faixa anterior pode ter sido inferido do relatório);
- fatos e itens: os de todas as faixas, sem as repetições (mesmo trecho literal, ou a mesma descrição na página
  repetida entre duas faixas);
- referências: as de todas, sem repetir documento e relação;
- resumo: os das faixas, em ordem, cada um com as páginas;
- incertezas: as de todas, sem repetir.

Um documento numa faixa só passa sem mudança (só ganha `resumos`, `trechos` e `divergencia`).
"""

import re
from dataclasses import dataclass

SEM_DECISAO = ('nao_se_aplica', 'indeterminado')
INDETERMINADO = 'indeterminado'
SEMELHANCA_MINIMA = 0.6  # Jaccard das palavras das descrições, só para a página repetida entre faixas

_ESPACOS = re.compile(r'\s+')
_PALAVRA = re.compile(r'\w{3,}')


@dataclass(frozen=True)
class Faixa:
    """A extração (ExtracaoPeca como dict) de uma unidade e as páginas que a unidade cobre."""
    extracao: dict
    pagina_inicial: int
    pagina_final: int

    @property
    def paginas(self):
        return range(self.pagina_inicial, self.pagina_final + 1)

    def rotulo(self, ordem):
        p = (f'p. {self.pagina_inicial}' if self.pagina_inicial == self.pagina_final
             else f'p. {self.pagina_inicial}–{self.pagina_final}')
        return f'trecho {ordem}, {p}'


def _normal(texto):
    return _ESPACOS.sub(' ', texto or '').strip().casefold()


def _palavras(texto):
    return set(_PALAVRA.findall(_normal(texto)))


def _parecidas(a, b):
    pa, pb = _palavras(a), _palavras(b)
    return bool(pa and pb) and len(pa & pb) / len(pa | pb) >= SEMELHANCA_MINIMA


def paginas_repetidas(faixas):
    """As páginas que estão em mais de uma faixa (a sobreposição de unidades.faixas)."""
    vistas, repetidas = set(), set()
    for f in faixas:
        paginas = set(f.paginas)
        repetidas |= vistas & paginas
        vistas |= paginas
    return repetidas


def _mesmo(a, b, repetidas):
    """Fato ou item repetido: o mesmo trecho literal (um contém o outro) ou, na página repetida entre duas faixas,
    o trecho na mesma página e descrições parecidas."""
    if a.get('tipo') != b.get('tipo'):
        return False
    ta, tb = _normal(a['trecho']['texto']), _normal(b['trecho']['texto'])
    if ta and tb and (ta in tb or tb in ta):
        return True
    pagina = a['trecho']['pagina']
    return pagina == b['trecho']['pagina'] and pagina in repetidas and _parecidas(a['descricao'], b['descricao'])


def _sem_repetir(listas, repetidas, completar=()):
    """Junta as listas na ordem; a repetição fica com a primeira ocorrência, completada nos `completar` vazios."""
    juntos = []
    for lista in listas:
        for novo in lista:
            igual = next((j for j in juntos if _mesmo(j, novo, repetidas)), None)
            if igual is None:
                juntos.append(dict(novo))
                continue
            for campo in completar:
                if igual.get(campo) is None and novo.get(campo) is not None:
                    igual[campo] = novo[campo]
    return juntos


def _primeiro(faixas, campo, vago):
    return next((f.extracao[campo] for f in faixas if f.extracao[campo] != vago), faixas[0].extracao[campo])


def _resultado(faixas):
    """(resultado, divergência): o da última faixa que decide; divergência em texto, '' se não houver."""
    decisivas = [(k, f) for k, f in enumerate(faixas, start=1) if f.extracao['resultado'] not in SEM_DECISAO]
    if not decisivas:
        return faixas[-1].extracao['resultado'], ''
    distintos = {f.extracao['resultado'] for _, f in decisivas}
    if len(distintos) > 1:
        lista = '; '.join(f'{f.rotulo(k)}: {_legivel(f.extracao["resultado"])}' for k, f in decisivas)
        k, ultima = decisivas[-1]
        return ultima.extracao['resultado'], (
            f'os trechos da peça registram resultados diferentes ({lista}); vale o do {ultima.rotulo(k)}, onde '
            'costuma ficar o dispositivo. Confira o resultado na peça.')
    k, ultima = decisivas[-1]
    if faixas[-1].extracao['resultado'] == INDETERMINADO and k < len(faixas):
        return INDETERMINADO, (
            f'o {faixas[-1].rotulo(len(faixas))}, onde costuma ficar o dispositivo, não permitiu dizer o resultado, '
            f'e o {ultima.rotulo(k)} registra {_legivel(ultima.extracao["resultado"])}; o resultado ficou '
            'indeterminado. Confira o resultado na peça.')
    return ultima.extracao['resultado'], ''


def decide(ref):
    """A referência traz o que a peça decidiu sobre o documento (sintese/docs/0049)."""
    return ref.get('resultado', '') not in ('', *SEM_DECISAO)


def _referencias(faixas):
    """As referências das faixas, sem repetir documento e relação. Na repetida vale a primeira, a não ser que uma
    seguinte decida e a primeira não (sintese/docs/0052): a vista dada na faixa 1 não esconde a homologação da 2."""
    referencias, posicao = [], {}
    for f in faixas:
        for ref in f.extracao['referencias']:
            chave = (ref['documento'], ref['relacao'])
            if chave not in posicao:
                posicao[chave] = len(referencias)
                referencias.append(ref)
            elif decide(ref) and not decide(referencias[posicao[chave]]):
                referencias[posicao[chave]] = ref
    return referencias


def _legivel(resultado):
    return resultado.replace('_', ' ')


def juntar(faixas):
    """A extração do documento a partir das faixas analisadas, em ordem. Além dos campos de ExtracaoPeca:
    `resumos` [(rótulo, resumo)], `trechos` (quantas faixas) e `divergencia` (texto, '' se não houver)."""
    if not faixas:
        raise ValueError('nenhuma faixa analisada')
    if len(faixas) == 1:
        extracao = faixas[0].extracao
        return {**extracao, 'resumos': [('', extracao['resumo'])], 'trechos': 1, 'divergencia': ''}
    repetidas = paginas_repetidas(faixas)
    resultado, divergencia = _resultado(faixas)
    referencias = _referencias(faixas)
    incertezas = list(dict.fromkeys(i for f in faixas for i in f.extracao['incertezas']))
    resumos = [(f.rotulo(k), f.extracao['resumo']) for k, f in enumerate(faixas, start=1) if f.extracao['resumo']]
    return {
        'tipo_de_ato': _primeiro(faixas, 'tipo_de_ato', 'outro'),
        'autor': _primeiro(faixas, 'autor', 'indeterminado'),
        'resumo': ' '.join(f'({rotulo}) {texto}' for rotulo, texto in resumos),
        'resultado': resultado,
        'fatos': _sem_repetir([f.extracao['fatos'] for f in faixas], repetidas, completar=('data',)),
        'itens': _sem_repetir([f.extracao['itens'] for f in faixas], repetidas, completar=('destinatario', 'prazo_dias')),
        'referencias': referencias,
        'incertezas': incertezas,
        'resumos': resumos,
        'trechos': len(faixas),
        'divergencia': divergencia,
    }


def faixas_dos_mapeamentos(mapeamentos):
    """{documento.pk: [Faixa]} dos MapeamentoUnidade com extração (com unidade e extracao carregadas), na ordem
    das unidades."""
    por_documento = {}
    for m in sorted(mapeamentos, key=lambda m: (m.unidade.documento_id, m.unidade.ordem)):
        por_documento.setdefault(m.unidade.documento_id, []).append(
            Faixa(m.extracao.resultado, m.unidade.pagina_inicial, m.unidade.pagina_final))
    return por_documento
