# 0003. Abertura de prazo pelo Painel

- **Status:** Aceita (implementada em 2026-12-01: `judicial/avisos.py`, `judicial/mni/`,
  `views_processos.abrir_prazo`, migração `0021`)
- **Data:** 2026-12-01
- **Origem:** pedido do responsável pelo projeto: botão "Abrir Prazo" nos avisos que aguardam
  abertura, com confirmação de que a ciência inicia o prazo e não pode ser desfeita, e escolha entre
  abrir o prazo só daquele aviso ou de todos os avisos do processo

## Contexto

No MNI, a ciência de uma comunicação é dada pela operação `consultarTeorComunicacao`. No eproc
(`MniConsultarTeorComunicacaoRN`), a consulta do teor por `identificadorAviso`:

- **desativa o aviso** sempre: ele não volta no `consultarAvisosPendentes`, e a resposta, que traz o
  teor (e os documentos da comunicação), não é entregue de novo;
- **abre o prazo** só se o prazo ainda não estiver aberto, não for controlado pelo DJEN e o usuário de
  serviço tiver ligada a opção "consulta do teor abre prazo" (`SinConsultaTeorComunicacaoAbrePrazo`,
  cadastro do usuário de sistema no eproc). Desligada, a ciência é registrada sem abrir o prazo;
- devolve o fim do prazo em `dataPrazoCalculado` e o início no parâmetro `dataInicioPrazo`.

A requisição aceita `numeroProcesso` **ou** `identificadorAviso` (`<choice>`). Pelo número, o tribunal
dá ciência de todas as comunicações pendentes do processo.

## Decisão

1. O usuário escolhe o alcance no diálogo de confirmação:
   - **Somente este aviso** (padrão): `identificadorAviso`;
   - **Todos os avisos do processo**: `numeroProcesso`. O diálogo avisa que isso inclui comunicações que
     não aparecem no Painel e mostra quantos avisos do processo aguardam abertura no Painel.
2. O botão aparece só nos avisos com situação "Aguardando Abertura" (MNI 3.0 com
   `informacoesDetalhadas`), ainda sem ciência registrada pelo EloJudicial. O diálogo avisa que o
   usuário dá ciência da intimação (ou de todas as do processo), que o prazo começa a contar naquele
   momento e que a operação não pode ser desfeita.
3. A resposta bruta é gravada (`ConsultaTeor`) **antes** de ser interpretada, como nas consultas de
   avisos.
4. Com sucesso, o aviso guarda `ciencia_em`. Se vier `dataPrazoCalculado`, passa a "Aberto", com
   `finalPrazo`/`inicioPrazo` nos parâmetros (formato do `consultarAvisosPendentes`), e vai para a seção
   dos prazos abertos. Sem essa data, o usuário é avisado de que o tribunal não informou o prazo final e
   de que deve conferir no próprio sistema. O botão some nos dois casos, porque o aviso já foi consumido.
   Quando o alcance é o processo, **todos** os avisos guardados do processo que aguardavam abertura
   recebem a ciência, porque o tribunal consome todos. As datas vêm da comunicação de mesmo id quando ela
   está na resposta.
5. Uma trava em cache por processo (usuário e ambiente) impede que um clique duplo, ou as duas opções ao
   mesmo tempo, gerem duas chamadas ao tribunal.
6. No MNI 2.2.2, a operação não está implementada (os avisos dessa versão não informam a situação, e o
   botão não aparece).

## Consequências

- A abertura depende da configuração do usuário de serviço no eproc. Com a opção desligada, o aviso
  é consumido sem abrir o prazo. Isso precisa ser verificado na primeira validação em produção.
- O teor fica guardado só na resposta bruta. Exibi-lo na tela é uma evolução possível.
- Por processo, a associação entre comunicação e aviso supõe que o `id` da comunicação é o `idAviso` do
  `consultarAvisosPendentes`. No eproc, sem `identificadorAviso`, o `id` vem de `getNumIdAviso()`. Isso
  também deve ser confirmado em produção; se não coincidir, os avisos recebem a ciência, mas ficam sem as
  datas do prazo.
