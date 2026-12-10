# 0021. Vigência ampliada das decisões e situação do processo

- **Status:** Aceita
- **Data:** 2026-12-10
- **Origem:** etapa E3 da Olhadinha ([planos/olhadinha.md](../../planos/olhadinha.md), seção 3.2). As fontes e a
  ordem de confiança, a leitura da IA (C-b) e o código exato sem herança (C-c) são escolhas do responsável pelo
  projeto ([0016](0016-decisoes-da-olhadinha.md)); o resto é proposta técnica aceita na entrega da etapa.

## Contexto
Até a E2, uma decisão só mudava de situação por recurso (`vigencia.py`, S5). Revogação, reconsideração,
anulação, suspensão, embargos acolhidos e o fim do processo (extinção, trânsito, arquivamento) não apareciam,
e a Olhadinha precisa deles para responder "o que já foi decidido e continua valendo" e "em que pé está o
processo". A consolidação passou a devolver os efeitos lidos nas peças (versão 2 do esquema, E2), mas eles
ficavam só guardados no estado.

## Decisão
1. **Três fontes, nesta ordem de confiança:** movimentos do tribunal, efeitos lidos pela consolidação,
   recursos. As propostas sobre a mesma decisão no mesmo evento são comparadas: vale a mais confiável; as
   que dizem outra coisa geram o alerta `vigencia_conflitante` (aviso). Depois, as escolhidas são aplicadas
   em ordem, do evento mais antigo ao mais recente.
2. **Movimentos pelo código TPU exato** (`sintese/dados/vigencia.toml`), sem herança pela árvore e sem olhar o
   nome. Duas tabelas:
   - `[decisao]`: código → efeito sobre a decisão do evento citado no "Refer. ao Evento" (ou, se o evento
     citado não tem decisão, sobre as que a peça dele recorre ou impugna: recurso recebido com efeito
     suspensivo, embargos acolhidos). Sem referência, não vale para decisão nenhuma. O efeito `nenhum`
     (embargos não acolhidos, recurso sem efeito suspensivo) diz que nada mudou: o efeito lido pela
     consolidação no mesmo evento cai, com o alerta;
   - `[processo]`: código → situação do processo (em andamento, suspenso, extinto, transitado em julgado,
     arquivado), com ou sem referência. Vale o último; o trânsito fica registrado mesmo depois do arquivamento.
   A tabela foi montada a partir da TPU oficial (versão de 2026-11-05), com o nome de cada código conferido por
   teste. 39 códigos em `[decisao]` (5 deles `nenhum`) e 138 em `[processo]`; 3 estão nas duas (revogação da
   suspensão do processo, da suspensão condicional do processo e da transação penal: a decisão cai e o processo
   volta a andar).
3. **Equivalências:** fontes que discordam dentro de um grupo não conflitam. O grupo do recurso provido junta
   reformada, parcialmente reformada, modificada por embargos, substituída, cassada e anulada (a fonte
   "recurso" só sabe "provido"; o tribunal ou as peças dizem como). Revogada e reconsiderada formam outro.
4. **Onde é calculada:** a cada fase da consolidação, com os efeitos registrados até ela e os movimentos até o
   último evento dela (fase sem peça também muda: um trânsito, um arquivamento). O estado de cada fase ganha
   `processo` (`{situacao, evento, transito}`), e a situação vai ao modelo nas fases seguintes.
5. **`StatusDecisao` passa a ser gravada no fim da consolidação** (antes, no fim da vinculação), porque os
   efeitos só existem depois dela. Ganha as situações revogada, reconsiderada, anulada, cassada, suspensa,
   modificada por embargos e substituída ("restabelecida" volta a vigente), a `origem` da última mudança
   (movimento, leitura das peças, recurso) e o `evento` (migração 0012).
6. **Verificação, escore versão 3:** `vigencia_conflitante` (aviso) e `efeito_sem_amparo` (erro: efeito sobre
   peça que não é ato decisório, citando peça que não é do juízo ou não posterior; rede de segurança, porque
   `estado.problemas` já recusa esses deltas).
7. A "Situação atual" da síntese mostra a situação do processo e, em cada decisão, a peça ou o evento que a
   mudou.

## Motivo
O código do movimento é dado estruturado do tribunal e não depende da leitura de ninguém; a leitura da IA cobre
o que o tribunal não codifica (cassação em agravo, substituição por decisão posterior) e é conferida pelo
código; o recurso depende do vínculo e do resultado extraído, dois passos sujeitos a erro. A árvore da TPU
engana: o 157 "Revogação" tem como filhos o 11002 "Revogação da Suspensão do Processo" (o processo volta a
andar) e o 1016 "Suspensão Condicional da Pena".

## Alternativas consideradas
- **Herança pela árvore da TPU**, como nas fases: descartada pelo exemplo acima (C-c).
- **Nome do movimento:** descartado; no dev, "Juntada de certidão - suspensão do prazo" (418 movimentos) tem o
  código 581, de juntada, e não suspende nada.
- **Recurso acima da leitura da IA:** descartado; o julgamento só diz "provido", e a leitura diz se a decisão foi
  cassada, anulada ou reformada.
- **Gravar a vigência na vinculação e outra no fim:** `StatusDecisao` é imutável; duas gravações exigiriam um
  segundo modelo sem ganho, porque nada lê a vigência entre a vinculação e a consolidação.
- **Situação do processo também pela leitura da IA:** adiada; por ora só pelos movimentos, que o tribunal
  sempre manda.

## Consequências
- Nenhuma chamada nova ao modelo; o custo é o de poucas palavras a mais no estado enviado à consolidação.
- Execuções anteriores ficam como estão; as que estavam em andamento na troca têm a vigência gravada no fim da
  consolidação (sem os efeitos, se a vinculação já a tinha gravado).
- A tabela é revista pelo responsável código a código; código novo da TPU não muda nada até entrar nela.
- Os casos 1 a 3 do gabarito (§11 do plano) têm versões sintéticas nos testes (`test_vigencia.py`); os reais
  ficam para o C4.
