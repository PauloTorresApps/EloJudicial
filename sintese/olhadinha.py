"""Olhadinha: o quadro lido em cerca de 30 segundos no topo da síntese (planos/olhadinha.md; sintese/docs/0023).

Montado só por código (regra R1), a cada exibição, a partir dos dados imutáveis da execução: fases, estado da
última fase, vigência gravada (StatusDecisao), retrato dos documentos, vínculos e alertas. Não é editável e não
entra no Markdown da versão (P5): a tela o põe acima do texto, e os arquivos baixados, antes da primeira seção.
Execuções anteriores às intimações copiadas (E4) não têm Olhadinha (P4).

Esta etapa (E5) responde às perguntas 1 a 4; as perguntas 5 e 6 e o recorte pela perspectiva são da E6, e a
linguagem simples com o glossário, da E7. Toda linha de item termina com a citação [doc:<id>] (convertida na
exibição para "[evento N.S, arquivo]") ou com "Não foi possível localizar" (P3).
"""

from django.utils import timezone

from . import montagem
from .comum import identificador
from .consolidacao import nome_da_fase
from .models import EstadoFase, StatusDecisao
from .tabelas import olhadinha as tabela, vigencia
from .vinculos import Pecas


def disponivel(execucao):
    """A execução tem Olhadinha: foi montada depois da E4 (as intimações foram copiadas)."""
    return execucao.intimacoes is not None


def _data(documento):
    valor = documento.data_hora
    if valor is None:
        return ''
    return (timezone.localtime(valor) if timezone.is_aware(valor) else valor).strftime('%d/%m/%Y')


