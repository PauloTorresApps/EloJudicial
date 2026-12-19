"""Vinculação das peças (planos/sintese.md, S5), camadas 1 a 3: determinísticas, sem LLM (regra R1).

As camadas e o conteúdo estão em sintese/dados/regras_vinculo.toml (validado no 🛑 C3):
1. estrutural: o "Refer. ao Evento N" dos complementos do eproc, seguindo a cadeia por eventos sem peça;
2. extração: as referências que o MAP achou no texto (o tipo da relação vem daqui);
3. regras processuais: só propõem; valem se a extração confirmar o destino, senão viram candidatos da camada 4.

Uma camada mais confiável não é desfeita pelas de baixo. A camada 4 (LLM entre candidatos) fica em
sintese.residuo, para as peças que saem daqui sem vínculo nenhum (`pendentes`).

Documento formal (sintese/dados/tipos_formais.toml) nunca é origem. Como destino, serve de elo: se o
evento dele cita outro, a cadeia segue; se não cita (mandado expedido, intimação), ele mesmo é o destino.
"""

from dataclasses import dataclass, field

from django.db import transaction

from . import juncao
from .comum import identificador
from .models import DocumentoAnalisado, MapeamentoUnidade, Vinculo
from .tabelas import regras_vinculo, tipo_formal, vigencia

Camada, Confianca = Vinculo.Camada, Vinculo.Confianca
RESULTADOS_SEM_DECISAO = ('nao_se_aplica', 'indeterminado')


@dataclass
class Proposta:
    origem: DocumentoAnalisado
    destino: DocumentoAnalisado
    relacao: str
    camada: str
    confianca: str
    evidencias: list = field(default_factory=list)
    trecho: dict | None = None
    resultado: str = ''  # o que a origem decidiu sobre o destino, pela leitura da referência (sintese/docs/0049)

    def vinculo(self, execucao):
        return Vinculo(execucao=execucao, origem=self.origem, destino=self.destino, relacao=self.relacao,
                       resultado=self.resultado, camada=self.camada, confianca=self.confianca,
                       evidencia='; '.join(self.evidencias)[:500], trecho=self.trecho)


class Pecas:
    """Os documentos, eventos e extrações de uma execução, carregados uma vez."""

    def __init__(self, execucao):
        self.execucao = execucao
        self.documentos = list(execucao.documentos.order_by('chave_ordem'))
        self.por_id = {d.id_documento: d for d in self.documentos}
        self.por_evento = {}
        for d in self.documentos:
            self.por_evento.setdefault(d.evento, []).append(d)
        self.movimentos = {m.numero: m for m in execucao.movimentos.all()}
        self.formais = {d.pk for d in self.documentos if tipo_formal(d.descricao)}
        # documento.pk → a extração do documento, com as faixas de páginas já juntadas (sintese.juncao)
        mapeamentos = (MapeamentoUnidade.objects.filter(execucao=execucao, situacao__in=MapeamentoUnidade.COM_EXTRACAO)
                       .select_related('extracao', 'unidade'))
        self.extracoes = {pk: juncao.juntar(faixas) for pk, faixas in juncao.faixas_dos_mapeamentos(mapeamentos).items()}

    def formal(self, documento):
        return documento.pk in self.formais

    def tipo(self, documento):
        """O tipo_de_ato da extração ou, sem extração, a natureza pela tabela."""
        if extracao := self.extracoes.get(documento.pk):
            return extracao['tipo_de_ato']
        return documento.natureza

    def decisorio(self, documento):
        """O documento tem vigência (sintese/docs/0035): decisão, sentença ou acórdão pela leitura, ou um ato que
        decide (termo de audiência com resultado) de tipo decisório no tribunal."""
        regra = vigencia()
        tipo = self.tipo(documento)
        if tipo in regra['decisorios']:
            return True
        return (tipo in regra.get('decisorios_quando_decidem', ()) and bool(documento.natureza)
                and bool(self.resultado(documento)))

    def resultado(self, documento):
        """O resultado decidido na peça ('' se ela não decide); nas peças em faixas, o da junção (sintese.juncao)."""
        resultado = self.extracoes.get(documento.pk, {}).get('resultado', '')
        return '' if resultado in RESULTADOS_SEM_DECISAO else resultado

    def resultado_do_vinculo(self, vinculo):
        """O que a origem decidiu sobre o destino ('' se não decidiu): o resultado da referência, quando a leitura o
        traz (sintese/docs/0049); `nao_se_aplica` é não ter decidido. Sem ele (outras camadas, extrações anteriores) ou
        `indeterminado` (a leitura não soube dizer, sintese/docs/0052), o da peça inteira."""
        if vinculo.resultado in ('', 'indeterminado'):
            return self.resultado(vinculo.origem)
        return '' if vinculo.resultado in RESULTADOS_SEM_DECISAO else vinculo.resultado

    def peca_do_evento(self, numero):
        """A peça principal do evento: o primeiro documento não formal."""
        return next((d for d in self.por_evento.get(numero, []) if not self.formal(d)), None)

    def destinos(self, numero, max_saltos):
        """[(documento, saltos)] a que o evento citado leva, pela cadeia de "Refer." (camada 1)."""
        achados, vistos, pilha = [], set(), [(numero, 0)]
        while pilha:
            n, saltos = pilha.pop(0)
            if n in vistos:
                continue
            vistos.add(n)
            if peca := self.peca_do_evento(n):
                achados.append((peca, saltos))
                continue
            seguintes = self.movimentos[n].eventos_referidos if n in self.movimentos else []
            if seguintes and saltos < max_saltos:
                pilha.extend((r, saltos + 1) for r in seguintes)
            elif documentos := self.por_evento.get(n):
                achados.append((documentos[0], saltos))  # fim da cadeia num documento formal
        return achados

    def anteriores(self, documento):
        """Os documentos não formais anteriores, do mais próximo ao mais antigo."""
        return [d for d in reversed(self.documentos[:self.documentos.index(documento)]) if not self.formal(d)]


