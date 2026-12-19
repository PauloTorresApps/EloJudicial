# 0026. Os sistemas judiciais e ambientes de toda instalação ficam num arquivo, não em migrações

- **Status:** Aceita
- **Data:** 2026-12-18
- **Origem:** escolha do responsável pelo projeto

## Contexto

Os 23 sistemas judiciais e 36 ambientes que toda instalação recebe vinham de oito migrações de carga (0002, 0004,
0007 a 0011 e 0014), cada uma com o histórico de onde veio o endereço. Para saber o cadastro padrão era preciso
somá-las, e cada sistema novo pedia uma migração. Na consolidação das migrações
([core/docs/0004](../../core/docs/0004-consolidacao-das-migracoes.md)), essas cargas não cabem na migração única.

## Decisão

- O cadastro padrão fica em `judicial/dados/sistemas.toml`: uma tabela por sistema (descrição, portal, ativo) com
  os ambientes (ordem, descrição, URL do WSDL, homologação, ativo), e os comentários de origem de cada um.
- É aplicado a cada `migrate` (sinal `post_migrate`) e por `manage.py aplicar_sistemas`:
  - sistema ou ambiente que o arquivo ainda não ofereceu é criado; se já existe (o sistema pelo nome, o ambiente
    pela descrição ou pela URL), fica como está;
  - o que o arquivo ofereceu e não tem mais é **desativado, nunca apagado**;
  - depois de criado, o cadastro é do admin: o que se corrige ou apaga lá não é refeito.
- `judicial.CadastroAplicado` guarda o que o arquivo já ofereceu.

## Motivo

Cadastro padrão num lugar só, legível e revisado no git; sistema novo é uma linha no arquivo. O endereço de um
tribunal muda e é corrigido no admin, por isso o arquivo não sobrescreve o que já criou. Apagar um sistema levaria
junto credenciais, processos e avisos, por isso a retirada só desativa.

## Alternativas consideradas

- **Continuar com migrações de carga:** espalhado e acumulando. Descartada.
- **Arquivo como espelho do cadastro (atualiza e apaga):** desfaria as correções do admin e poderia apagar dados dos
  usuários. Descartada.
- **Só acrescentar, sem registro do oferecido:** o que fosse apagado no admin voltaria a cada `migrate`. Descartada.

## Consequências

- Banco novo sai com o mesmo cadastro que a cadeia antiga produzia (conferido campo a campo).
- Nos bancos existentes, a primeira aplicação encontra tudo cadastrado e só registra como oferecido.
- Correção de endereço que deva valer em todas as instalações precisa ir ao arquivo **e** ao admin de cada uma
  (o arquivo não sobrescreve o que já criou).
