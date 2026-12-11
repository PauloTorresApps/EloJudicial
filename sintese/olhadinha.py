"""Olhadinha: o quadro lido em cerca de 30 segundos no topo da síntese (planos/olhadinha.md; sintese/docs/0023).

Montado só por código (regra R1), a cada exibição, a partir dos dados imutáveis da execução: fases, estado da
última fase, vigência gravada (StatusDecisao), retrato dos documentos, vínculos e alertas. Não é editável e não
entra no Markdown da versão (P5): a tela o põe acima do texto, e os arquivos baixados, antes da primeira seção.
Execuções anteriores às intimações copiadas (E4) não têm Olhadinha (P4).

Perguntas 1 a 4 (E5): os mesmos fatos em qualquer perspectiva; no ponto de vista de um polo, os itens dele vêm
primeiro, marcados. Perguntas 5 e 6 (E6, sintese/docs/0024): o recorte pelo polo escolhido ou, na visão neutra,
um grupo por polo, calculado pela mesma função (o grupo de um polo na neutra é igual à visão dele). Os pontos de
atenção são só por regras (P10). Linguagem simples (E7, sintese/docs/0025): rótulos em frase simples e, ao fim, "Termos usados" só com os termos
que aparecem no quadro, pelo glossário (dados/glossario.toml). Toda linha de item termina com a citação [doc:<id>] (convertida na
exibição para "[evento N.S, arquivo]") ou com "Não foi possível localizar" (P3).
"""

import re

from django.utils import timezone

from . import intimacoes, perspectiva
from .comum import identificador
from .consolidacao import nome_da_fase
from .models import EstadoFase, StatusDecisao
from .estado import CITACAO
from .tabelas import ancestrais, glossario, nomes_tpu, olhadinha as tabela, vigencia
from .vinculos import Pecas


def disponivel(execucao):
    """A execução tem Olhadinha: foi montada depois da E4 (as intimações foram copiadas)."""
    return execucao.intimacoes is not None


def _data(documento):
    valor = documento.data_hora
    if valor is None:
        return ''
    return (timezone.localtime(valor) if timezone.is_aware(valor) else valor).strftime('%d/%m/%Y')


_DA_EXECUCAO = object()


