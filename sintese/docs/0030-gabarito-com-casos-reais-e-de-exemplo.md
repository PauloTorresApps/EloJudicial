# 0030. Gabarito da Olhadinha: três casos reais e o resto por casos de exemplo

- **Status:** Aceita
- **Data:** 2026-12-10
- **Origem:** o responsável pelo projeto não tem processos para os casos 1, 2, 3 (cassação e reconsideração), 4,
  5, 7 e 8 da seção 11 do plano; fechar a E9 com casos de exemplo é proposta técnica aceita na entrega.

## Contexto
A E9 ([planos/olhadinha.md](../../planos/olhadinha.md), seção 9.8) mede o quadro nos nove casos da seção 11.
Entre os 351 processos do banco de desenvolvimento, nenhum tem movimento de embargos que alteram a decisão
(198, 871, 15162, 15163), recurso não conhecido (235), reconsideração (190), anulação ou cassação (11373), nem
polo fiscal da lei; e o 5000976-87.2013.8.27.2733 deixou de ter decisões não ingeridas.

## Decisão
1. **Casos reais medidos:** 3 (suspenso), 6 (dois réus, audiência marcada) e 9 (três visões), nas execuções 210 a
   212, conferidos por `conferir_olhadinha` ([0027](0027-gabarito-da-olhadinha-fora-do-git.md)): 3 de 3.
2. **Os demais por casos de exemplo nos testes**, sem processo real e sem gasto:
   - 1, embargos que alteram a decisão: `test_olhadinha.CasosDeExemplo`;
   - 2, recurso não conhecido, e 3, liminar cassada e decisão reconsiderada: `test_vigencia`;
   - 4, resultado só no fim de documento longo: `test_juncao` e `test_unidades`;
   - 5, prazo comum a todos e prazo só para o MP fiscal da lei; 7, sem pendências com decisão não ingerida;
     8, intimação com e sem documento no evento: `test_olhadinha.CasosDeExemplo`.
3. **A E9 e o plano da Olhadinha ficam concluídos.** Quando aparecer um processo real de um dos casos de exemplo,
   ele entra como arquivo em `sintese/avaliacao/real/`, com a síntese gerada sob autorização de gasto.

## Motivo
O que os casos de exemplo não cobrem é a leitura do modelo (se ele extrai bem cada situação); o que o quadro faz
com o que foi extraído está coberto. A leitura do modelo é o objeto do conjunto anotado da síntese (C4, S11 de
`planos/sintese.md`), que segue em aberto.

## Alternativas consideradas
- **Manter a E9 aberta até haver processos:** descartada; não há previsão, e as regras do quadro já estão cobertas.
- **Buscar e baixar processos de outras unidades no tribunal:** descartada; não há processos do responsável nesses
  casos, e baixar processos só para teste fere o uso do MNI (sem rajadas, orçamento único por IP).

## Consequências
- O plano da Olhadinha passa a "implementado". O que resta (revisões das tabelas provisórias, intimações ao MP
  que não é parte, data da audiência, descrições longas) fica listado no plano, seção 9.8.
