"""Vinculação, camada 4: o resíduo por LLM (planos/sintese.md, S5; sintese/dados/regras_vinculo.toml).

Só para as peças que as camadas 1–3 (sintese.vinculos) deixaram sem vínculo. O perfil `sintese-vincular`
recebe o índice do processo, o começo da peça (a primeira unidade analisada) e a lista curta de candidatos,
e escolhe um deles, responde que a peça não se refere a nenhum, que trata do contexto geral do processo (sem
responder a uma peça específica; sintese/docs/0038), que responde a um candidato não ingerido, de que só se conhece
a descrição ("nao_ingerido", que vira o alerta citacao_nao_ingerida, com a sugestão de ingeri-lo; 0046), ou que não dá
para decidir ("indeterminado", que vira o alerta vinculo_indeterminado). A resposta é conferida: o documento precisa
estar entre os candidatos (em "nao_ingerido", um dos não ingeridos) e o trecho precisa ser cópia literal da peça.

Devolve o desfecho; quem grava e move o contador é execucao.registrar_residuo.
"""

import logging
from dataclasses import dataclass

from . import citados as citados_
from . import esquemas, juncao, llm, mapeamento
from .comum import identificador
from .esquemas import VinculoResidual
from .models import MapeamentoUnidade, ResiduoVinculo, Vinculo
from .tabelas import regras_vinculo

logger = logging.getLogger(__name__)
Situacao = ResiduoVinculo.Situacao


@dataclass
class Desfecho:
    situacao: str
    vinculo: Vinculo | None = None  # não gravado; execucao.registrar_residuo grava
    motivo: str = ''
    citado: str = ''  # id_documento do candidato não ingerido (Situacao.NAO_INGERIDA)


def unidade_da_peca(documento):
    """A primeira unidade analisada pelo MAP (o começo da peça, onde ela costuma dizer a que responde)."""
    return (documento.unidades.filter(mapeamento__situacao__in=MapeamentoUnidade.COM_EXTRACAO)
            .select_related('mapeamento__extracao').order_by('ordem').first())


def eventos_sem_documento(execucao, documento):
    """Os eventos anteriores que a peça cita no começo ("o despacho de evento 35 fora anexado por equívoco") quando
    nenhum deles tem documento nos autos (excluído, cancelado): a peça trata de um ato que não existe mais e não
    responde a uma peça que se possa apontar (sintese/docs/0039). [] se não cita evento ou se algum citado tem
    documento (aí a escolha fica com o modelo)."""
    unidade = unidade_da_peca(documento)
    if unidade is None or documento.evento is None:
        return []
    try:
        texto = mapeamento.texto_da_unidade(unidade)
    except mapeamento.TextoMudou:
        return []
    citados = citados_.eventos_citados(texto) & set(range(1, documento.evento))
    if not citados:
        return []
    com_documento = set(execucao.documentos.filter(evento__in=citados).values_list('evento', flat=True))
    existentes = set(execucao.movimentos.filter(numero__in=citados).values_list('numero', flat=True))
    return sorted(citados) if not com_documento and citados == existentes else []


def _resumo(documento):
    """O resumo do candidato: o de todas as faixas analisadas, juntas (sintese.juncao), não só o do começo."""
    mapeamentos = MapeamentoUnidade.objects.filter(unidade__documento=documento, situacao__in=MapeamentoUnidade.COM_EXTRACAO
                                                   ).select_related('extracao', 'unidade')
    faixas = juncao.faixas_dos_mapeamentos(mapeamentos).get(documento.pk)
    return juncao.juntar(faixas)['resumo'] if faixas else ''


def mensagens(execucao, documento, unidade, texto, candidatos):
    """As mensagens e os níveis de sigilo dos documentos cujo conteúdo vai nelas (a peça e os resumos)."""
    niveis = [documento.nivel_sigilo]
    linhas = []
    for c in candidatos:
        linha = f'- [doc:{c.id_documento}] evento {c.numero_exibido} — {c.descricao or "tipo não informado"}'
        if citados_.aproveitavel(c):
            linha += ' (NÃO INGERIDO: só a descrição do índice, sem o texto)'
        elif resumo := _resumo(c):
            linha += f'. Resumo: {resumo}'
            niveis.append(c.nivel_sigilo)
        linhas.append(linha)
    cabecalho = (f'PEÇA EM ANÁLISE: evento {documento.numero_exibido} [doc:{documento.id_documento}] '
                 f'{documento.rotulo or "—"} — {documento.descricao or "tipo não informado"}; '
                 f'páginas {unidade.pagina_inicial} a {unidade.pagina_final}.')
    return [f'ÍNDICE DO PROCESSO\n\n{execucao.indice}', f'{cabecalho}\n\n{texto}',
            'CANDIDATOS (documentos anteriores à peça):\n' + '\n'.join(linhas)], niveis


