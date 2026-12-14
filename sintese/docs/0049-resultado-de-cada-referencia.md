# 0049. Cada referência da peça leva o resultado do seu comando

- **Status:** Aceita
- **Data:** 2026-12-14
- **Origem:** escolha do responsável pelo projeto, depois de apontar que a decisão 141.1 do 5000976-87.2013.8.27.2733
  "se refere diretamente ao evento 129". Ele propôs montar uma árvore de relacionamentos de cada documento lido. A
  forma adotada (o resultado em cada referência, em vez de uma árvore) é proposta técnica aceita por ele.
- **Complementa:** [0006](0006-cache-por-usuario-e-retrato-do-perfil.md) e [0019](0019-referencia-a-anexo-do-mesmo-evento.md)

## Contexto
A leitura de cada peça (`sintese-mapear`) traz um resultado para a peça inteira e, em cada referência a outro
documento, só o tipo da relação. A 141.1 tem dois comandos:
- "HOMOLOGO os cálculos encartados no evento 129" (decide);
- "No tocante ao pedido de remição (ev. 133), intime-se o MP e a defesa para que manifestem" (só abre vista).

O modelo marcou as duas referências como "aprecia", e a peça tem o resultado "homologado". A verificação viu uma
decisão com resultado que "aprecia" a petição 133.1, cujos pedidos (remição e atualização do cálculo) continuavam
pendentes, e gerou o aviso `pendencia_com_decisao_posterior` na execução 53. O aviso era falso: os pedidos continuam
pendentes, e a síntese acertou. A vigência e a consolidação também atribuíam o resultado da peça a tudo o que ela
"aprecia".

As referências não se perderam: as três (129, 133 e 126) foram lidas com o trecho certo. O que faltava era dizer o que o
ato fez com cada documento citado.

## Decisão
1. **Resultado por referência:** cada referência do esquema da leitura (`esquemas.Referencia`) ganha o campo
   `resultado`, com os mesmos valores do resultado da peça. É o que a peça decidiu sobre aquele documento, ou
   `nao_se_aplica` quando não decidiu sobre ele, mesmo que lhe dê andamento (vista, intimação, diligência). Versão do
   esquema 3.
2. **"aprecia" é decidir:** o prompt padrão do `sintese-mapear` diz que "aprecia" vale só quando a peça decide sobre
   o documento, e que o ato que só lhe dá andamento ou o cita é "menciona", com o exemplo da 141.1. O texto foi
   gravado também no perfil do banco.
3. **Correção na ligação:** a referência "aprecia" com o resultado `nao_se_aplica` vira "menciona" ao gerar o vínculo
   (`vinculos.relacao_da_referencia`), mesmo que o modelo erre só a relação.
4. **O vínculo guarda o resultado** (`Vinculo.resultado`, migração 0021). `Pecas.resultado_do_vinculo` dá o que a
   origem decidiu sobre o destino: o resultado da referência, quando há; senão (vínculos de outras camadas ou
   extrações antigas), o da peça inteira, como antes.
5. **Quem usa o resultado da ligação:** a vigência (o julgamento do recurso usa o resultado sobre o recurso), a
   verificação (`pendencia_com_decisao_posterior`) e a consolidação, que passa a ver "aprecia [doc:...], resultado:
   homologado" na ficha de cada peça.

## Motivo
A peça com vários comandos é comum: decisão que homologa um cálculo e abre vista sobre um pedido, sentença que julga
uma ação e extingue outra, acórdão que provê um recurso e nega outro. Com um resultado só por peça, o sistema
atribuía a decisão a tudo o que ela cita. O resultado de cada referência resolve isso na origem, pela leitura do texto,
sem depender de uma lista de verbos.

## Alternativas consideradas
- **Árvore de relacionamentos por documento** (proposta do responsável): as ligações entre os documentos já formam a
  estrutura do processo (uma rede, não uma árvore: uma peça responde a várias e é respondida por várias). Uma árvore
  por documento seria uma vista dela, sem informação nova, e não resolveria o caso da 141.1.
- **Só a verificação ignorar o "aprecia" cujo trecho não traz verbo decisório:** sem custo, mas depende de uma lista
  de verbos e só corrige o aviso, não a vigência nem a consolidação.
- **Um campo separado para o efeito (decide, providência, menção):** a relação e o resultado já dizem isso; um campo a
  mais pediria ao modelo uma classificação redundante.

## Consequências
- As leituras em cache deixam de valer (versão 3 do esquema): a próxima síntese de cada processo relê todas as peças,
  com o custo de uma primeira geração.
- As extrações antigas continuam legíveis: sem o resultado na referência, vale o comportamento anterior.
- O ajuste de prompts do item C2 da lista de pendências deve ser feito junto, para pagar a releitura uma vez só.
