# 0042. Prompt padrão do sintese-vincular reescrito: hierarquia de decisão e desempate

- **Status:** Aceita
- **Data:** 2026-12-11
- **Origem:** prompt proposto pelo responsável pelo projeto, adaptado tecnicamente ao esquema da ligação; a
  versão adaptada foi aprovada por ele.
- **Complementa:** [0038](0038-peca-que-trata-do-contexto-do-processo.md), [0039](0039-peca-sobre-ato-excluido-nao-vai-ao-modelo.md)
  e [0040](0040-documentos-citados-e-nao-ingeridos.md); corrige um exemplo da 0038

## Contexto
O responsável escreveu um prompt mais completo para a camada 4 da ligação. Ele traz papel, regras de decisão em
hierarquia, regra de desempate e regras de evidência, além de um formato de saída em Markdown com rótulos próprios
("inaugural", "impulso_generico", "candidato_ausente"…). A etapa devolve o JSON `VinculoResidual`, com estes campos:
- `situacao`;
- `documento`;
- `relacao`, que admite só sete valores e só vale quando há vínculo;
- `trecho`, que é literal e conferido;
- `justificativa`.

## Decisão
1. O prompt padrão (`sintese/prompts_padrao/sintese-vincular.md`) adota o papel, a hierarquia, o desempate (o alvo
   principal e mais imediato; em recurso contra sentença integrada por embargos, a decisão mais recente) e a regra
   "nunca chute pelo índice". O formato de saída é trocado por instruções campo a campo. O motivo de uma
   classificação sem vínculo vai na justificativa, com a passagem citada.
2. **A decisão que recebe a denúncia aprecia a denúncia** (vinculado). A 0038 a dava como exemplo de "contexto". A
   descrição do esquema foi corrigida (versão 4).
3. **Documento específico fora dos candidatos continua "indeterminado"**, com aviso, e não "contexto" como
   propunha o texto original. O caso mais comum, a citação "evento N" com documento não ingerido, já tem o aviso
   preciso da 0040. Os casos restantes mostram onde ampliar os candidatos ou trocar o modelo ajudaria.
4. Os exemplos de documentos formais (certidão de publicação, juntada, conclusão) saíram, porque esses documentos
   nunca chegam a esta etapa.
5. O perfil do banco de desenvolvimento foi atualizado.

## Motivo
A hierarquia e o desempate cobrem os erros mais prováveis de ligação: recurso que cita várias peças, embargos que
integram a sentença. O formato precisa ser o do esquema para a resposta ser aceita.

## Alternativas consideradas
- **Usar o prompt com o formato e os rótulos originais:** descartada. Incompatível com a saída estruturada.
- **"Candidato ausente" como contexto:** descartada pelo motivo do item 3.

## Consequências
- O prompt entra no hash do perfil: na atualização (0033), a ligação feita pela IA nas sínteses anteriores deixa de
  ser reaproveitada.
- Num perfil já ajustado no admin de outro computador, o prompt precisa ser trocado à mão.
