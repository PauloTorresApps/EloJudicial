

def sem_consulta_de_urgentes(teste):
    """Desliga a consulta só de urgentes (tiposAviso=URG) que antecede a consulta geral de avisos.

    Para os testes da consulta geral, cujo tribunal simulado devolve a mesma resposta a toda requisição
    (sem isto, todos os avisos viriam também na consulta de urgentes). O fluxo dos urgentes tem testes próprios.
    """
    from unittest import mock

    p = mock.patch('judicial.mni.consultar_avisos_urgentes', return_value=None)
    p.start()
    teste.addCleanup(p.stop)
