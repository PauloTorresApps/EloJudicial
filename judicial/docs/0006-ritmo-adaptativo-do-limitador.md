# 0006. Ritmo adaptativo do limitador

- **Status:** Aceita (implementada em 2026-12-02: `judicial/limitador.py`, `judicial/http.py`).
- **Data:** 2026-12-02
- **Origem:** comparação com a abordagem de "gateway" para o tribunal (ver a
  [0005](0005-tela-nao-espera-o-tribunal.md)). O responsável pelo projeto informou que o TJTO bloqueia as
  requisições abusivas **por IP**.

## Contexto

O limitador faz uma requisição por vez por tribunal, com `MNI_INTERVALO` (2 s) entre elas. O intervalo é
fixo: timeouts, falhas de conexão e respostas HTTP 429/503 não mudavam o ritmo.

Como o bloqueio é por IP, o orçamento de requisições é um só para todos os usuários. Ele também é dividido
com tudo o que sai pelo mesmo IP público e que o limitador não vê: outras instalações do EloJudicial (dev,
homologação) e outros sistemas na mesma saída de rede. O único jeito de perceber que o tribunal está no
limite é a reação dele.

## Decisão

1. **Sinais de sobrecarga** (`judicial/http.py`): timeout, falha de conexão (inclusive conexão recusada ou
   reiniciada) e HTTP 429, 502, 503 e 504. O SOAP Fault, que vem com HTTP 500 e corpo, conta como resposta
   normal.
2. **A cada sinal, o intervalo do tribunal dobra** (mínimo de 4 s), até `MNI_INTERVALO_MAXIMO` (120 s). Se o
   tribunal mandar `Retry-After` (em segundos), ele é respeitado, até 1 h.
3. **Volta gradual:** a cada 5 respostas normais seguidas, o intervalo cai 25%, até voltar a `MNI_INTERVALO`.
   Um novo sinal zera a contagem.
4. **Estado no Redis** (`mni:ritmo:{tribunal}`), válido entre o web e o worker, por tribunal (a mesma chave
   da vez: os hosts do mesmo tribunal contam juntos). Sem requisições ao tribunal por 6 h, o ritmo volta ao
   normal.
5. **A tela não fica presa.** Se a próxima requisição só puder sair depois do limite de espera de quem pede
   (a tela espera até 20 s), a vez é devolvida na hora com `TribunalOcupado`. Com o ritmo reduzido, a
   mensagem diz que o tribunal deu sinais de sobrecarga. O segundo plano (fila, captura, verificação da
   0005) espera.
6. `MNI_RITMO_ADAPTATIVO` (variável de ambiente, ligado por padrão) desliga o mecanismo. Nos testes ele vem
   desligado, como o `MNI_INTERVALO`, e os testes do limitador o ligam.

## Consequências

- Diante de lentidão ou erro do tribunal, o EloJudicial desacelera sozinho em vez de insistir no mesmo
  ritmo, o que reduz o risco de bloqueio do IP.
- Uma queda do tribunal (falhas de conexão seguidas) também desacelera as consultas por um tempo depois
  que ele volta. É o comportamento desejado.
- A latência não é usada como sinal: um `consultarProcesso` grande demora legitimamente.
- Os ajustes aparecem no log `judicial.mni` ("intervalo entre requisições de X s para Y s").
- Continua em aberto confirmar com a infraestrutura se o IP público de saída da produção é exclusivo do
  EloJudicial.
