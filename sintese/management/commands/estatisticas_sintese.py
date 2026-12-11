"""Estatísticas das execuções da síntese, só com contagens (planos/sintese.md, S10.2).

    manage.py estatisticas_sintese
    manage.py estatisticas_sintese --desde 2026-12-01 --ate 2026-12-31

Não mostra nada do conteúdo dos processos (sintese.estatisticas). O custo vem das gerações do OpenRouter
de cada execução (sintese.llm.uso_por_etapa).
"""

from datetime import date

from django.core.management.base import BaseCommand, CommandError

from sintese import estatisticas, llm
from sintese.models import (Alerta, DecisaoGate, EstadoFase, Execucao, MapeamentoUnidade, NarrativaFase,
                            ResiduoVinculo)


def _data(texto):
    try:
        return date.fromisoformat(texto)
    except ValueError:
        raise CommandError(f'Data inválida: {texto} (use AAAA-MM-DD).') from None


class Command(BaseCommand):
    help = 'Contagens das execuções da síntese (estados, falhas, peças, alertas, escore, custo).'

    def add_arguments(self, parser):
        parser.add_argument('--desde', type=_data, help='Execuções criadas a partir deste dia (AAAA-MM-DD).')
        parser.add_argument('--ate', type=_data, help='Execuções criadas até este dia, inclusive (AAAA-MM-DD).')

    def handle(self, *args, desde=None, ate=None, **opcoes):
        e = estatisticas.calcular(desde, ate)
        periodo = f'de {desde or "o início"} a {ate or "hoje"}'
        self.stdout.write(f'Execuções {periodo}: {e["execucoes"]} ({e["processos"]} processo(s), '
                          f'{e["usuarios"]} usuário(s)).')
        if not e['execucoes']:
            return
        self._bloco('Por estado', e['por_estado'], Execucao.Estado)
        self._bloco('Falhas, pela etapa em que pararam', e['falhas_por_etapa'], Execucao.Estado)
        self._bloco('Unidades analisadas', e['unidades'], MapeamentoUnidade.Situacao)
        self._bloco('Ligação pela IA (camada 4)', e['residuos'], ResiduoVinculo.Situacao)
        self._bloco('Fases', e['fases'], EstadoFase.Situacao)
        self._bloco('Narrativas', e['narrativas'], NarrativaFase.Origem)
        self._bloco('Decisões do dono', e['decisoes'], DecisaoGate.Decisao)
        niveis = dict(Alerta.Nivel.choices)
        self._bloco('Alertas', {f'{regra} ({niveis.get(nivel, nivel)})': n for (regra, nivel), n in e['alertas'].items()})
        s = e['escore']
        if s['n']:
            self.stdout.write(f'\nEscore: média {s["media"]:.1f}, mínimo {s["minimo"]}, máximo {s["maximo"]} '
                              f'({s["n"]} execução(ões)).')
        t = e['minutos_ate_revisao']
        if t['n']:
            self.stdout.write(f'Do pedido à revisão: mediana de {t["mediana"]:.1f} min, máximo de {t["maximo"]:.1f} min '
                              f'({t["n"]} execução(ões)).')
        uso = llm.uso_por_etapa(e['ids'])
        if uso:
            self.stdout.write('\nUso do modelo de IA, por etapa:')
            for etapa, u in sorted(uso.items()):
                self.stdout.write(f'  {etapa}: {u["n"]} chamada(s), {u["falhas"]} com erro, '
                                  f'{u["entrada"]} tokens de entrada, {u["saida"]} de saída, US$ {u["custo"]:.4f}')
            total = sum(u['custo'] for u in uso.values())
            self.stdout.write(f'  Total: US$ {total:.4f} (US$ {total / e["execucoes"]:.4f} por execução).')

    def _bloco(self, titulo, contagem, rotulos=None):
        if not contagem:
            return
        nomes = dict(rotulos.choices) if rotulos else {}
        self.stdout.write(f'\n{titulo}:')
        for chave, n in sorted(contagem.items(), key=lambda item: (-item[1], str(item[0]))):
            self.stdout.write(f'  {nomes.get(chave, chave)}: {n}')
