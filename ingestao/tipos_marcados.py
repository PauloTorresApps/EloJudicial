"""Tipos de documento que já vêm marcados para a ingestão: a regra fica em dados/tipos_marcados.toml (docs/0026).

O arquivo é a fonte da regra; a lista de cada sistema (judicial.TipoDocumentoMarcado, que a tabela de eventos lê e o
admin edita) é sincronizada com ele a cada `migrate` (sinal post_migrate) e por `manage.py aplicar_tipos_marcados`:
- tipo no arquivo que ele ainda não tinha oferecido ao sistema: entra na lista (se já estava, fica como está);
- tipo que o arquivo ofereceu e não tem mais: sai da lista;
- o resto é ajuste local, do admin, e é respeitado: o tipo tirado no admin não volta; o posto no admin fica.
TipoMarcadoAplicado guarda o que o arquivo já ofereceu a cada sistema.
"""

import logging
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from django.db import transaction

logger = logging.getLogger(__name__)

ARQUIVO = Path(__file__).resolve().parent / 'dados' / 'tipos_marcados.toml'


@dataclass
class Resultado:
    acrescentados: dict = field(default_factory=dict)  # {sistema: [códigos]}
    retirados: dict = field(default_factory=dict)
    sem_cadastro: list = field(default_factory=list)  # sistemas do arquivo que não existem no banco

    @property
    def mudou(self):
        return bool(self.acrescentados or self.retirados)


def ler(arquivo=ARQUIVO) -> dict[str, dict[str, str]]:
    """{nome do sistema: {código: descrição}}."""
    with open(arquivo, 'rb') as f:
        dados = tomllib.load(f)
    return {nome: {str(codigo): str(descricao) for codigo, descricao in tipos.items()} for nome, tipos in dados.items()}


def aplicar(apps=None, arquivo=ARQUIVO) -> Resultado:
    """Sincroniza a lista de cada sistema com o arquivo. `apps`: o registro de modelos (o do post_migrate) ou None."""
    if apps is None:
        from django.apps import apps
    SistemaJudicial = apps.get_model('judicial', 'SistemaJudicial')
    TipoDocumentoMarcado = apps.get_model('judicial', 'TipoDocumentoMarcado')
    TipoMarcadoAplicado = apps.get_model('ingestao', 'TipoMarcadoAplicado')

    regra = ler(arquivo)
    resultado = Resultado()
    sistemas = {s.nome.casefold(): s for s in SistemaJudicial.objects.all()}
    resultado.sem_cadastro = [nome for nome in regra if nome.casefold() not in sistemas]
    with transaction.atomic():
        for sistema in sistemas.values():
            tipos = next((t for nome, t in regra.items() if nome.casefold() == sistema.nome.casefold()), {})
            oferecidos = set(TipoMarcadoAplicado.objects.filter(sistema=sistema).values_list('codigo', flat=True))
            novos = sorted(set(tipos) - oferecidos)
            retirados = sorted(oferecidos - set(tipos))
            if novos:
                ja_na_lista = set(TipoDocumentoMarcado.objects.filter(sistema=sistema, codigo__in=novos)
                                  .values_list('codigo', flat=True))
                entram = [c for c in novos if c not in ja_na_lista]
                TipoDocumentoMarcado.objects.bulk_create(
                    [TipoDocumentoMarcado(sistema=sistema, codigo=c, descricao=tipos[c]) for c in entram])
                TipoMarcadoAplicado.objects.bulk_create(
                    [TipoMarcadoAplicado(sistema=sistema, codigo=c) for c in novos])
                if entram:
                    resultado.acrescentados[sistema.nome] = entram
            if retirados:
                saem = list(TipoDocumentoMarcado.objects.filter(sistema=sistema, codigo__in=retirados)
                            .values_list('codigo', flat=True))
                TipoDocumentoMarcado.objects.filter(sistema=sistema, codigo__in=retirados).delete()
                TipoMarcadoAplicado.objects.filter(sistema=sistema, codigo__in=retirados).delete()
                if saem:
                    resultado.retirados[sistema.nome] = sorted(saem)
    if resultado.mudou:
        logger.info('tipos marcados: acrescentados %s; retirados %s', resultado.acrescentados, resultado.retirados)
    return resultado


def ao_migrar(sender, apps=None, plan=None, **kwargs):
    """post_migrate da ingestão: aplica o arquivo, se as tabelas já existem no estado migrado."""
    if plan and all(recuar for _, recuar in plan):
        return  # migrate para trás: não reaplica a regra no meio da reversão
    try:
        apps.get_model('ingestao', 'TipoMarcadoAplicado')
        apps.get_model('judicial', 'TipoDocumentoMarcado')
    except LookupError:
        return
    resultado = aplicar(apps)
    if resultado.mudou and kwargs.get('verbosity', 1) >= 1:
        print(f'  Tipos marcados (ingestao/dados/tipos_marcados.toml): acrescentados {resultado.acrescentados or "nenhum"}; '
              f'retirados {resultado.retirados or "nenhum"}.')
