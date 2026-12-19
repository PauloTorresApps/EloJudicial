"""Sistemas judiciais e ambientes de toda instalação: o cadastro fica em dados/sistemas.toml (docs/0026).

A cada `migrate` (sinal post_migrate) e por `manage.py aplicar_sistemas`, o arquivo é aplicado ao cadastro:
- sistema ou ambiente que o arquivo ainda não tinha oferecido: é criado; se já existe (o sistema pelo nome, o
  ambiente pela descrição ou pela URL), fica como está;
- o que o arquivo ofereceu e não tem mais: é desativado, nunca apagado (leva credenciais, processos e avisos);
- o resto é do admin: o que se corrige ou apaga lá não é refeito.
CadastroAplicado guarda o que o arquivo já ofereceu.
"""

import logging
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from django.db import transaction
from django.db.models import Q

logger = logging.getLogger(__name__)

ARQUIVO = Path(__file__).resolve().parent / 'dados' / 'sistemas.toml'


@dataclass
class Resultado:
    criados: list = field(default_factory=list)  # 'SISTEMA' ou 'SISTEMA / ambiente'
    desativados: list = field(default_factory=list)

    @property
    def mudou(self):
        return bool(self.criados or self.desativados)


def ler(arquivo=ARQUIVO) -> dict:
    """{nome: {descricao, url, ativo, ambientes: [{ordem, descricao, url, homologacao, ativo}]}}."""
    with open(arquivo, 'rb') as f:
        dados = tomllib.load(f)
    return {
        nome: {
            'descricao': s.get('descricao', ''), 'url': s.get('url', ''), 'ativo': s.get('ativo', True),
            'ambientes': [{'ordem': a.get('ordem', 0), 'descricao': a['descricao'], 'url': a['url'],
                           'homologacao': a.get('homologacao', False), 'ativo': a.get('ativo', True)}
                          for a in s.get('ambientes', [])],
        }
        for nome, s in dados.items()
    }


def _chave_sistema(nome):
    return f'sistema:{nome.casefold()}'


def _chave_ambiente(sistema, descricao):
    return f'ambiente:{sistema.casefold()}:{descricao.casefold()}'


def aplicar(apps=None, arquivo=ARQUIVO) -> Resultado:
    """Aplica o arquivo ao cadastro. `apps`: o registro de modelos (o do post_migrate) ou None."""
    if apps is None:
        from django.apps import apps
    SistemaJudicial = apps.get_model('judicial', 'SistemaJudicial')
    Ambiente = apps.get_model('judicial', 'Ambiente')
    CadastroAplicado = apps.get_model('judicial', 'CadastroAplicado')

    regra = ler(arquivo)
    resultado = Resultado()
    with transaction.atomic():
        oferecidos = set(CadastroAplicado.objects.values_list('chave', flat=True))
        no_arquivo = set()
        novos = []
        for nome, dados in regra.items():
            chave = _chave_sistema(nome)
            no_arquivo.add(chave)
            sistema = SistemaJudicial.objects.filter(nome__iexact=nome).first()
            if chave not in oferecidos:
                if sistema is None:
                    sistema = SistemaJudicial.objects.create(nome=nome, descricao=dados['descricao'], url=dados['url'],
                                                             ativo=dados['ativo'])
                    resultado.criados.append(nome)
                novos.append(chave)
            for amb in dados['ambientes']:
                chave_amb = _chave_ambiente(nome, amb['descricao'])
                no_arquivo.add(chave_amb)
                if chave_amb in oferecidos or sistema is None:
                    continue  # já oferecido; ou o sistema foi apagado no admin: os ambientes dele não voltam
                existe = Ambiente.objects.filter(Q(descricao__iexact=amb['descricao']) | Q(url_servico=amb['url']),
                                                 sistema=sistema).exists()
                if not existe:
                    Ambiente.objects.create(sistema=sistema, descricao=amb['descricao'], url_servico=amb['url'],
                                            ordem=amb['ordem'], homologacao=amb['homologacao'], ativo=amb['ativo'])
                    resultado.criados.append(f'{sistema.nome} / {amb["descricao"]}')
                novos.append(chave_amb)
        CadastroAplicado.objects.bulk_create([CadastroAplicado(chave=c) for c in novos])

        for chave in sorted(oferecidos - no_arquivo):
            tipo, _, resto = chave.partition(':')
            if tipo == 'sistema':
                alvo = SistemaJudicial.objects.filter(nome__iexact=resto, ativo=True)
                rotulos = list(alvo.values_list('nome', flat=True))
            else:
                nome_sistema, _, descricao = resto.partition(':')
                alvo = Ambiente.objects.filter(sistema__nome__iexact=nome_sistema, descricao__iexact=descricao, ativo=True)
                rotulos = [f'{s} / {d}' for s, d in alvo.values_list('sistema__nome', 'descricao')]
            alvo.update(ativo=False)
            resultado.desativados.extend(rotulos)
        CadastroAplicado.objects.filter(chave__in=oferecidos - no_arquivo).delete()
    if resultado.mudou:
        logger.info('sistemas judiciais: criados %s; desativados %s', resultado.criados, resultado.desativados)
    return resultado


def ao_migrar(sender, apps=None, plan=None, **kwargs):
    """post_migrate do judicial: aplica o arquivo, se as tabelas já existem no estado migrado."""
    if plan and all(recuar for _, recuar in plan):
        return  # migrate para trás: não reaplica o cadastro no meio da reversão
    try:
        apps.get_model('judicial', 'CadastroAplicado')
    except LookupError:
        return
    resultado = aplicar(apps)
    if resultado.mudou and kwargs.get('verbosity', 1) >= 1:
        print(f'  Sistemas judiciais (judicial/dados/sistemas.toml): criados {len(resultado.criados)}; '
              f'desativados {resultado.desativados or "nenhum"}.')
