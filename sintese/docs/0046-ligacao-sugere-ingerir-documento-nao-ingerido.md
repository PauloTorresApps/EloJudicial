# 0046. A ligação pela IA sugere ingerir o documento não ingerido a que a peça responde

- **Status:** Aceita
- **Data:** 2026-12-14
- **Origem:** proposta do responsável pelo projeto, depois da análise das peças indeterminadas do
  5000976-87.2013.8.27.2733 (pendência A6): "quando o documento referido não consta entre os ingeridos, mas o modelo
  tem a referência dele, o sistema pode solicitar ao usuário a permissão para ingeri-lo". A forma (uma resposta nova
  da ligação e o mesmo aviso da 0040) é uma proposta técnica aceita por ele.
- **Complementa:** [0040](0040-documentos-citados-e-nao-ingeridos.md) e [0042](0042-prompt-do-vincular-reescrito.md)

## Contexto
A 0040 sugere ingerir os documentos que uma peça cita como "evento N". Ela não pega a citação sem número. A decisão
38.1 do 5000976 decreta a prisão "a pedido do Ministério Público". Pelo índice, o pedido é a cota do MP do evento 33
(33.1), que vem logo depois do "Vistas ao MP" do evento 32 e não foi ingerida. O modelo recebeu a 33.1 entre os
candidatos, mas só com a descrição "Cota", sem resumo e sem nada que dissesse que ela não tinha texto. Ele respondeu
"indeterminado", como manda o prompt ("nunca chute pelo índice"), e a síntese ficou com o aviso vago "o modelo de IA
não conseguiu dizer qual".

Na mesma execução, a leitura do MAP ligou a 47.1 à certidão 44.1 e a 49.1 à certidão 48.1, ambas não ingeridas, e
ninguém foi avisado de que faltava o texto delas.

## Decisão
1. **Candidato não ingerido vem marcado:** na lista de candidatos da camada 4, o documento não ingerido (fora os
   formais e os de áudio, vídeo e imagem, como na 0040) aparece com "(NÃO INGERIDO: só a descrição do índice, sem o
   texto)", no lugar do resumo.
2. **Resposta nova, `nao_ingerido`:** quando a peça responde a um ato anterior específico que provavelmente é um
   candidato não ingerido, mas a ligação só se apoia na descrição e na ordem do índice. O modelo preenche documento,
   relação e trecho como no `vinculado`. A conferência exige que o documento seja um dos candidatos não ingeridos e
   que o trecho seja literal. O sistema não cria o vínculo: grava o resíduo `nao_ingerida`, com o documento indicado
   (`ResiduoVinculo.documento_citado`).
3. **Vínculo seguro continua valendo:** se o texto da peça identifica o candidato não ingerido com segurança (cita o
   evento ou o descreve sem ambiguidade), a resposta é `vinculado` e o vínculo é criado, como já fazia a extração.
4. **O mesmo aviso da 0040:** ao fim da ligação, o resíduo `nao_ingerida` e todo vínculo achado pela IA (extração ou
   camada 4) para um documento não ingerido viram o alerta `citacao_nao_ingerida`, sem repetir o par que a
   preparação já avisou. A síntese pronta mostra o botão "Ingerir os documentos citados e atualizar", e o usuário
   confere a seleção antes de ingerir. A atualização (0033) só reaproveita a ligação de uma peça quando os
   candidatos não mudaram: o documento ingerido muda o candidato, e a peça volta ao modelo, agora com o texto.
5. **Sem aviso vago:** a peça `nao_ingerida` não recebe também o `vinculo_indeterminado`.

## Motivo
O índice já diz ao modelo quais documentos existem e o que são. Pedir a ele que aponte o provável documento, sem
afirmar o vínculo, transforma um "indeterminado" sem saída numa providência concreta e barata: ingerir um documento
e refazer só o que mudou. O risco de a indicação estar errada é pequeno, porque ela só sugere a ingestão, que o
usuário confere, e o vínculo só nasce depois, com o texto. Mantém-se a regra de não chutar o vínculo pelo índice.

## Alternativas consideradas
- **Proibir `vinculado` a candidato não ingerido:** chegou a ser implementada e foi descartada no mesmo trabalho.
  Quando a peça diz "apreciando a petição do evento 2", o vínculo é seguro sem o texto do destino, e a extração já
  o aceitava. Proibir só tiraria vínculos corretos.
- **Avisar só pelo "evento N" (0040):** não pega "a pedido do MP", "a certidão retro" e casos parecidos.
- **Sugerir ingerir todos os candidatos não ingeridos de uma peça indeterminada:** mais documentos sem garantia de
  que algum seja o certo. A indicação do modelo restringe a um.
- **Ingerir automaticamente:** descartada pelos motivos da 0040 (a senha do tribunal só vale na sessão, a
  ingestão leva minutos e o usuário quer conferir a seleção).

## Consequências
- O esquema `VinculoResidual` vai à versão 5, e a migração 0019 da síntese acrescenta a situação e o campo.
- O prompt do `sintese-vincular` ganhou a regra 6, no perfil gravado no banco (o prompt que vale) e no arquivo
  padrão. Em outro banco, o perfil precisa receber o texto novo; até lá, o modelo conhece a resposta nova só pela
  descrição do esquema.
- O aviso aparece só depois da geração, porque depende da leitura da IA. Antes de gastar, a estimativa continua
  mostrando só os citados pelo "evento N".
- Na 38.1, a resposta esperada passa a ser `nao_ingerido` apontando a 33.1. A conferência fica para a próxima
  geração do 5000976, que gasta com o modelo.
