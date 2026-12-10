# 0012. Perspectiva da síntese escolhida pelo usuário entre as partes do processo

- **Status:** Aceita (implementada em 2026-12-10: `sintese/perspectiva.py`; `Execucao.perspectiva`, migração
  0010; `sintese/fonte.py`, `partes`; `sintese/consolidacao.py`, `_narrar`; `sintese/execucao.py`,
  `nova_execucao`; `sintese/views.py`, `gerar`; `templates/sintese/perspectiva.html`, `_botao.html`,
  `execucao.html`, `sintese.html`; `sintese/templates/sintese/sintese.md`)
- **Data:** 2026-12-10
- **Origem:** pedido do responsável pelo projeto: a síntese é formada sob a perspectiva e o interesse de uma
  parte (por exemplo, o que importa a um réu saber sobre o andamento, as petições e as decisões). Muda o
  plano, que deixava a "análise por perspectiva" fora do escopo ([planos/sintese.md](../../planos/sintese.md),
  seção 11).

## Contexto

O pedido inicial previa reconhecer sozinho se o usuário é parte ou representante de parte e, só quando não
fosse, pedir a escolha. Nos dados de desenvolvimento isso não se sustenta: o login das credenciais é a
matrícula (6 a 7 caracteres), não o CPF, e o usuário do EloJudicial não tem CPF cadastrado, enquanto partes e
representantes são identificados por CPF/CNPJ. O responsável decidiu, então, que **o usuário sempre escolhe**
a perspectiva, sem verificação automática.

## Decisão

- "Gerar síntese" (telas do processo e do lote) abre a tela de escolha: as partes do processo agrupadas pelo
  polo, como o tribunal as nomeia, e a opção "Nenhuma parte: visão neutra" para quem só acompanha o processo.
  Sem escolha, a síntese não é gerada.
- A escolha fica na execução (`Execucao.perspectiva`: nome, código e descrição do polo; `{}` = visão neutra).
  As execuções anteriores ficam com a visão neutra, que era o comportamento até aqui.
- A perspectiva orienta **só a narrativa de cada fase** (`sintese-narrar`), por uma mensagem do código
  (`perspectiva.instrucao`): dar destaque ao que a parte precisa saber (os pedidos dela e contra ela, as
  decisões que a afetam, as determinações, os prazos e o que depende dela), sem mudar os fatos, a ordem
  cronológica nem as citações, e sem opinar ou aconselhar. Vai no código, e não no prompt do perfil, para
  valer também nos perfis já criados (o prompt inicial só é usado na criação).
- A análise das peças (MAP), a vinculação e o estado (consolidação) continuam neutros: o cache das extrações
  ([0006](0006-cache-por-usuario-e-retrato-do-perfil.md)) segue valendo para qualquer perspectiva, e a
  verificação automática (S8) confere a mesma coisa de antes.
- O texto da síntese traz a linha "Perspectiva: NOME (descrição do polo)" ou "visão neutra"; a tela da
  execução e o histórico mostram a perspectiva.
- A execução PREPARADA (nada gasto com o modelo) com outra perspectiva é descartada e preparada de novo, como
  na [0010](0010-preparada-refeita-apos-nova-ingestao.md). Já aprovada e em andamento, ela continua, e o
  usuário é avisado de que precisa descartá-la para gerar com outra perspectiva.

## Alternativas consideradas

- **Reconhecer o usuário pelo CPF ou pelos avisos do tribunal:** exigiria o CPF no cadastro do usuário ou
  dependeria de o usuário ter recebido aviso no processo; descartado pelo responsável em favor da escolha
  explícita.
- **Perspectiva também no estado (consolidação):** mudaria o que a verificação automática confere, com mais
  risco de erro; o estado é fato processual e não depende de quem lê.
- **Perspectiva no prompt do perfil:** os perfis existentes não seriam atualizados, e um perfil por
  perspectiva multiplicaria a configuração.
- **Guardar a escolha na síntese (uma por processo), e não na execução:** cada execução registra como foi
  gerada; trocar a perspectiva é gerar de novo.

## Consequências

- Um clique a mais para gerar a síntese.
- O nome da parte escolhida vai ao provedor na mensagem da narrativa (os nomes das partes já iam nas
  extrações; documentos, endereços e filiação continuam mascarados pela minimização).
- A tabela de verificação não confere se a narrativa realmente seguiu a perspectiva: isso fica para a
  avaliação do C4.
