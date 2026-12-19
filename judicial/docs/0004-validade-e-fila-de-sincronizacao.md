# 0004. Validade de uma hora e fila de sincronização dos processos dos avisos

- **Status:** Aceita (implementada em 2026-12-01: `judicial/sincronizacao.py`, `judicial/tasks.py`,
  migração `0022`). Substitui, na [0001](0001-sincronizacao-dos-processos.md), a decisão
  "Entrada pelos avisos pendentes: registro leve, sem nenhuma requisição a mais". Complementada pela
  [0005](0005-tela-nao-espera-o-tribunal.md): fora da validade, a tela vem do banco e o worker verifica
- **Data:** 2026-12-01
- **Origem:** pedido do responsável pelo projeto. A lista de processos ficava sem as partes da maioria
  dos processos (só o registro leve dos avisos), e cada abertura de um processo consultava o tribunal

## Contexto

Pela 0001, o processo de um aviso entrava só com o que o aviso traz. No MNI 3.0 isso exclui as partes,
os movimentos e os documentos, e o processo só era sincronizado quando o usuário o abria. Em produção
local, 181 dos 186 processos estavam nessa situação. Além disso, cada acesso a um processo já gravado
fazia um `consultarAlteracao`, mesmo que o processo tivesse acabado de ser sincronizado.

A 0001 descartou a fila porque ela faria cerca de 100 requisições seguidas ao tribunal. Essa objeção é
resolvida pelo espaçamento: um processo por vez, com intervalo entre eles, além do limitador.

## Decisão

1. **Horário da sincronização** (`Processo.sincronizado_em`). Guarda a última vez que os dados
   guardados foram confirmados com o tribunal: consulta completa, gravação dos conjuntos que mudaram ou
   `consultarAlteracao` sem mudanças. A migração preenche esse horário nos processos já sincronizados.
2. **Validade de uma hora** (`MNI_SINCRONIZACAO_VALIDADE`, 3600 s):
   - sincronizado há menos de uma hora, o processo é exibido do banco, sem requisição;
   - só o botão "Atualizar" (`?atualizar=1`) verifica as alterações dentro desse prazo;
   - processo nunca sincronizado (só o registro leve) é sempre sincronizado por completo ao ser aberto.
   - O cabeçalho do processo mostra "Sincronizado em dd/mm/aaaa hh:mm".
3. **Fila dos processos dos avisos.** A cada consulta de avisos pendentes bem-sucedida, os processos
   retornados entram na fila (`Processo.na_fila_desde`). Ficam de fora os já na fila e os sincronizados
   há menos de uma hora. A tela dos avisos não faz nenhuma requisição a mais.
