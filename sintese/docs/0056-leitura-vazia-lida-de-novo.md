# 0056. Leitura vazia do MAP: pedida de novo uma vez, e avisada se ficar vazia

- **Status:** Aceita
- **Data:** 2026-12-18
- **Origem:** proposta técnica aceita pelo responsável pelo projeto (pendência A6, primeira proposta)
- **Complementa:** [0020](0020-citacao-literal-por-letras-e-numeros.md)

## Contexto
A leitura da petição de progressão 81.1 do 5000976-87.2013.8.27.2733 voltou como `sentenca`, autor MP, sem
resumo, sem fatos e sem itens. A conferência do MAP só olhava os trechos e as referências, e uma leitura vazia não
tem nenhum dos dois. Ela foi aceita, gravada no cache, e o pedido de progressão ficou fora da síntese, sem aviso.
Qualquer peça pode ter o mesmo destino.

## Decisão
1. A conferência (`mapeamento.validador`, com `sintese/leitura_vazia.py`) trata como vazia:
   - a leitura sem resumo, de uma unidade com texto (30 tokens estimados ou mais);
   - a leitura sem fatos e sem itens, de uma peça de 2 páginas ou mais, lida inteira numa unidade, com 500 tokens
     estimados ou mais.
   Os limites ficam em `sintese/dados/verificacao.toml`, seção `[leitura_vazia]`.
2. Na primeira leitura vazia, a conferência pede outra, dizendo o que faltou e quantas páginas a peça tem. Se o
   modelo insistir, a leitura é aceita, com a ressalva "Lida de novo a pedido da conferência" nas incertezas.
3. A verificação da síntese grava o alerta `leitura_vazia` (aviso) para a peça que ficou vazia, que pesa no escore
   (versão 5 do escore).
4. A versão da leitura passa a 4. As leituras da versão 3 continuam reaproveitadas
   (`esquemas.VERSOES_COMPATIVEIS_DA_EXTRACAO`), menos as vazias sem a ressalva, que são lidas de novo. A
   estimativa de custo conta essas novas leituras.

## Motivo
A leitura vazia de uma peça com texto é quase sempre falha do modelo, e uma nova leitura costuma resolver. Mas há
peças que de fato não relatam nem pedem nada (lista de anexos, tabela, capa), e recusar de vez faria a peça falhar
depois de gastar as tentativas. Pedir uma vez e avisar o que ficou vazio cobre os dois casos.

A regra de "sem fatos e sem itens" vale só para a peça lida inteira: numa peça longa, dividida em faixas, uma faixa
do meio pode não ter nada a registrar.

## Alternativas consideradas
- **Recusar sempre a leitura vazia:** a peça que de fato não tem fatos falharia sem necessidade, e a falha de uma
  sentença derruba a execução.
- **Só avisar, sem pedir de novo:** o usuário veria o aviso, mas a síntese continuaria sem o que a peça diz.
- **Subir a versão da leitura sem compatibilidade:** relia todas as peças de todos os processos, com custo, para
  corrigir só as vazias. A leitura gravada não pode ser alterada nem apagada (é imutável, e as execuções antigas
  apontam para ela), então a versão nova com as anteriores compatíveis é o caminho para refazer só as vazias.

## Consequências
- Cada leitura vazia custa no máximo uma chamada a mais do modelo.
- A próxima síntese de um processo que tenha leitura vazia no cache relê só essas peças.
- O escore de uma síntese com peça que ficou vazia cai 5 pontos por peça.
