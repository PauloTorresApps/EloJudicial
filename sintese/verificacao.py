"""Verificação da síntese (planos/sintese.md, S8): regras determinísticas e escore, sem LLM (regra R1).

Confere o que a LLM produziu (estado e narrativas, com os [doc:<id>] internos) contra os dados estruturados:
o retrato, as extrações, os vínculos e a vigência. Nada de listas de palavras: as regras olham as citações e
as situações. Conteúdo em sintese/dados/verificacao.toml (provisório até o C4).

As regras do plano que nascem antes ficam onde nascem: decisao_nao_ingerida, bloqueado_por_sigilo,
sigilo_nao_informado, numeracao_mudou, ordinal_ambiguo, integridade_divergente e autos_apartados no
retrato; bloco_nao_segmentado nas unidades; falha_extracao é o peca_nao_analisada do MAP, que também grava
resultado_divergente_entre_trechos (sintese.juncao);
vinculo_indeterminado na vinculação. Aqui ficam as que conferem a saída da consolidação.
"""

from django.db import transaction

from .comum import numero_exibido
from .estado import citacoes
from .fases import fase_do_evento
from .models import Alerta, EstadoFase, Execucao, NarrativaFase, StatusDecisao, UnidadeAnalise
from .tabelas import verificacao, vigencia
from .vigencia import calcular as calcular_vigencia
from .vinculos import Pecas

Nivel = Alerta.Nivel


