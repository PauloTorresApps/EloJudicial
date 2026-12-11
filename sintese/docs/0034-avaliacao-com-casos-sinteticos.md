# 0034. Avaliação da síntese com casos sintéticos, gerados com o modelo de verdade só sob pedido

- **Status:** Aceita
- **Data:** 2026-12-11
- **Origem:** escolha do responsável pelo projeto entre as opções da S11 ([planos/sintese.md](../../planos/sintese.md)):
  avaliar os casos sintéticos com o modelo de verdade, só sob pedido (contra respostas simuladas, que testariam só o
  código). O formato, o usuário próprio da avaliação e os limiares em TOML são proposta técnica aceita.

## Contexto
A S11 pede "formato de anotação; pelo menos 8 casos sintéticos (incluindo 'lote sem a sentença'); `avaliar_sintese`
com código de saída, registrando o hash do retrato de cada perfil avaliado; relatório de calibração que só apoia a
decisão humana". As regras do código (vigência, verificação, montagem) já têm testes com respostas simuladas. O que
falta medir é a leitura do modelo: se, com os prompts de hoje, a síntese de um processo conhecido diz o que deve.
O conjunto real anotado (C4) depende de alguém com formação jurídica; os sintéticos permitem começar antes.

## Decisão
1. **Caso = arquivo TOML** em `sintese/avaliacao/sinteticos/`, versionado: processo fictício (número CNJ válido com a
   origem `9999`, que nenhuma unidade usa), partes, eventos com o código TPU e os textos dos documentos (com sigilo e
   "não ingerido", quando o caso precisa) e o gabarito: estado, fases, alertas esperados e proibidos, vigência das
   decisões pelo "evento.sequência" e trechos esperados e proibidos na síntese ou numa pergunta da Olhadinha, com
   alternativas. Formato no LEIA-ME da pasta; 8 casos (penal, cível, cautelar, ANPP, execução penal).
2. **Usuário próprio**, `avaliacao-sintese`, inativo e sem senha: os processos fictícios e o gasto ficam separados dos
   de qualquer pessoa e nunca são consultados no tribunal (ele não tem credencial).
3. **Gravação pela fonte** (`fonte.gravar_processo_sintetico`): o processo é gravado pela mesma rotina da sincronização
   (`judicial.sincronizacao.gravar`), com o SHA-256 do texto no lugar do hash do tribunal, e um lote de ingestão com o
   texto já extraído; o lote só é recriado se o conteúdo mudou. É a única escrita da síntese em `judicial` e
   `ingestao`, e fica na `fonte.py`, o único arquivo que pode tocá-los (teste de arquitetura).
4. **`avaliar_sintese`**: sem opções, confere as execuções já geradas (sem custo). Com `--gerar`, grava os casos,
   prepara (sem o modelo), mostra a estimativa de cada um e o total, e pergunta (`--sim` aprova); não aprovado,
   descarta. Aprovado, enfileira e espera (até `--esperar` minutos). Sai com 0 se todos os casos conferem e passam
   nos limiares, 1 se não. O relatório mostra o perfil, o modelo e o hash do retrato de cada etapa (e avisa se os
   casos foram gerados com perfis diferentes), o escore, o acerto e o custo de cada caso; `--json` para guardar.
5. **Limiares em `sintese/avaliacao/limiares.toml`**, provisórios até o C4: zero citações inexistentes (definição de
   pronto do MVP), escore mínimo 60 e acerto mínimo de 80% dos itens do gabarito. O relatório de calibração mostra,
   para cada métrica, os valores dos casos, a mediana e quantos passam; não muda os limiares.
6. **Teste sem custo**: cada caso é gravado e preparado nos testes, conferindo o estado, as fases e os alertas da
   preparação. O "lote sem a sentença" é conferido inteiro ali (para na preparação).

## Motivo
Só o modelo de verdade mostra se os prompts leem bem as peças; com o custo de uns US$ 0,50 pelos 8 casos (estimativa
para mais, perfis de 2026-12-11) e a pergunta antes de gastar, a avaliação pode rodar a cada mudança de prompt.
Casos em arquivo, com textos curtos e fatos inequívocos, deixam o gabarito revisável por quem lê e fácil de ampliar.

## Alternativas consideradas
- **Respostas simuladas em cada caso:** descartada pelo responsável; mede o código, que os testes já cobrem, e não o
  modelo.
- **Os dois (simulado nos testes e real sob pedido):** descartada pelo responsável; dobra o trabalho de escrever cada
  caso.
- **`limiares.yaml`, como o plano dizia:** trocado por TOML, como as demais tabelas da síntese, porque YAML exigiria
  uma dependência nova (ADR `ingestao/0012`).
- **Gerar no usuário de quem roda o comando:** descartada; os processos fictícios apareceriam nas telas dele, abri-los
  tentaria consultar o tribunal, e o gasto se misturaria ao orçamento mensal dele.
- **Guardar o relatório no banco:** adiada; o contêiner não escreve no repositório, e o `--json` basta para guardar
  enquanto não houver uso para o histórico.

## Consequências
- A execução de um caso já gerado com os mesmos perfis reaproveita o cache do MAP e as fases (ADR 0033): gerar de
  novo sem mudar os perfis custa quase nada e dá o mesmo resultado; para medir a variação do modelo, mude o perfil
  ou descarte a execução anterior.
- Os gabaritos foram escritos sem formação jurídica específica: o C4 revisa os casos e os limiares.
- As sínteses dos casos ficam no usuário da avaliação, que não entra no sistema: para lê-las, `--mostrar`.
