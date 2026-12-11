"""Avaliação da síntese com os casos sintéticos (planos/sintese.md, S11; sintese/docs/0034).

    manage.py avaliar_sintese                  # confere as execuções já geradas dos casos (sem custo)
    manage.py avaliar_sintese --gerar          # grava os processos fictícios, mostra a estimativa, pergunta e gera
    manage.py avaliar_sintese --gerar --sim    # aprova a estimativa sem perguntar
    manage.py avaliar_sintese caso.toml        # só os casos indicados

Código de saída: 0 se todos os casos conferem com o gabarito e passam nos limiares; 1 se algum não.

A geração usa o modelo de verdade, com os perfis de hoje, no usuário próprio da avaliação (avaliacao-sintese), que
não entra no sistema nem tem credencial do tribunal: o gasto fica separado e nada vai ao tribunal. Os processos são
fictícios (origem 9999). O relatório registra o hash do retrato de cada perfil avaliado.
"""

import json
import time

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from sintese import avaliar, fonte, llm, tasks
from sintese import execucao as fluxo
from sintese import perspectiva as ponto_de_vista
from sintese.models import Execucao

Estado = Execucao.Estado
INTERVALO_S = 10


class Command(BaseCommand):
    help = ('Avalia a síntese com os casos sintéticos (S11): confere as execuções contra o gabarito e os limiares; '
            'com --gerar, gera antes com o modelo de IA (gasta: mostra a estimativa e pergunta).')

    def add_arguments(self, parser):
        parser.add_argument('casos', nargs='*', help='Arquivos .toml dos casos (padrão: todos de sintese/avaliacao/sinteticos/).')
        parser.add_argument('--gerar', action='store_true',
                            help='Grava os processos fictícios e gera a síntese de cada caso com o modelo de IA.')
        parser.add_argument('--sim', action='store_true', help='Com --gerar, aprova a estimativa sem perguntar.')
        parser.add_argument('--esperar', type=int, default=30, metavar='MINUTOS',
                            help='Com --gerar, quanto esperar pelas execuções (padrão: 30 minutos).')
        parser.add_argument('--mostrar', action='store_true', help='Imprime a síntese gerada de cada caso.')
        parser.add_argument('--json', action='store_true', help='Relatório em JSON, para guardar.')

    def handle(self, *args, casos, gerar=False, sim=False, esperar=30, mostrar=False, json=False, **opcoes):
        try:
            lista = avaliar.casos(casos)
        except (avaliar.CasoInvalido, OSError) as exc:
            raise CommandError(str(exc)) from None
        if not lista:
            raise CommandError(f'Nenhum caso em {avaliar.PASTA_SINTETICOS}.')
        dono = avaliar.usuario()
        if gerar:
            self.gerar(lista, dono, sim, esperar)
        tetos = avaliar.limiares()
        resultados = [avaliar.conferir(c, avaliar.execucao_do_caso(c, dono), tetos) for c in lista]
        if json:
            self.stdout.write(self.json(resultados, tetos))
        else:
            self.relatorio(resultados, tetos, mostrar)
        if not all(r.ok for r in resultados):
            raise SystemExit(1)

    # --- geração ---------------------------------------------------------------------------------------------

    def gerar(self, lista, dono, sim, esperar):
        preparadas, aguardar = [], []
        for caso in lista:
            processo_id = avaliar.gravar(caso, dono)
            try:
                escolhida = ponto_de_vista.escolher(fonte.partes(dono, processo_id), caso.perspectiva)
                with transaction.atomic():
                    e, criada = fluxo.nova_execucao(dono, processo_id, escolhida)
                    if criada:
                        llm.fixar_perfis(e)
            except (ponto_de_vista.PerspectivaInvalida, fluxo.ExecucaoRecusada, llm.ConfiguracaoInvalida) as exc:
                raise CommandError(f'{caso.arquivo}: {exc}') from None
            if e.estado == Estado.PREPARANDO:
                e = fluxo.preparar(e)  # só banco e regras, sem o modelo
            if e.estado == Estado.PREPARADA:
                preparadas.append((caso, e))
            elif e.estado not in avaliar.TERMINAIS:
                self.stdout.write(f'{caso.arquivo}: a execução #{e.pk} já estava em andamento; espero por ela.')
                aguardar.append(e)
            else:
                self.stdout.write(f'{caso.arquivo}: execução #{e.pk} terminou na preparação ({e.estado}), sem custo.')
        if preparadas:
            total = 0
            for caso, e in preparadas:
                estimativa = llm.estimar_execucao(e)
                total += estimativa.total
                self.stdout.write(f'{caso.arquivo}: execução #{e.pk}, estimativa US$ {estimativa.total:.4f} '
                                  f'({estimativa.unidades} trecho(s), {estimativa.no_cache} no cache, '
                                  f'{estimativa.fases} fase(s))')
            self.stdout.write(f'Total estimado (para mais): US$ {total:.4f}, no usuário {avaliar.USUARIO}.')
            if not sim and input('Aprovar e gerar? [s/N] ').strip().lower() not in ('s', 'sim'):
                for _, e in preparadas:
                    fluxo.descartar_preparada(e, 'avaliação não aprovada no terminal')
                self.stdout.write('Execuções preparadas descartadas; nada foi gasto.')
            else:
                for _, e in preparadas:
                    with transaction.atomic():
                        tasks.iniciar_mapeamento(e, motivo='avaliação (S11): estimativa aprovada no terminal')
                    aguardar.append(e)
        self.esperar(aguardar, esperar)

    def esperar(self, execucoes, minutos):
        pendentes = {e.pk for e in execucoes}
        limite = time.monotonic() + minutos * 60
        if pendentes:
            self.stdout.write(f'Esperando {len(pendentes)} execução(ões) (até {minutos} min)...')
        while pendentes and time.monotonic() < limite:
            time.sleep(INTERVALO_S)
            for e in Execucao.objects.filter(pk__in=pendentes):
                if e.estado in avaliar.TERMINAIS:
                    pendentes.discard(e.pk)
                    self.stdout.write(f'  #{e.pk}: {e.get_estado_display()} (US$ {llm.gasto_da_execucao(e):.4f})')
        if pendentes:
            self.stdout.write(self.style.WARNING(
                f'Ainda em andamento: {", ".join(f"#{pk}" for pk in sorted(pendentes))}. Rode avaliar_sintese de novo '
                'mais tarde para conferir.'))

    # --- relatório -------------------------------------------------------------------------------------------

    def perfis(self, e):
        return {etapa: {'perfil': r.get('chave', ''), 'modelo': r.get('modelo', ''), 'hash': llm.hash_do_retrato(r)}
                for etapa, r in sorted((e.perfis or {}).items())}

    def relatorio(self, resultados, tetos, mostrar):
        provisorio = ' (provisórios até o C4)' if tetos.get('provisorio') else ''
        self.stdout.write(f'Avaliação da síntese: {len(resultados)} caso(s); limiares em '
                          f'sintese/avaliacao/limiares.toml{provisorio}.')
        retratos = {}
        for r in resultados:
            if r.execucao is not None and r.execucao.perfis:
                chave = json.dumps(self.perfis(r.execucao), sort_keys=True)
                retratos.setdefault(chave, []).append(r.execucao.pk)
        for n, (chave, execucoes) in enumerate(retratos.items(), start=1):
            titulo = 'Perfis avaliados' if len(retratos) == 1 else f'Perfis, conjunto {n} ({", ".join(f"#{pk}" for pk in execucoes)})'
            self.stdout.write(f'{titulo}:')
            for etapa, p in json.loads(chave).items():
                self.stdout.write(f'  {etapa:<11} {p["perfil"]:<20} {p["modelo"]:<36} {p["hash"][:12]}')
        if len(retratos) > 1:
            self.stdout.write(self.style.WARNING('Os casos foram gerados com perfis diferentes: a comparação entre eles '
                                                 'não é exata.'))
        self.stdout.write('')
        for r in resultados:
            e = r.execucao
            marca = self.style.SUCCESS('[ok]   ') if r.ok else self.style.ERROR('[falha]')
            if e is None:
                self.stdout.write(f'{marca} {r.caso.arquivo}: {r.falhas[0]}')
                continue
            escore = f'escore {e.escore}' if e.escore is not None else 'sem escore'
            self.stdout.write(f'{marca} {r.caso.arquivo}  #{e.pk}  {r.caso.numero_formatado}  {escore}  acerto '
                              f'{r.acerto:.0%} ({r.conferidos - len(r.falhas)}/{r.conferidos})  US$ '
                              f'{llm.gasto_da_execucao(e):.4f}')
            for falha in r.falhas + r.abaixo_do_limiar:
                self.stdout.write(f'          - {falha}')
            if mostrar and (versao := e.versoes.filter(numero=1).first()):
                self.stdout.write('\n' + versao.markdown + '\n')
        self.stdout.write('\nCalibração (só apoia a decisão humana; os limiares mudam no C4, no arquivo):')
        for linha in avaliar.calibracao(resultados, tetos):
            if not linha['casos']:
                self.stdout.write(f'  {linha["metrica"]}: nenhum caso avaliado')
                continue
            pct = linha['percentual']
            valores = ', '.join(_fmt(v, pct) for v in linha['valores'])
            self.stdout.write(f'  {linha["metrica"]}: limiar {_fmt(linha["limiar"], pct)}; {linha["passam"]} de '
                              f'{linha["casos"]} caso(s) passam; mediana {_fmt(linha["mediana"], pct)}; valores {valores}')
        ok = sum(1 for r in resultados if r.ok)
        estilo = self.style.SUCCESS if ok == len(resultados) else self.style.ERROR
        self.stdout.write(estilo(f'\n{ok} de {len(resultados)} caso(s) conferem.'))

    def json(self, resultados, tetos):
        casos = []
        for r in resultados:
            e = r.execucao
            casos.append({
                'arquivo': r.caso.arquivo, 'numero': r.caso.numero_formatado, 'ok': r.ok,
                'execucao': e.pk if e else None, 'estado': e.estado if e else None,
                'escore': e.escore if e else None, 'acerto': round(r.acerto, 4), 'conferidos': r.conferidos,
                'falhas': r.falhas, 'abaixo_do_limiar': r.abaixo_do_limiar,
                'citacoes_inexistentes': r.citacoes_inexistentes,
                'custo_usd': str(llm.gasto_da_execucao(e)) if e else None,
                'perfis': self.perfis(e) if e else {},
            })
        return json.dumps({'limiares': tetos, 'casos': casos, 'calibracao': avaliar.calibracao(resultados, tetos)},
                          ensure_ascii=False, indent=2, default=str)


def _fmt(valor, percentual=False):
    if valor is None:
        return '—'
    return f'{valor:.0%}' if percentual else f'{valor:g}'