class Quadro:
    def __init__(self, execucao):
        self.execucao = execucao
        self.t = tabela()
        self.pecas = Pecas(execucao)
        self.por_id = self.pecas.por_id
        self.fases = list(execucao.fases.order_by('ordem'))
        self.estados = list(EstadoFase.objects.filter(execucao=execucao).select_related('fase').order_by('fase__ordem'))
        self.final = self.estados[-1].estado if self.estados else {}
        self.status = list(StatusDecisao.objects.filter(execucao=execucao)
                           .select_related('documento', 'alterada_por').order_by('documento__chave_ordem'))
        self.vinculos = list(execucao.vinculos.select_related('origem', 'destino'))

    # --- peças e citações -------------------------------------------------------------------------

    def citar(self, *ids):
        """O fim da linha: " [doc:<id>]" do documento mais recente entre os dados, ou ". Não foi possível
        localizar o documento." (P3)."""
        documentos = [self.por_id[i] for i in map(identificador, ids) if i in self.por_id]
        if not documentos:
            return f'. {self.t["nao_localizado"]} o documento.'
        return f' [doc:{max(documentos, key=lambda d: d.chave_ordem).id_documento}]'

    def posicao(self, ids):
        return max((self.por_id[i].chave_ordem for i in map(identificador, ids) if i in self.por_id), default=0)

    def resultado(self, documento):
        r = self.pecas.resultado(documento)
        return r.replace('_', ' ') if r else ''

    def nome(self, documento):
        return f'{(documento.descricao or "documento").lower()} do evento {documento.numero_exibido}'

    # --- linhas -----------------------------------------------------------------------------------

    def item(self, item):
        situacao = montagem.SITUACOES.get(item['situacao'], item['situacao'])
        envolvido = f' ({item["envolvido"]})' if item.get('envolvido') else ''
        prazo = f', prazo de {item["prazo_dias"]} dias' if item.get('prazo_dias') else ''
        return f'**{situacao}**: {item["descricao"]}{envolvido}{prazo}{self.citar(*item["documentos"])}'

    def decisao(self, status):
        rotulo = StatusDecisao.Situacao(status.situacao).label.lower()
        resultado = f', resultado: {r}' if (r := self.resultado(status.documento)) else ''
        return f'**{rotulo}**: {self.nome(status.documento)}{resultado}{self.citar(status.documento.id_documento)}'

    def limitar(self, linhas):
        """Até `max_por_pergunta` linhas, mais "E mais N na Situação atual"; vazio vira `nada`."""
        maximo = self.t['max_por_pergunta']
        if not linhas:
            return [self.t['nada']]
        nao_localizado = f'. {self.t["nao_localizado"]}'
        # Descrição que já termina em ponto não ganha outro antes de "Não foi possível localizar".
        saida = [f'- {linha.replace("." + nao_localizado, nao_localizado)}' for linha in linhas[:maximo]]
        if len(linhas) > maximo:
            saida.append(self.t['mais'].format(n=len(linhas) - maximo))
        return saida

    def itens(self, filtros):
        """[(posição, item)] dos itens do estado final cuja situação está no filtro da categoria."""
        return [(self.posicao(i['documentos']), i) for i in self.final.get('itens', {}).values()
                if i['situacao'] in filtros.get(i['categoria'], ())]

    # --- perguntas --------------------------------------------------------------------------------

    def em_que_pe(self):
        linhas = []
        if self.fases:
            fase = self.fases[-1]
            texto = f'Fase atual: {nome_da_fase(fase)}'
            processo = self.final.get('processo')
            citados = [d.id_documento for d in self.pecas.documentos if fase.contem(d.evento)][:1]
            if processo:
                nomes = vigencia()['situacoes_do_processo']
                texto += f'; processo {nomes.get(processo["situacao"], processo["situacao"])}'
                if processo['evento'] and processo['situacao'] != 'em_andamento':
                    texto += f' (evento {processo["evento"]})'
                    citados = [d.id_documento for d in self.pecas.por_evento.get(processo['evento'], [])][:1] or citados
                if processo.get('transito') and processo['situacao'] != 'transitado_em_julgado':
                    texto += f'; transitado em julgado no evento {processo["transito"]}'
            linhas.append(f'{texto}{self.citar(*citados)}')
        if ato := self.ultimo_ato():
            partes = [f'Último ato relevante: {self.nome(ato)}']
            if data := _data(ato):
                partes.append(f'em {data}')
            if resultado := self.resultado(ato):
                partes.append(f'resultado: {resultado}')
            if ato.pk not in self.pecas.extracoes:
                partes.append(f'peça não analisada ({ato.get_situacao_display().lower()})')
            linhas.append(', '.join(partes) + self.citar(ato.id_documento))
        return linhas

    def ultimo_ato(self):
        regra = self.t['ultimo_ato']
        relevantes = set(vigencia()['decisorios']) | set(regra['tipos'])
        de_vinculo = {v.origem_id for v in self.vinculos if v.relacao in regra['relacoes']}
        for d in reversed(self.pecas.documentos):
            if not self.pecas.formal(d) and (self.pecas.tipo(d) in relevantes or d.pk in de_vinculo):
                return d
        return None

    def valendo(self):
        regra = self.t['valendo']
        linhas = [(p, self.item(i)) for p, i in self.itens(regra)]
        linhas += [(s.documento.chave_ordem, self.decisao(s)) for s in self.status
                   if s.situacao not in regra['decisoes_fora']]
        return [texto for _, texto in sorted(linhas, key=lambda par: -par[0])]

    def pendente(self):
        regra = self.t['pendente']
        itens = sorted(self.itens(regra), key=lambda par: (not par[1].get('prazo_dias'), -par[0]))
        linhas = [self.item(i) for _, i in itens]
        linhas += [self.decisao(s) for s in reversed(self.status) if s.situacao in regra['decisoes']]
        return linhas

    def mudou(self):
        """(cabeçalho, linhas) da última fase consolidada: itens novos, mudanças e efeitos sobre decisões."""
        consolidadas = [e for e in self.estados if e.situacao == EstadoFase.Situacao.CONSOLIDADA]
        if not consolidadas:
            return '', []
        ultimo = consolidadas[-1]
        delta, itens = ultimo.delta, ultimo.estado.get('itens', {})
        linhas = []
        for novo in delta.get('novos', []):
            situacao = montagem.SITUACOES.get(novo['situacao'], novo['situacao'])
            linhas.append(f'Novo: {novo["descricao"]} (**{situacao}**){self.citar(*novo["documentos"])}')
        for m in delta.get('mudancas', []):
            descricao = itens.get(m['chave'], {}).get('descricao', m['chave'])
            situacao = montagem.SITUACOES.get(m['situacao'], m['situacao'])
            linhas.append(f'{descricao}: passou a **{situacao}**{self.citar(*m["documentos"])}')
        for e in delta.get('efeitos', []):
            decisao = self.por_id.get(identificador(e['decisao']))
            alvo = self.nome(decisao) if decisao else 'decisão anterior'
            linhas.append(f'{alvo[0].upper()}{alvo[1:]}: **{e["efeito"].replace("_", " ")}**{self.citar(*e["documentos"])}')
        cabecalho = f'Na fase {ultimo.fase.ordem} ({nome_da_fase(ultimo.fase)}):'
        if ultimo.fase.ordem < self.fases[-1].ordem:
            cabecalho += ' as fases seguintes não têm peça analisada.'
        return cabecalho, linhas

    def incompleta(self):
        """A frase "Esta resposta pode estar incompleta", com os alertas de cobertura, ou ''."""
        nomes = self.t['cobertura']
        contagem = {}
        for regra in self.execucao.alertas.filter(regra__in=list(nomes)).values_list('regra', flat=True):
            contagem[regra] = contagem.get(regra, 0) + 1
        if not contagem:
            return ''
        partes = [f'{n} {nomes[r]}' for r, n in sorted(contagem.items(), key=lambda par: list(nomes).index(par[0]))]
        return f'**Esta resposta pode estar incompleta:** {"; ".join(partes)}. Veja os alertas.'

    def markdown(self):
        p = self.t['perguntas']
        saida = [f'## {self.t["titulo"]}', '', self.t['nota'], '']
        if aviso := self.incompleta():
            saida += [aviso, '']
        saida += [f'### {p["pe"]}', '', *self.limitar(self.em_que_pe()), '']
        saida += [f'### {p["valendo"]}', '', *self.limitar(self.valendo()), '']
        saida += [f'### {p["pendente"]}', '', *self.limitar(self.pendente()), '']
        cabecalho, linhas = self.mudou()
        saida += [f'### {p["mudou"]}', '']
        if cabecalho:
            saida += [cabecalho, '']
        saida += [*self.limitar(linhas), '']
        return '\n'.join(saida)


def markdown(execucao):
    """O Markdown do quadro, com as citações [doc:<id>]; '' se a execução não tem Olhadinha."""
    if not disponivel(execucao) or not execucao.fases.exists():
        return ''
    return Quadro(execucao).markdown()


def com_olhadinha(texto, execucao):
    """O texto da versão com o quadro antes da primeira seção ("## "), para os arquivos baixados; sem seção
    (texto editado), logo depois do título ou no começo."""
    quadro = markdown(execucao)
    if not quadro:
        return texto
    linhas = texto.splitlines()
    i = next((n for n, linha in enumerate(linhas) if linha.startswith('## ')), None)
    if i is None:
        i = 1 if linhas and linhas[0].startswith('# ') else 0
    return '\n'.join([*linhas[:i], quadro.rstrip(), '', *linhas[i:]])