class Quadro:
    def __init__(self, execucao, polo=_DA_EXECUCAO):
        """`polo`: o código do polo ou None (neutra); por padrão, o da perspectiva da execução. A verificação monta
        o quadro em todas as visões (regras riscos_diferentes_entre_polos e olhadinha_sem_citacao)."""
        self.execucao = execucao
        self.t = tabela()
        self.g = glossario()
        self.pecas = Pecas(execucao)
        self.por_id = self.pecas.por_id
        self.fases = list(execucao.fases.order_by('ordem'))
        self.estados = list(EstadoFase.objects.filter(execucao=execucao).select_related('fase').order_by('fase__ordem'))
        self.final = self.estados[-1].estado if self.estados else {}
        self.status = list(StatusDecisao.objects.filter(execucao=execucao)
                           .select_related('documento', 'alterada_por').order_by('documento__chave_ordem'))
        self.vinculos = list(execucao.vinculos.select_related('origem', 'destino'))
        if polo is _DA_EXECUCAO:
            polo = perspectiva.chave(execucao.perspectiva) if execucao.perspectiva else None
        self.polo = polo  # None: neutra
        self.polos = perspectiva.polos(execucao.partes or [])
        self.status_por_id = {st.documento.id_documento: st for st in self.status}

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
        return self.g['rotulos']['resultado'].get(r, r.replace('_', ' ')) if r else ''

    def rotulo(self, tipo, valor, categoria=None):
        """A frase simples do glossário; sem ela, o valor com espaços."""
        tabela = self.g['rotulos'][tipo]
        if categoria is not None:
            tabela = tabela.get(categoria, {})
        return tabela.get(valor, str(valor).replace('_', ' '))

    def para_quem(self, item):
        """"(de/para ...)" pelos polos, quando o item não diz o envolvido."""
        polos = [p for p in item.get('polos') or [] if p != 'nao_identificado']
        if item.get('envolvido') or not polos:
            return ''
        codigos = {p.codigo for p in self.polos}
        nomes = [self.nome_do_polo(p) if p in codigos else self.rotulo('polo', p) for p in polos]
        return f' ({"de" if item["categoria"] == "pedido" else "para"} {", ".join(nomes)})'

    def nome(self, documento):
        return f'{(documento.descricao or "documento").lower()} do evento {documento.numero_exibido}'

    # --- linhas -----------------------------------------------------------------------------------

    def dirigido(self, item, polo):
        """O item é do polo (pedido feito por ele) ou se dirige a ele ou a todos os polos."""
        polos = item.get('polos') or []
        return polo in polos or (item['categoria'] != 'pedido' and 'todos_os_polos' in polos)

    def relevante(self, item):
        return self.polo is not None and self.dirigido(item, self.polo)

    def item(self, item, rotulo=None, marcar=True):
        """A linha do item. `marcar`: o destaque do polo da perspectiva (só nas perguntas 2 a 4; nas 5 e 6 tudo já
        é do polo, e o grupo de um polo na visão neutra tem de ser igual à visão dele)."""
        situacao = self.rotulo('item', item['situacao'], item['categoria'])
        envolvido = f' ({item["envolvido"]})' if item.get('envolvido') else self.para_quem(item)
        prazo = f', prazo de {item["prazo_dias"]} dias' if item.get('prazo_dias') else ''
        marca = ''
        if marcar and self.relevante(item):
            marca = f' ({self.t["textos"]["do_seu_polo" if item["categoria"] == "pedido" else "ao_seu_polo"]})'
        return f'**{rotulo or situacao}**: {item["descricao"]}{envolvido}{prazo}{marca}{self.citar(*item["documentos"])}'

    def decisao(self, status):
        rotulo = self.rotulo('decisao', status.situacao)
        resultado = f', resultado: {r}' if (r := self.resultado(status.documento)) else ''
        return f'**{rotulo}**: {self.nome(status.documento)}{resultado}{self.citar(status.documento.id_documento)}'

    def limitar(self, linhas, nada=None, mais=True):
        """Até `max_por_pergunta` linhas, mais "E mais N na Situação atual"; vazio vira `nada`."""
        maximo = self.t['max_por_pergunta']
        if not linhas:
            return [nada or self.t['nada']]
        nao_localizado = f'. {self.t["nao_localizado"]}'
        # Descrição que já termina em ponto não ganha outro antes de "Não foi possível localizar".
        saida = [f'- {linha.replace("." + nao_localizado, nao_localizado)}' for linha in linhas[:maximo]]
        if len(linhas) > maximo:
            saida.append(self.t['mais'].format(n=len(linhas) - maximo) if mais else f'E mais {len(linhas) - maximo}.')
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
                texto += f'; processo {self.rotulo("processo", processo["situacao"])}'
                if processo['evento'] and processo['situacao'] != 'em_andamento':
                    texto += f' desde o evento {processo["evento"]}'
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
        linhas = [(not self.relevante(i), -p, self.item(i)) for p, i in self.itens(regra)]
        linhas += [(True, -s.documento.chave_ordem, self.decisao(s)) for s in self.status
                   if s.situacao not in regra['decisoes_fora']]
        return [texto for *_, texto in sorted(linhas, key=lambda x: x[:2])]

    def audiencias(self):
        """[(evento, tipo, situação)] das audiências marcadas e ainda não realizadas, canceladas nem dadas como não
        realizadas, pelas movimentações (sintese/docs/0029); uma por tipo de audiência, pela última movimentação
        dele. Até o último evento da execução."""
        regra = self.t['audiencias']
        palavras = [(p, True) for p in regra['pendentes']] + [(p, False) for p in regra['encerradas']]
        ultima = {}
        for numero in sorted(self.pecas.movimentos):
            mv = self.pecas.movimentos[numero]
            codigo = mv.codigo_tpu
            if not codigo or regra['raiz'] not in ancestrais('movimentos', codigo)[1:]:
                continue
            texto = mv.descricao.casefold()
            achadas = [(texto.rfind(p.casefold()) + len(p), len(p), p, pendente) for p, pendente in palavras if p.casefold() in texto]
            if achadas:
                _, _, palavra, pendente = max(achadas)
                ultima[codigo] = (numero, palavra, pendente)
        nomes = nomes_tpu('movimentos')
        return [(numero, f'Audiência {nomes.get(codigo, "").strip()}'.strip(), palavra)
                for codigo, (numero, palavra, pendente) in sorted(ultima.items(), key=lambda par: par[1][0]) if pendente]

    def quando(self, movimento):
        """", para 05/08/2026 às 15:00, em Sala de Audiências" pelos complementos da movimentação, ou ''."""
        regra = self.t['audiencias']
        if movimento is None or movimento.marcado_para is None:
            return ''
        marcado = timezone.localtime(movimento.marcado_para)
        texto = regra['quando'].format(data=marcado.strftime('%d/%m/%Y'), hora=marcado.strftime('%H:%M'))
        return texto + (regra['local'].format(local=movimento.local_marcado) if movimento.local_marcado else '')

    def linhas_de_audiencia(self):
        regra = self.t['audiencias']
        rotulo = self.t['riscos']['audiencia_marcada']
        linhas = []
        for numero, tipo, situacao in self.audiencias():
            quando = self.quando(self.pecas.movimentos.get(numero))
            documentos = [d.id_documento for d in self.pecas.por_evento.get(numero, [])]
            if documentos:
                texto = regra['linha'].format(tipo=tipo, situacao=situacao, evento=numero, quando=quando)
                texto += self.citar(*documentos)
            else:
                texto = regra['linha_sem_documento'].format(tipo=tipo, situacao=situacao, evento=numero, quando=quando)
            linhas.append(f'**{rotulo}**: {texto}')
        return linhas

    def pendente(self):
        regra = self.t['pendente']
        itens = sorted(self.itens(regra), key=lambda par: (not self.relevante(par[1]), not par[1].get('prazo_dias'),
                                                            -par[0]))
        linhas = self.linhas_de_audiencia() + [self.item(i) for _, i in itens]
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
        novos = sorted(delta.get('novos', []), key=lambda n: not self.relevante(itens.get(n['chave'], n)))
        for novo in novos:
            situacao = self.rotulo('item', novo['situacao'], novo['categoria'])
            marca = f' ({self.t["textos"]["ao_seu_polo"]})' if self.relevante(itens.get(novo['chave'], novo)) else ''
            linhas.append(f'Novo: {novo["descricao"]} (**{situacao}**){marca}{self.citar(*novo["documentos"])}')
        for m in delta.get('mudancas', []):
            descricao = itens.get(m['chave'], {}).get('descricao', m['chave'])
            situacao = self.rotulo('item', m['situacao'], itens.get(m['chave'], {}).get('categoria'))
            linhas.append(f'{descricao}: passou a **{situacao}**{self.citar(*m["documentos"])}')
        for e in delta.get('efeitos', []):
            decisao = self.por_id.get(identificador(e['decisao']))
            alvo = self.nome(decisao) if decisao else 'decisão anterior'
            linhas.append(f'{alvo[0].upper()}{alvo[1:]}: **{self.rotulo("efeito", e["efeito"])}**{self.citar(*e["documentos"])}')
        cabecalho = f'Na fase {ultimo.fase.ordem} ({nome_da_fase(ultimo.fase)}):'
        if ultimo.fase.ordem < self.fases[-1].ordem:
            cabecalho += ' as fases seguintes não têm peça analisada.'
        return cabecalho, linhas

    # --- perguntas 5 e 6: pelo polo ------------------------------------------------------------------

    def nome_do_polo(self, codigo):
        polo = next((p for p in self.polos if p.codigo == codigo), None)
        if polo is None:
            return codigo
        return perspectiva.nome_do_polo(perspectiva.de_polo(polo))

    def intimacoes_do_polo(self, polo):
        return intimacoes.por_polo(self.execucao).get(polo, [])

    def fazer(self, polo):
        """O que se dirige ao polo (ou a todos) e depende dele: intimações ligadas a ele e determinações e
        obrigações pendentes; primeiro as intimações, depois o que tem prazo, depois o mais recente."""
        regra = self.t['fazer']
        linhas = [intimacoes.linha(i) for i in self.intimacoes_do_polo(polo)] + self.linhas_de_audiencia()
        itens = [(p, i) for p, i in self.itens(regra) if self.dirigido(i, polo)]
        itens.sort(key=lambda par: (not par[1].get('prazo_dias'), -par[0]))
        return linhas + [self.item(i, marcar=False) for _, i in itens]

    def decisoes_do_item(self, item):
        return [self.status_por_id[i] for i in map(identificador, item['documentos']) if i in self.status_por_id]

    def pontos(self, polo):
        """Os pontos de atenção do polo, pelas regras da seção 6 do plano, na ordem da tabela [riscos]."""
        rotulos, regra = self.t['riscos'], self.t['regras_de_risco']
        itens = sorted(self.final.get('itens', {}).values(), key=lambda i: -self.posicao(i['documentos']))
        do_polo = [i for i in itens if self.dirigido(i, polo)]
        pontos = {r: [] for r in rotulos}
        pontos['audiencia_marcada'] += self.linhas_de_audiencia()
        pontos['prazo_pendente'] += [f'**{rotulos["prazo_pendente"]}**: {intimacoes.linha(i)}'
                                     for i in self.intimacoes_do_polo(polo)]
        for i in do_polo:
            c, s = i['categoria'], i['situacao']
            decisoes = self.decisoes_do_item(i)
            if c == 'determinacao' and s == 'pendente':
                pontos['prazo_pendente'].append(self.item(i, rotulos['prazo_pendente'], marcar=False))
            elif c == 'obrigacao' and s in ('em_aberto', 'em_cumprimento'):
                pontos['obrigacao_contra'].append(self.item(i, rotulos['obrigacao_contra'], marcar=False))
            elif c == 'medida' and s == 'vigente':
                pontos['medida_contra'].append(self.item(i, rotulos['medida_contra'], marcar=False))
            elif c == 'pedido' and s in regra['pedido_negado'] and not any(d.recurso_id for d in decisoes):
                pontos['pedido_negado'].append(self.item(i, rotulos['pedido_negado'], marcar=False))
            elif c == 'pedido' and s in regra['pedido_favoravel']:
                if any(d.situacao in regra['decisao_desfeita'] for d in decisoes):
                    pontos['decisao_favoravel_desfeita'].append(self.item(i, rotulos['decisao_favoravel_desfeita'], marcar=False))
                elif any(d.situacao in regra['decisao_atacada'] for d in decisoes):
                    pontos['decisao_favoravel_atacada'].append(self.item(i, rotulos['decisao_favoravel_atacada'], marcar=False))
        outros = {p.codigo for p in self.polos} - {polo}
        pontos['pedido_contra_pendente'] += [
            self.item(i, rotulos['pedido_contra_pendente'], marcar=False) for i in itens
            if i['categoria'] == 'pedido' and i['situacao'] == 'pendente' and outros & set(i.get('polos') or [])]
        processo = self.final.get('processo')
        if processo and processo['situacao'] != 'em_andamento':
            nome = self.rotulo('processo', processo['situacao'])
            documentos = [d.id_documento for d in self.pecas.por_evento.get(processo['evento'], [])]
            pontos['processo_suspenso_ou_extinto'].append(
                f'**{rotulos["processo_suspenso_ou_extinto"].format(situacao=nome)}** desde o evento '
                f'{processo["evento"]}{self.citar(*documentos)}')
        # Uma linha por tipo de alerta, citando a peça mais recente: 15 despachos não ingeridos não podem empurrar
        # os outros pontos para fora do limite.
        documentos_por_regra = {}
        for alerta in self.execucao.alertas.filter(regra__in=regra['lacunas']):
            documentos_por_regra.setdefault(alerta.regra, []).extend(alerta.documentos)
        for r in regra['lacunas']:
            if r in documentos_por_regra:
                n = self.execucao.alertas.filter(regra=r).count()
                pontos['lacuna'].append(f'**{rotulos["lacuna"]}**: {n} {self.t["cobertura"][r]}, que a síntese não '
                                        f'considera; a mais recente{self.citar(*documentos_por_regra[r])}')
        return [linha for r in rotulos for linha in pontos[r]]

    def por_polo(self, funcao, nada):
        """As linhas de `funcao` para o polo da perspectiva ou, na neutra, um grupo por polo (o mesmo recorte)."""
        if self.polo is not None:
            return self.limitar(funcao(self.polo), nada, mais=False)
        saida = []
        for p in self.polos:
            saida += [f'**{self.nome_do_polo(p.codigo)}**', '', *self.limitar(funcao(p.codigo), nada, mais=False), '']
        return saida or [nada]

    def pergunta_5(self):
        t = self.t['textos']
        titulo = (self.t['perguntas']['fazer'].format(polo=self.nome_do_polo(self.polo)) if self.polo is not None
                  else self.t['perguntas']['fazer_neutra'])
        saida = [f'### {titulo}', '', intimacoes.consultadas(self.execucao), '',
                 *self.por_polo(self.fazer, t['nada_a_fazer']), '']
        if do_mp := self.intimacoes_do_polo(intimacoes.MINISTERIO_PUBLICO):
            saida += [f'**{t["ministerio_publico"]}**', '', *self.limitar([intimacoes.linha(i) for i in do_mp], mais=False), '']
        if sem_polo := self.intimacoes_do_polo(''):
            saida += [f'**{t["sem_polo"]}**', '', *self.limitar([intimacoes.linha(i) for i in sem_polo], mais=False), '']
        if self.incompleta():
            saida += [t['talvez_incompleta'], '']
        return saida + [t['nao_substitui'], '']

    def pergunta_6(self):
        t = self.t['textos']
        titulo = (self.t['perguntas']['riscos'].format(polo=self.nome_do_polo(self.polo)) if self.polo is not None
                  else self.t['perguntas']['riscos_neutra'])
        return [f'### {titulo}', '', t['nao_e_parecer'], '', *self.por_polo(self.pontos, t['nada_de_riscos']), '']

    def termos_usados(self, texto):
        """"Termos usados": os termos do glossário que aparecem no quadro (fora das citações), em ordem alfabética."""
        texto = CITACAO.sub('', texto).casefold()
        achados = [(termo, explicacao) for termo, explicacao in self.g['termos'].items()
                   if re.search(rf'(?<!\w){re.escape(termo.casefold())}(?!\w)', texto)]
        if not achados:
            return []
        return ['### Termos usados', '', *[f'- **{termo}**: {explicacao}' for termo, explicacao in sorted(achados)], '']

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
        if (desde := self.execucao.sem_ia_desde_fase) is not None:  # modo degradado (S10.4)
            saida += [self.t['sem_ia'] if desde == 1 else self.t['sem_ia_desde'].format(fase=desde), '']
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
        saida += self.pergunta_5()
        saida += self.pergunta_6()
        saida += self.termos_usados('\n'.join(saida))
        return '\n'.join(saida).rstrip() + '\n'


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