def validador(candidatos):
    ids = {c.id_documento for c in candidatos}
    nao_ingeridos = {c.id_documento for c in candidatos if citados_.aproveitavel(c)}

    def validar(resposta, enviadas):
        situacao = resposta.situacao
        if situacao not in ('vinculado', 'nao_ingerido'):
            return
        erros = []
        documento = identificador(resposta.documento) if resposta.documento is not None else None
        if documento not in ids:
            erros.append('documento: precisa ser um dos candidatos')
        elif situacao == 'nao_ingerido' and documento not in nao_ingeridos:
            erros.append('documento: nao_ingerido só vale para candidato marcado como não ingerido')
        if resposta.relacao is None:
            erros.append(f'relacao: obrigatória quando situacao é {situacao}')
        if resposta.trecho is None:
            erros.append(f'trecho: obrigatório quando situacao é {situacao}')
        else:
            paginas = mapeamento.paginas_do_texto(enviadas[1])
            if not mapeamento.corrigir_pagina(resposta.trecho, paginas):  # literal em outra página: corrigida (0050)
                if resposta.trecho.pagina not in paginas:
                    erros.append(f'trecho.pagina: a página {resposta.trecho.pagina} não está entre as enviadas')
                else:
                    erros.append(f'trecho.texto: não é cópia literal do texto da página {resposta.trecho.pagina}')
        if erros:
            raise esquemas.SaidaInvalida('; '.join(erros))
    return validar


def resolver(execucao, documento, candidatos):
    """O Desfecho da camada 4 para a peça. Erros transitórios (llm.ErroTransitorio) sobem para a tarefa."""
    unidade = unidade_da_peca(documento)
    if unidade is None or not candidatos:
        return Desfecho(Situacao.FALHOU, motivo='A peça não tem trecho analisado ou não há candidatos.')
    try:
        texto = mapeamento.texto_da_unidade(unidade)
    except mapeamento.TextoMudou:
        return Desfecho(Situacao.FALHOU, motivo='O texto do documento mudou depois da preparação; gere a síntese de novo.')
    conversa, niveis = mensagens(execucao, documento, unidade, texto, candidatos)
    try:
        resultado = llm.chamar(execucao, 'vincular', conversa, VinculoResidual, niveis, validar=validador(candidatos))
    except llm.EnvioBloqueado as exc:
        return Desfecho(Situacao.BLOQUEADA, motivo=str(exc))
    except llm.ErroTransitorio:
        raise
    except llm.ErroLLM as exc:
        return Desfecho(Situacao.FALHOU, motivo=str(exc))
    resposta = resultado.dados
    if resposta.situacao == 'sem_vinculo':
        return Desfecho(Situacao.SEM_VINCULO)
    if resposta.situacao == 'contexto':  # situação geral do processo ou fato já nos autos (sintese/docs/0038)
        return Desfecho(Situacao.CONTEXTO)
    if resposta.situacao == 'indeterminado':
        return Desfecho(Situacao.INDETERMINADA)
    if resposta.situacao == 'nao_ingerido':  # o sistema pede para ingerir; sem vínculo (sintese/docs/0046)
        return Desfecho(Situacao.NAO_INGERIDA, citado=identificador(resposta.documento))
    destino = next(c for c in candidatos if c.id_documento == identificador(resposta.documento))
    trecho = {'pagina': resposta.trecho.pagina, 'texto': resposta.trecho.texto}
    vinculo = Vinculo(execucao=execucao, origem=documento, destino=destino, relacao=resposta.relacao,
                      camada=Vinculo.Camada.RESIDUO, confianca=regras_vinculo()['residuo']['confianca'],
                      evidencia='escolhido pelo modelo de IA entre os candidatos', trecho=trecho,
                      geracao=resultado.geracoes[-1])
    return Desfecho(Situacao.VINCULADA, vinculo)