4. **Processamento** (tarefa `judicial.sincronizar_fila`, fila Celery `ingestao`):
   - uma execução por tribunal (trava no cache), com rodízio entre os usuários (ver "Decisão: uma fila
     por tribunal" abaixo; a primeira versão tinha uma execução por usuário e ambiente);
   - um processo por vez, com `MNI_FILA_INTERVALO` (10 s) entre eles, além do intervalo do limitador
     entre requisições;
   - cada processo passa pelo mesmo fluxo da tela (`acessar`): o processo ainda não sincronizado tem
     consulta completa, com a captura dos hashes 5 s depois; o já sincronizado recebe
     `consultarAlteracao` e só os conjuntos que mudaram;
   - processo sincronizado por uma tela depois de entrar na fila é pulado;
   - erro num processo não para a fila. Senha recusada para a fila e apaga o acesso;
   - uma trava por processo impede que a tela e a fila o sincronizem ao mesmo tempo. A tela espera até
     15 s; depois mostra os dados guardados com um aviso ou pede para tentar de novo.
5. **Acesso da fila.** O login e o hash da senha ficam no cache sem persistência (validade da senha),
   nunca na mensagem da fila, como na captura dos hashes. São apagados ao sair do EloJudicial e ao
   encerrar o acesso ao sistema. Sem acesso, a fila para, e os processos pendentes esperam a próxima
   consulta de avisos.

## Consequências

- A lista de processos passa a ter as partes depois que a fila passa. Enquanto isso, mostra
  "Na fila de sincronização".
- Com 50 avisos de processos novos, a fila leva cerca de 50 × (2 requisições + 10 s), uns 12 minutos.
  O ritmo é ajustado por `MNI_FILA_INTERVALO`.
- Os dados exibidos podem ter até uma hora de atraso em relação ao tribunal, salvo pelo botão
  "Atualizar".

## Questão em aberto: vários usuários simultâneos (2026-12-01)

**Pergunta do responsável pelo projeto:** "E se houver vários usuários simultâneos abrindo processos e
consultando avisos?"

### O que esta decisão já garante

- **O tribunal não recebe rajadas.** Toda requisição, da tela ou da fila, de qualquer usuário, passa
  pelo limitador (`judicial/limitador.py`): uma trava por tribunal no Redis, uma requisição por vez e
  `MNI_INTERVALO` (2 s) entre elas. Com 1 ou 50 usuários, o tribunal recebe no máximo uma requisição a
  cada 2 s, mais o tempo de resposta.
- **O mesmo processo não é sincronizado duas vezes ao mesmo tempo:** a trava por processo vale para
  duas abas e para a tela e a fila juntas.
- **Uma fila por usuário e ambiente:** consultas de avisos repetidas não criam filas paralelas.
- **Cada usuário tem a sua cópia do processo.** Dois usuários com o mesmo processo geram duas
  sincronizações, o que é correto, porque o acesso e os avisos de cada um são próprios.

### Onde a decisão, como está, se comporta mal

1. **A fila disputa a vez com as telas.**
   - O limitador não tem prioridade: quem pegar a trava primeiro passa.
   - Com algumas filas rodando, o tribunal fica ocupado quase o tempo todo com a sincronização em
     segundo plano.
   - Quem abre um processo ou consulta avisos espera até `ESPERA_TELA` (20 s) e pode receber "O
     tribunal está atendendo outras consultas do EloJudicial".
   - O `MNI_FILA_INTERVALO` vale dentro de cada fila, não somado entre elas. Quatro filas juntas
     ocupam o tribunal quase sem pausa.
2. **A fila ocupa o worker da ingestão.**
   - `judicial.sincronizar_fila` roda na fila Celery `ingestao`, que tem 4 vagas. Uma fila de 181
     processos ocupa uma vaga por cerca de 45 minutos.
   - Com 4 usuários consultando avisos, a ingestão de documentos e a captura dos hashes
     (`judicial.capturar_hashes`) ficam paradas.
   - Sem os hashes, a próxima abertura desses processos repete a sincronização completa.
3. **O gunicorn tem só 3 processos, sem threads** (`Dockerfile`: `--workers 3`). Isso já existia, mas a
   disputa pelo tribunal agrava o problema.
   - Cada tela que espera o tribunal prende um processo do gunicorn.
   - Três usuários esperando deixam o EloJudicial inteiro sem responder, inclusive as telas que não
     falam com o tribunal.
4. **Injustiça entre usuários.** As filas de cada usuário disputam a vez igualmente. A de quem tem 181
   processos ocupa uma vaga do worker por muito mais tempo que a de quem tem 3.

### Propostas

1. **Prioridade da tela sobre a fila.** Enquanto uma tela espera a vez de um tribunal, ela deixa uma
   marca no Redis. A fila vê a marca antes de pedir a vez e cede. **Aceita e implementada**: veja a
   seção "Decisão: a tela tem prioridade" abaixo.
2. **Um sincronizador por tribunal, em vez de uma fila por usuário.** **Aceita e implementada**: veja
   "Decisão: uma fila por tribunal" abaixo.
   - Uma única execução por tribunal percorre as filas de todos os usuários em rodízio: um processo de
     cada usuário por vez.
   - O ritmo da sincronização em segundo plano fica limitado no total, por exemplo um processo a cada
     10 s por tribunal, sobrando sempre espaço para as telas.
3. **Fila Celery própria** (`sincronizacao`, com 1 vaga). A ingestão e a captura dos hashes deixam de
   ficar presas atrás da sincronização.
4. **Gunicorn com threads** (por exemplo `--workers 3 --threads 8`), para que telas esperando o tribunal
   não travem o site. O código já usa o Redis para as travas e não depende de estado em memória.

As propostas 3 e 4 continuavam aguardando decisão. Em 2026-12-18, a 4 foi aceita, junto com a ingestão em
segundo plano ([0028](0028-telas-em-paralelo-e-ingestao-em-segundo-plano.md)); a 3 e a quantidade de partes na lista
ficam como estão, porque não incomodam no uso.

## Decisão: a tela tem prioridade (2026-12-01)

Decisão do responsável pelo projeto: "A tela tem prioridade sobre a fila. Se um usuário abrir um
processo, o processo deverá ser consultado e carregado."

1. **Prioridade no limitador** (`judicial/limitador.py`).
   - O que roda dentro de `limitador.segundo_plano()` (a fila de sincronização e a captura dos hashes)
     não pega a vez enquanto houver uma tela esperando pelo mesmo tribunal.
   - A tela que espera grava a marca `mni:tela_esperando:{tribunal}` no cache e a renova a cada
     tentativa (validade de 2 s). O segundo plano só disputa a trava quando a marca não existe.
   - Uma requisição de segundo plano já em andamento não é interrompida. A tela espera, no máximo, por
     ela e pelo intervalo mínimo entre requisições.
   - O segundo plano espera pela vez até 30 minutos (`ESPERA_SEGUNDO_PLANO`), em vez dos 60 s de antes:
     ceder a vez não pode virar falha. A trava da fila (`TRAVA_FILA_TTL`) passou a 40 minutos.
2. **A tela não dá erro quando a fila está com o processo.**
   - Se a fila está sincronizando o processo aberto, a tela espera até 15 s pela trava do processo.
   - Passado esse tempo:
     - **processo já sincronizado:** mostra os dados guardados, com o aviso de atualização em
       andamento;
     - **processo só com o registro leve:** mostra "O processo está sendo sincronizado. Ele será
       exibido assim que terminar.".
   - Nos dois casos, a tela tenta de novo sozinha a cada 3 s (htmx, sem forçar a verificação). Quando a
     fila termina, o processo está sincronizado há menos de uma hora e aparece do banco, sem nova
     requisição.
3. A ingestão de documentos (`ingestao/tasks.py`) **não** entrou no segundo plano: ela continua
   disputando a vez com as telas, como antes. Incluí-la é uma decisão à parte. (Incluída em 2026-12-18, pela
   [0028](0028-telas-em-paralelo-e-ingestao-em-segundo-plano.md).)

## Decisão: uma fila por tribunal (2026-12-01)

Decisão do responsável pelo projeto: "Cada tribunal tem sua própria fila, pois as requests para um não
influenciam no outro." A vez das requisições já era por tribunal (`limitador.chave_tribunal`: os hosts
do mesmo tribunal contam juntos, como `eproc1g-ws.tjto.jus.br` e `eproc2g.hmlg.tjto.jus.br`).

1. A tarefa `judicial.sincronizar_fila` recebe a chave do tribunal (`sincronizacao.tribunal_do_ambiente`).
   Há uma execução por tribunal (trava `mni:fila:trava:{tribunal}`), e os tribunais andam em paralelo.
2. Cada execução percorre os processos na fila de todos os ambientes do tribunal, de todos os usuários,
   **em rodízio**. O próximo é sempre o do usuário (par usuário/ambiente) atendido há mais tempo. Entre os
   ainda não atendidos, vem o que tem o processo mais antigo na fila. Quem tem 3 processos não espera os
   181 de outro usuário.
3. O `MNI_FILA_INTERVALO` (10 s) passa a valer para o tribunal inteiro, não para cada usuário. O ritmo
   da sincronização em segundo plano num tribunal fica limitado no total, independente do número de
   usuários.
4. Cada processo usa o acesso do próprio dono (`acesso_da_fila(usuario, ambiente)`). Sem esse acesso,
   ou com a senha recusada, os processos daquele usuário ficam na fila para a próxima consulta de avisos
   dele, e a fila segue com os outros usuários.

