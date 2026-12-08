"""Gera sintese/dados/tpu/{movimentos,classes}.tsv a partir dos JSON da TPU do CNJ (S6).

Os JSON são o download público do PDPJ, feito à parte (o comando não acessa a rede):

    curl -o movimentos.json https://gateway.cloud.pje.jus.br/tpu/api/v1/publico/download/movimentos
    curl -o classes.json https://gateway.cloud.pje.jus.br/tpu/api/v1/publico/download/classes
    manage.py gerar_tpu movimentos.json classes.json

Do JSON fica só o necessário para a árvore: código, código do pai, situação e nome. Depois de gerar,
confira se os códigos de sintese/dados/tpu_fases.toml continuam na árvore (os testes conferem).
"""

import json

from django.core.management.base import BaseCommand

from sintese.tabelas import TPU

CHAVES = {'movimentos': 'id', 'classes': 'cod_item'}
FONTE = 'gateway.cloud.pje.jus.br/tpu/api/v1/publico/download/'


def linhas(tabela, itens):
    versao = max(i['data_versao'][:10] for i in itens)
    registros = sorted((int(i[CHAVES[tabela]]), i['cod_item_pai'] or '', i['situacao'], ' '.join(i['nome'].split()))
                       for i in itens)
    yield f'# TPU do CNJ, {tabela}: código, código do pai, situação (A ativo, I inativo), nome. Versão {versao}.\n'
    yield f'# Fonte: {FONTE}{tabela} (público). Gerado por manage.py gerar_tpu.\n'
    for codigo, pai, situacao, nome in registros:
        yield f'{codigo}\t{pai}\t{situacao}\t{nome}\n'


class Command(BaseCommand):
    help = 'Gera a árvore da TPU (movimentos e classes) usada pelas fases da síntese.'

    def add_arguments(self, parser):
        parser.add_argument('movimentos', help='JSON de movimentos baixado do PDPJ.')
        parser.add_argument('classes', help='JSON de classes baixado do PDPJ.')

    def handle(self, *args, **opcoes):
        for tabela in CHAVES:
            with open(opcoes[tabela], encoding='utf-8') as f:
                itens = json.load(f)
            with open(TPU / f'{tabela}.tsv', 'w', encoding='utf-8') as f:
                f.writelines(linhas(tabela, itens))
            self.stdout.write(f'{tabela}: {len(itens)} itens.')
