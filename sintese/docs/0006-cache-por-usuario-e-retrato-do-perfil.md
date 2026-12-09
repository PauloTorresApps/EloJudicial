# 0006. Cache das extrações por usuário e por retrato do perfil

- **Status:** Aceita (implementada com a síntese; status corrigido na conferência de 2026-12-09)
- **Data:** 2026-12-04
- **Origem:** plano de implementação ([planos/sintese.md](../../planos/sintese.md))

## Contexto
O mesmo documento pode estar em vários lotes do usuário, e a síntese pode ser gerada de novo depois
de novos documentos. Reanalisar o que não mudou custa dinheiro. Mas o acesso ao conteúdo é decidido
pelo tribunal, por credencial
([ingestao/0009](../../ingestao/docs/0009-arquivos-pertencem-ao-usuario.md)), e os perfis do
`openrouter` são editáveis
([openrouter/0002](../../openrouter/docs/0002-perfis-editaveis-guardam-os-prompts.md)).

## Decisão
- Uma extração é reaproveitada só se coincidirem: o **dono**, o SHA-256 da unidade, o **hash do
  retrato do perfil** usado e a versão do esquema de saída. Uma restrição de unicidade no banco
  garante isso.

## Alternativas consideradas
- **Cache entre usuários:** mais barato, mas um usuário receberia análise de documento que o
  tribunal só entregou a outro.
- **Cache pelo nome do perfil:** editar o prompt ou o modelo não invalidaria as extrações antigas.

## Consequências
- O mesmo documento é analisado uma vez por usuário.
- Editar um perfil faz a próxima execução pagar as chamadas de novo.
