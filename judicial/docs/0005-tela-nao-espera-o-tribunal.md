# 0005. A tela do processo não espera o tribunal quando há dados guardados

- **Status:** Aceita (implementada em 2026-12-02: `sincronizacao.abrir` e `sincronizacao.verificar`, tarefa
  `judicial.verificar_processo`). Complementa a [0004](0004-validade-e-fila-de-sincronizacao.md): muda o que
  acontece ao abrir um processo **fora** da validade de uma hora.
- **Data:** 2026-12-02
- **Origem:** comparação, pedida pelo responsável pelo projeto, com uma abordagem de "gateway" para o
  tribunal (orçamento global de requisições, classes de prioridade, redução da demanda). Desta, foram
  adotados agora: a tela servida do banco enquanto o tribunal é verificado (stale-while-revalidate) e o
  ritmo adaptativo do limitador ([0006](0006-ritmo-adaptativo-do-limitador.md)).

## Contexto

Pela 0004, um processo sincronizado há mais de uma hora fazia a tela esperar o `consultarAlteracao` (e,
havendo mudança, o `consultarProcesso`). Com a vez do tribunal ocupada, a tela esperava até 20 s e podia
receber "O tribunal está atendendo outras consultas". Cada tela esperando prende um dos 3 processos do
gunicorn, sem threads (questão em aberto na 0004).

O TJTO bloqueia requisições abusivas por IP: o orçamento de requisições é um só para todos os usuários.

## Decisão

1. **Processo com dados guardados e fora da validade** (`abrir`):
   - a tela é montada na hora com os dados do banco, mostra "Sincronizado em …" e "Verificando atualizações
     no tribunal…", e recarrega sozinha a cada 3 s (htmx, o mesmo mecanismo da fila);
   - a verificação vai para o worker (tarefa `judicial.verificar_processo`, fila Celery `ingestao`), que
     usa o mesmo fluxo da tela (`acessar`: `consultarAlteracao` e só os conjuntos que mudaram);
   - quando ela termina, o processo está dentro da validade e a recarga seguinte vem do banco, já
     atualizada, e para de recarregar.
2. **Uma verificação por processo de cada vez.** O login e o hash da senha ficam no cache sem persistência
   (`mni:verificacao:{processo}`, 5 min), nunca na mensagem da fila. A mesma chave marca a verificação como
   pendente: recargas e outras abas não agendam outra. Se a fila está com o processo, a tela não agenda e
   espera a fila.
3. **Prioridade de tela.** A verificação não roda em `limitador.segundo_plano()`: a fila cede a vez a ela.
   Como roda no worker, pode esperar a vez por até 2 min (`ESPERA_VERIFICACAO`) sem prender o gunicorn.
4. **Falhas.** O resultado da falha fica no cache por 5 min (`mni:verificacao:falha:{processo}`), e nesse
   tempo a tela não agenda outra verificação sozinha:
   - tribunal fora do ar ou ocupado: a tela mostra os dados guardados com o aviso;
   - senha recusada ou processo recusado: a tela mostra como na consulta direta (pede a senha; "Processo
     não disponível"). Com a senha recusada, a marca é apagada ao ser exibida, e a próxima abertura, com a
     senha nova, verifica de novo.
5. **Continuam esperando o tribunal na própria tela:** o processo sem dados guardados (nunca aberto ou só o
   registro leve do aviso), o botão "Atualizar" (`?atualizar=1`) e a abertura de prazo.

## Consequências

- Abrir um processo já guardado nunca espera o tribunal. As telas esperando o tribunal, e com elas a
  pressão sobre o gunicorn, ficam restritas aos casos do item 5.
- Durante a verificação (em geral, segundos), a tela é redesenhada a cada 3 s: uma seleção de documentos
  feita nesse intervalo pode se perder.
- A verificação depende de uma vaga no worker da fila `ingestao`. Com as vagas ocupadas (ingestão longa,
  filas de tribunais), ela atrasa, e a tela continua mostrando os dados guardados. A proposta 3 da 0004
  (fila Celery própria para o tribunal) resolveria isso e continua aguardando decisão.

## Não adotado da abordagem comparada

- **Compartilhar a sincronização entre usuários:** a credencial de cada um enxerga dados diferentes
  (sigilo, documentos restritos) e os avisos são pessoais. Cada usuário segue com a sua cópia (0004).
- **Sincronização periódica e consulta de avisos por cron:** a senha fica só no cache, sem persistência,
  pela validade da sessão (`MNI_SENHA_TTL`). Sem a sessão do usuário não há credencial. Guardá-la de forma
  persistente é uma decisão de segurança à parte.
- **Token bucket:** permite pequenas rajadas. O limitador (uma requisição por vez por tribunal, com
  intervalo) é mais conservador e continua.