# --- camadas --------------------------------------------------------------------------------------

def _estrutural(pecas, propostas):
    regras = regras_vinculo()['estrutural']
    por_codigo = {c: r['relacao'] for r in regras.get('relacao_por_movimento', []) for c in r['codigos_tpu']}
    for mv in sorted(pecas.movimentos.values(), key=lambda m: m.numero):
        origem = pecas.peca_do_evento(mv.numero) if mv.eventos_referidos else None
        if origem is None:
            continue
        relacao = por_codigo.get(mv.codigo_tpu, regras['relacao'])
        for numero in mv.eventos_referidos:
            for destino, saltos in pecas.destinos(numero, regras['max_saltos']):
                if destino.chave_ordem >= origem.chave_ordem or (origem.pk, destino.pk) in propostas:
                    continue
                cadeia = f', seguindo {saltos} referência(s)' if saltos else ''
                propostas[origem.pk, destino.pk] = Proposta(
                    origem, destino, relacao, Camada.ESTRUTURAL, regras['confianca'],
                    [f'Refer. ao evento {numero}{cadeia}'])


def _anexos(pecas, propostas):
    """O anexo complementa a peça que o juntou (sintese/docs/0057): o vinculado pelo tribunal, ou o documento de apoio
    juntado no mesmo evento, depois da peça de parte que é a principal do evento. Decisão nunca é anexo."""
    regras = regras_vinculo()['anexo']
    for origem in pecas.documentos:
        if pecas.formal(origem) or pecas.decisorio(origem):
            continue
        principal = None
        if origem.id_principal and origem.id_principal != origem.id_documento:
            principal = pecas.por_id.get(origem.id_principal)
            confianca, evidencia = regras['confianca_do_tribunal'], 'anexo da peça, pelo tribunal'
        elif origem.evento is not None and pecas.tipo(origem) in regras['anexos']:
            candidata = pecas.peca_do_evento(origem.evento)
            if candidata is not None and candidata != origem and pecas.tipo(candidata) in regras['principais']:
                principal = candidata
                confianca, evidencia = regras['confianca_do_evento'], 'juntado com a peça, no mesmo evento'
        if principal is None or principal.chave_ordem >= origem.chave_ordem or (origem.pk, principal.pk) in propostas:
            continue
        propostas[origem.pk, principal.pk] = Proposta(origem, principal, regras['relacao'], Camada.ESTRUTURAL,
                                                      confianca, [evidencia])


def _extracao(pecas, propostas):
    confianca = regras_vinculo()['extracao']['confianca']
    for origem in pecas.documentos:
        if pecas.formal(origem):
            continue
        for ref in pecas.extracoes.get(origem.pk, {}).get('referencias', []):
            destino = pecas.por_id.get(identificador(ref['documento']))
            if destino is None or destino.chave_ordem >= origem.chave_ordem:
                continue
            relacao, resultado = relacao_da_referencia(ref), ref.get('resultado', '')
            if (proposta := propostas.get((origem.pk, destino.pk))) is None:
                propostas[origem.pk, destino.pk] = Proposta(
                    origem, destino, relacao, Camada.EXTRACAO, confianca, ['citada na peça'], ref['trecho'], resultado)
            elif proposta.camada == Camada.ESTRUTURAL and proposta.trecho is None:
                proposta.relacao, proposta.trecho, proposta.resultado = relacao, ref['trecho'], resultado
                proposta.evidencias.append('confirmada pela análise da peça')
            elif juncao.decide(ref) and not juncao.decide({'resultado': proposta.resultado}) and proposta.trecho:
                # outra referência da peça ao mesmo documento, a que decide (sintese/docs/0052)
                proposta.relacao, proposta.trecho, proposta.resultado = relacao, ref['trecho'], resultado


