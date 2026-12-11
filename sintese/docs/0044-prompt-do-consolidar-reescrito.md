# 0044. Prompt padrão do sintese-consolidar reescrito; o efeito lido no texto é sempre registrado

- **Status:** Aceita
- **Data:** 2026-12-11
- **Origem:** prompt proposto pelo responsável pelo projeto, adaptado tecnicamente ao esquema do delta; a versão
  adaptada foi aprovada por ele.
- **Complementa:** [0041](0041-prompt-do-mapear-reescrito.md) a [0043](0043-prompt-do-narrar-reescrito.md)

## Contexto
O responsável escreveu um prompt mais completo para a consolidação. Ele traz papel, regras inegociáveis (só o
delta, integridade de chaves, fidelidade, rastreabilidade, vigência, contradições, neutralidade), dimensões
monitoradas e um formato de saída em quatro seções (ADICIONAR, ATUALIZAR, ENCERRAR, DUVIDAS_E_CONFLITOS). Ele
também pediu que o delta seja validado antes de ser aplicado, para que uma chave ou um documento inventados não
contaminem a fase seguinte.

## Decisão
1. O prompt padrão (`sintese/prompts_padrao/sintese-consolidar.md`) adota as regras do responsável e troca o formato
   pelas instruções para cada campo do `DeltaFase`:
   - ADICIONAR vira `novos`;
   - ATUALIZAR e ENCERRAR viram `mudancas` (encerrar é mudar para uma situação final);
   - DUVIDAS_E_CONFLITOS vira `incertezas`;
   - o efeito sobre decisão anterior vai em `efeitos`, apontando a decisão pelo documento, porque decisões não
     têm chave.
2. As dimensões monitoradas foram reduzidas às cinco categorias do estado. Recursos e situação do processo são
   calculados pelo sistema; valores vão em obrigação ou medida.
3. **O efeito lido no texto é sempre registrado.** A versão original mandava manter a vigência do sistema e só
   anotar a divergência. Mas o efeito declarado pela consolidação é uma das fontes da vigência, e o sistema decide
   entre as fontes (movimento > consolidação > recurso). Deixar de registrá-lo apagaria uma revogação que os
   movimentos não mostram. A dúvida vai para `incertezas` só quando o texto é ambíguo.
4. **A validação pedida já existia** (`estado.problemas`): chave de mudança existente, documento no índice e não
   posterior, peça da mudança e do efeito desta fase, situação válida para a categoria, polos válidos, decisão
   afetada que é de fato decisão. O delta inválido volta ao modelo com os erros e, depois das tentativas, a
   execução falha. Nenhuma mudança no código.
5. O perfil do banco de desenvolvimento foi atualizado.

## Motivo
As regras do responsável deixam o delta mais disciplinado. O ajuste do item 3 preserva a fonte de vigência que só
a leitura das peças dá.

## Alternativas consideradas
- **Usar o formato em quatro seções:** descartada. Incompatível com a saída estruturada.
- **Manter a vigência do sistema e só anotar a divergência:** descartada pelo motivo do item 3.

## Consequências
- O prompt entra no hash do perfil: o estado das fases das sínteses anteriores deixa de ser reaproveitado na
  atualização (0033).
- Num perfil já ajustado no admin de outro computador, o prompt precisa ser trocado à mão.
- Com os quatro prompts novos, a avaliação dos 8 casos fictícios é a conferência que falta.