class Verificador:
    def __init__(self, execucao):
        self.execucao = execucao
        self.pecas = Pecas(execucao)
        self.por_id = self.pecas.por_id
        self.tabela = verificacao()
        self.estados = list(EstadoFase.objects.filter(execucao=execucao).select_related('fase').order_by('fase__ordem'))
        self.narrativas = {}
        for n in NarrativaFase.objects.filter(execucao=execucao).select_related('fase').order_by('versao'):
            self.narrativas[n.fase_id] = n  # a versão mais nova
        self.alertas = []

    def alerta(self, regra, nivel, documentos, mensagem):
        self.alertas.append(Alerta(execucao=self.execucao, regra=regra, nivel=nivel,
                                   documentos=sorted(set(documentos)), mensagem=mensagem))

    def nome(self, id_documento):
        d = self.por_id.get(id_documento)
        return f'evento {d.numero_exibido} ({d.descricao or "tipo não informado"})' if d else 'documento desconhecido'

    def do_juizo(self, id_documento):
        d = self.por_id.get(id_documento)
        return d is not None and self.pecas.tipo(d) in self.tabela['atos_do_juizo']

    # --- regras -----------------------------------------------------------------------------------

    def citacao_inexistente(self):
        citados = set()
        for n in self.narrativas.values():
            citados.update(citacoes(n.texto))
        for e in self.estados:
            for item in e.estado.get('itens', {}).values():
                citados.update(item['documentos'])
        if faltando := sorted(c for c in citados if c not in self.por_id):
            self.alerta('citacao_inexistente', Nivel.ERRO, [],
                        f'{len(faltando)} citação(ões) a documento que não está no processo.')

    def itens_do_estado(self):
        """[(fase, chave, item, entrada do histórico daquela fase)] de todas as fases."""
        for e in self.estados:
            if e.situacao != EstadoFase.Situacao.CONSOLIDADA:
                continue
            for chave, item in e.estado.get('itens', {}).items():
                for entrada in item['historico']:
                    if entrada['fase'] == e.fase.ordem:
                        yield e.fase, chave, item, entrada

    def natureza_e_contradicao(self):
        decididas = set(self.tabela['situacoes_decididas'])
        contradicoes = self.tabela['contradicoes']
        # Decisão que leva pedidos a situações diferentes na mesma fase decide coisas distintas (ex.: indefere a
        # absolvição sumária e defere o prosseguimento): o resultado único da extração não serve para comparar.
        situacoes_por_decisao = {}
        for fase, _, item, entrada in self.itens_do_estado():
            if item['categoria'] == 'pedido' and entrada['situacao'] in decididas:
                for d in entrada['documentos']:
                    situacoes_por_decisao.setdefault((fase.ordem, d), set()).add(entrada['situacao'])
        for fase, chave, item, entrada in self.itens_do_estado():
            if item['categoria'] != 'pedido':
                continue
            docs = entrada['documentos']
            if entrada['situacao'] in decididas and not any(map(self.do_juizo, docs)):
                self.alerta('citacao_natureza_incompativel', Nivel.AVISO, docs,
                            f'Fase {fase.ordem}: o pedido "{item["descricao"][:120]}" aparece como '
                            f'{entrada["situacao"].replace("_", " ")} citando só '
                            + ', '.join(self.nome(d) for d in docs) + ', que não é ato do juízo.')
            # Só é contradição se nenhuma decisão citada sustenta a situação: o item pode citar a que deferiu e
            # uma posterior que decidiu outra coisa (no 193, a progressão deferida no evento 89.1 e a regressão do
            # 127.1, que indeferiu a justificativa da falta grave).
            com_resultado = {}
            for d in docs:
                if not self.do_juizo(d) or len(situacoes_por_decisao.get((fase.ordem, d), ())) > 1:
                    continue
                if resultado := self.pecas.resultado(self.por_id[d]):
                    com_resultado[d] = resultado
            contrarios = contradicoes.get(entrada['situacao'], ())
            if com_resultado and all(r in contrarios for r in com_resultado.values()):
                self.alerta('contradicao_resultado', Nivel.AVISO, list(com_resultado),
                            f'Fase {fase.ordem}: o pedido "{item["descricao"][:120]}" aparece como '
                            f'{entrada["situacao"].replace("_", " ")}, mas '
                            + '; '.join(f'a análise de {self.nome(d)} registra o resultado {r.replace("_", " ")}'
                                        for d, r in com_resultado.items()) + '.')

    def omissao_ato_decisorio(self):
        decisorios = set(vigencia()['decisorios'])
        fases = {e.fase.pk: e.fase for e in self.estados}
        lista = list(self.execucao.fases.order_by('ordem'))
        for d in self.pecas.documentos:
            if d.pk not in self.pecas.extracoes or self.pecas.tipo(d) not in decisorios:
                continue
            fase = fase_do_evento(lista, d.evento)
            narrativa = self.narrativas.get(fase.pk) if fase else None
            if fase and fase.pk in fases and narrativa and narrativa.origem == NarrativaFase.Origem.LLM \
                    and d.id_documento not in citacoes(narrativa.texto):
                self.alerta('omissao_ato_decisorio', Nivel.AVISO, [d.id_documento],
                            f'A narrativa da fase {fase.ordem} não menciona a decisão do {self.nome(d.id_documento)}.')

    def vigencia_incorreta(self):
        if not self.estados:
            return
        final = self.estados[-1].estado.get('decisoes', {})
        oficial = {s.documento.id_documento: s.situacao
                   for s in StatusDecisao.objects.filter(execucao=self.execucao).select_related('documento')}
        if divergentes := sorted(i for i in set(final) | set(oficial) if final.get(i) != oficial.get(i)):
            self.alerta('vigencia_incorreta', Nivel.ERRO, divergentes,
                        'A vigência das decisões no estado final não confere com a calculada: '
                        + ', '.join(self.nome(i) for i in divergentes) + '.')

    def efeitos(self):
        """Os efeitos sobre decisões registrados no estado da última fase (vazio sem fase consolidada)."""
        return self.estados[-1].estado.get('efeitos', []) if self.estados else []

    def vigencia_conflitante(self):
        """Fontes da vigência (movimento do tribunal, leitura das peças, recurso) que discordam sobre uma decisão
        no mesmo evento; vale a mais confiável (sintese/docs/0021)."""
        vinculos = list(self.execucao.vinculos.select_related('destino'))
        rotulos = dict(StatusDecisao.Situacao.choices)
        origens = dict(StatusDecisao.Origem.choices)

        def dito(proposta):
            situacao = rotulos.get(proposta.situacao, 'sem mudança').lower() if proposta.situacao else 'sem mudança'
            return f'{origens[proposta.origem].lower()}: {situacao}'

        for c in calcular_vigencia(self.pecas, vinculos, self.efeitos()).conflitos:
            documentos = [c.decisao.id_documento] + [p.produtor.id_documento for p in [c.escolhida, *c.descartadas]
                                                     if p.produtor is not None]
            evento = f' no evento {c.evento}' if c.evento else ''
            self.alerta('vigencia_conflitante', Nivel.AVISO, documentos,
                        f'A situação da decisão do {self.nome(c.decisao.id_documento)}{evento} diverge entre as fontes. '
                        f'Valeu {dito(c.escolhida)}; descartado: ' + '; '.join(map(dito, c.descartadas)) + '.')

    def efeito_sem_amparo(self):
        """Efeito sobre decisão citando peça que não é do juízo ou tribunal, decisão que não é ato decisório ou
        decisão que não é anterior à peça (rede de segurança: sintese.estado já recusa esses deltas)."""
        decisorios = set(vigencia()['decisorios'])
        for e in self.efeitos():
            decisao = self.por_id.get(e['decisao'])
            pecas = [self.por_id.get(d) for d in e['documentos']]
            motivo = ''
            if decisao is None or self.pecas.tipo(decisao) not in decisorios:
                motivo = 'o documento afetado não é decisão, sentença nem acórdão'
            elif not pecas or None in pecas or not all(self.do_juizo(d.id_documento) for d in pecas):
                motivo = 'a peça citada não é ato do juízo ou do tribunal'
            elif any(d.chave_ordem <= decisao.chave_ordem for d in pecas):
                motivo = 'a peça citada não é posterior à decisão'
            if motivo:
                self.alerta('efeito_sem_amparo', Nivel.ERRO, [e['decisao'], *e['documentos']],
                            f'O efeito "{e["efeito"].replace("_", " ")}" sobre o {self.nome(e["decisao"])} '
                            f'(fase {e.get("fase", "?")}) não se sustenta: {motivo}.')

    def ordem_narrativa(self):
        for n in self.narrativas.values():
            if n.origem != NarrativaFase.Origem.LLM:
                continue
            maior, fora = 0, []
            for paragrafo in n.texto.split('\n\n'):
                posicoes = [self.por_id[c].chave_ordem for c in citacoes(paragrafo) if c in self.por_id]
                if not posicoes:
                    continue
                if min(posicoes) < maior and max(posicoes) < maior:
                    fora.extend(c for c in citacoes(paragrafo) if c in self.por_id)
                maior = max(maior, max(posicoes))
            if fora:
                self.alerta('ordem_narrativa', Nivel.AVISO, fora,
                            f'Na narrativa da fase {n.fase.ordem}, um parágrafo volta a peça anterior à do parágrafo '
                            'precedente: ' + ', '.join(self.nome(c) for c in dict.fromkeys(fora)) + '.')

    def insumo_baixa_qualidade(self):
        unidades = (UnidadeAnalise.objects.filter(execucao=self.execucao, paginas_sem_texto__gt=0,
                                                  mapeamento__situacao__in=('extraida', 'reaproveitada'))
                    .select_related('documento').order_by('documento__chave_ordem', 'ordem'))
        por_documento = {}
        for u in unidades:
            por_documento.setdefault(u.documento, 0)
            por_documento[u.documento] += u.paginas_sem_texto
        for d, paginas in por_documento.items():
            self.alerta('insumo_baixa_qualidade', Nivel.AVISO, [d.id_documento],
                        f'Evento {numero_exibido(d.evento, d.sequencia)} ({d.descricao or "tipo não informado"}): '
                        f'{paginas} página(s) sem texto aproveitável foram analisadas assim mesmo; '
                        'confira a peça.')

    def verificar(self):
        self.citacao_inexistente()
        self.natureza_e_contradicao()
        self.omissao_ato_decisorio()
        self.vigencia_incorreta()
        self.vigencia_conflitante()
        self.efeito_sem_amparo()
        self.ordem_narrativa()
        self.insumo_baixa_qualidade()
        return self.alertas


def escore(alertas):
    """(escore, versão): 100 menos o peso de cada alerta pelo nível, fora as regras sem peso
    (sintese/dados/verificacao.toml)."""
    tabela = verificacao()['escore']
    sem_peso = set(tabela['regras_sem_peso'])
    perda = sum(tabela['pesos'].get(a.nivel, 0) for a in alertas if a.regra not in sem_peso)
    return max(0, 100 - perda), tabela['versao']


def verificar(execucao):
    """Grava os alertas da verificação e o escore da execução (com todos os alertas dela). Idempotente."""
    if execucao.escore is not None:
        return
    with transaction.atomic():
        Alerta.objects.bulk_create(Verificador(execucao).verificar())
        valor, versao = escore(list(execucao.alertas.all()))
        Execucao.objects.filter(pk=execucao.pk).update(escore=valor, versao_escore=versao)
        execucao.escore, execucao.versao_escore = valor, versao
