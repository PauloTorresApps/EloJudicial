# Decisões do módulo judicial

Registro das decisões de arquitetura e de produto do módulo `judicial` (ADR), no mesmo formato
das [decisões da ingestão](../../ingestao/docs/README.md): uma decisão registrada não é apagada
nem reescrita. Se mudar, uma nova decisão a substitui.

## Índice

| Nº | Decisão | Status | Data |
|----|---------|--------|------|
| [0001](0001-sincronizacao-dos-processos.md) | Sincronização dos processos (dados básicos, movimentos e documentos, com `consultarAlteracao`) | Aceita (entrada pelos avisos substituída pela 0004; esquema conferido em 2026-12-09, ver a nota) | 2026-11-29 |
| [0002](0002-avisos-urgentes.md) | Reconhecimento dos avisos urgentes (consulta com `tiposAviso=URG` antes da geral) | Aceita (marca permanente de urgente e `todosPrazos` substituídos pela 0012) | 2026-12-01 |
| [0003](0003-abertura-de-prazo.md) | Abertura de prazo pelo Painel (`consultarTeorComunicacao` do aviso ou de todo o processo, com confirmação) | Aceita | 2026-12-01 |
| [0004](0004-validade-e-fila-de-sincronizacao.md) | Validade de uma hora da sincronização e fila dos processos dos avisos | Aceita | 2026-12-01 |
| [0005](0005-tela-nao-espera-o-tribunal.md) | A tela do processo não espera o tribunal quando há dados guardados | Aceita | 2026-12-02 |
| [0006](0006-ritmo-adaptativo-do-limitador.md) | Ritmo adaptativo do limitador | Aceita | 2026-12-02 |
| [0007](0007-numero-oficial-do-evento-e-ordem-no-evento.md) | Número oficial do evento (`idMovimento`) e ordem dos documentos pelo ordinal do rótulo | Aceita | 2026-12-05 |
| [0008](0008-chave-do-processo-na-consulta.md) | Chave do processo enviada com o "Atualizar" (`parametros nome="chave"` no MNI 3.0) | Aceita | 2026-12-08 |
| [0009](0009-redesenho-da-tela-do-processo.md) | Redesenho da tela de detalhes do processo (mantidos a chave e o Atualizar) | Aceita | 2026-12-08 |
| [0010](0010-chave-do-processo-no-download-dos-documentos.md) | Chave do processo também no download dos documentos (lembrada na sessão) | Aceita | 2026-12-08 |
| [0011](0011-chave-do-processo-fora-do-endereco.md) | Chave do processo no corpo do POST, nunca no endereço (registros de acesso) | Aceita | 2026-12-08 |
| [0012](0012-sincronizacao-dos-avisos-com-o-tribunal.md) | Avisos guardados espelham a consulta ao tribunal (atualiza, retira os que não vieram, `todosPrazos` sempre ligado) | Aceita | 2026-12-09 |
| [0013](0013-painel-espelha-as-caixinhas-do-eproc.md) | Painel com as petições à parte (cartões das caixinhas do eproc) e indicadores por processo | Aceita (destaques e indicadores substituídos pela 0014) | 2026-12-09 |
| [0014](0014-painel-em-fila-de-trabalho.md) | Painel em "Precisa da sua atenção", audiências de hoje e Fila de trabalho por etapa, com as listas recolhidas | Aceita | 2026-12-09 |
| [0015](0015-prazos-abertos-por-vencimento-e-linha-ambar.md) | Prazo aberto em ordem de vencimento e linha dos prazos que vencem logo sempre âmbar | Aceita | 2026-12-09 |
| [0016](0016-documento-indisponivel-em-homologacao.md) | Em homologação, a falha ao abrir um documento explica que o tribunal pode não ter o arquivo | Aceita | 2026-12-09 |
| [0017](0017-partes-recolhidas-em-e-outros.md) | Polo com 3 ou mais partes mostra só a 1ª e recolhe as demais em "e outros" | Aceita | 2026-12-09 |
| [0018](0018-nome-do-documento-nas-mensagens-de-erro.md) | Mensagens de erro ao abrir documento dizem qual documento e de qual evento | Aceita | 2026-12-09 |
| [0019](0019-selecao-sugerida-para-atualizar-a-sintese.md) | Seleção de documentos sugerida para atualizar a síntese | Aceita | 2026-12-11 |
| [0020](0020-abrir-prazo-mantido-no-pedido-de-dilacao.md) | "Abrir prazo" continua no aviso de pedido de dilação; outros tribunais seguem adiados | Aceita | 2026-12-11 |
| [0021](0021-selecao-do-processo-baixado.md) | Processo baixado: vêm marcados os documentos do começo e do fim | Aceita | 2026-12-11 |
| [0022](0022-citados-na-selecao-sugerida.md) | Seleção sugerida com os documentos citados por peças lidas | Aceita | 2026-12-11 |
| [0023](0023-trava-do-processo-com-dono-e-renovada.md) | Trava do processo e do tribunal com dono e renovada enquanto a requisição espera | Aceita | 2026-12-18 |
| [0024](0024-captura-dos-hashes-com-prazo.md) | Captura dos hashes só vale até 2 minutos depois da gravação | Aceita | 2026-12-18 |
| [0025](0025-oficio-na-marcacao-automatica.md) | Ofício (tipo 43) na marcação automática da ingestão do EPROC TJTO; Fatura continua fora | Aceita | 2026-12-18 |
| [0026](0026-sistemas-judiciais-em-arquivo.md) | Sistemas judiciais e ambientes de toda instalação em `dados/sistemas.toml`, aplicados a cada migrate; retirada só desativa | Aceita | 2026-12-18 |
| [0027](0027-reabrir-com-a-ultima-selecao-ingerida.md) | Reabrir o processo com a última seleção ingerida; nos eventos novos, a regra de sempre | Aceita | 2026-12-18 |
| [0028](0028-telas-em-paralelo-e-ingestao-em-segundo-plano.md) | Gunicorn com threads (telas não travam juntas) e a ingestão cede a vez do tribunal às telas | Aceita | 2026-12-18 |