def relacao_da_referencia(ref):
    """A relação da referência lida. "aprecia" é decidir sobre o documento: a referência "aprecia" cujo resultado diz
    que a peça não decidiu sobre ele (só deu vista, intimou, mencionou) vale como "menciona" (sintese/docs/0049). Sem
    o resultado (extração anterior à 0049), fica a relação lida."""
    if ref['relacao'] == 'aprecia' and ref.get('resultado') == 'nao_se_aplica':
        return 'menciona'
    return ref['relacao']


def _processual(pecas, propostas):
    """Confirma vínculos da extração ou devolve os candidatos {origem.pk: [destino, ...]} para a camada 4."""
    candidatos = {}
    for regra in regras_vinculo()['processual']['regras']:
        for origem in pecas.documentos:
            if pecas.formal(origem) or pecas.tipo(origem) not in regra['origem']:
                continue
            if codigos := regra.get('codigos_tpu_do_evento'):
                mv = pecas.movimentos.get(origem.evento)
                if mv is None or mv.codigo_tpu not in codigos:
                    continue
            destino = next((d for d in pecas.anteriores(origem) if pecas.tipo(d) in regra['destino']), None)
            if destino is None:
                continue
            proposta = propostas.get((origem.pk, destino.pk))
            if proposta is not None:
                proposta.evidencias.append(f'regra processual: {pecas.tipo(origem)} {regra["relacao"]} '
                                           f'{pecas.tipo(destino)}')
            else:
                candidatos.setdefault(origem.pk, [])
                if destino not in candidatos[origem.pk]:
                    candidatos[origem.pk].append(destino)
    return candidatos


# --- entrada --------------------------------------------------------------------------------------

def propor(pecas):
    """As propostas das camadas 1 e 2 (confirmadas pela 3) e os candidatos da camada 3 por origem."""
    propostas = {}
    _estrutural(pecas, propostas)
    _anexos(pecas, propostas)
    _extracao(pecas, propostas)
    candidatos = _processual(pecas, propostas)
    return propostas, candidatos


def citados_no_texto(pecas, documento):
    """Os documentos não formais anteriores dos eventos que o texto da peça cita ("o cálculo juntado no evento 74"), na
    ordem do processo (sintese/docs/0058)."""
    from . import citados  # o módulo de citados usa o mapeamento, que não pode vir antes destas classes
    eventos = citados.eventos_citados(citados.texto_da_peca(documento))
    return [d for d in pecas.documentos if d.evento in eventos and d.chave_ordem < documento.chave_ordem
            and not pecas.formal(d)]


def candidatos_do_residuo(pecas, documento, propostos):
    """Os candidatos da camada 4, até o limite: os dos eventos que a peça cita (sintese/docs/0058), os propostos pela
    camada 3 e os anteriores mais próximos."""
    limite = regras_vinculo()['residuo']['max_candidatos']
    lista = []
    for d in [*citados_no_texto(pecas, documento), *propostos, *pecas.anteriores(documento)]:
        if len(lista) >= limite:
            break
        if d not in lista:
            lista.append(d)
    return lista


def vincular(execucao):
    """Grava os vínculos das camadas 1–3 e devolve {documento.pk: [id_documento dos candidatos]} das peças que
    vão à camada 4: não formais, analisadas pelo MAP, sem nenhum vínculo e com alguma peça anterior.
    Idempotente: se a execução já tem vínculos das camadas 1–3, não grava de novo."""
    pecas = Pecas(execucao)
    propostas, candidatos = propor(pecas)
    with transaction.atomic():
        if not execucao.vinculos.exclude(camada=Camada.RESIDUO).exists():
            Vinculo.objects.bulk_create(p.vinculo(execucao) for p in propostas.values())
    com_vinculo = {origem for origem, _ in propostas}
    pendentes = {}
    for d in pecas.documentos:
        if pecas.formal(d) or d.pk in com_vinculo or d.pk not in pecas.extracoes:
            continue
        if lista := candidatos_do_residuo(pecas, d, candidatos.get(d.pk, [])):
            pendentes[d.pk] = [c.id_documento for c in lista]
    return pendentes
