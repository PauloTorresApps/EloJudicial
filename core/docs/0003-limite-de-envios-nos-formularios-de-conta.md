# 0003. Limite de envios nos formulários de conta, no nginx

- **Status:** Aceita
- **Data:** 2026-12-09
- **Origem:** auditoria de segurança (item 1, limite de requisições)

## Contexto
O login, o cadastro, o reenvio da confirmação, a recuperação de senha e o login do admin aceitavam
envios sem limite: dava para testar milhares de senhas por minuto numa conta e usar os formulários que
mandam e-mail para disparar mensagens em massa a terceiros pelo servidor do EloJudicial.

## Decisão
1. **O limite fica no nginx** (`limit_req`), que já é a única entrada e vê o IP real de quem acessa
   (PROXY protocol). Sem dependência nova, e o contador é um só para os processos do gunicorn.
2. **10 envios (POST) por minuto por IP**, com folga de 5 seguidos; acima disso, `429` sem chegar ao
   Django. Abrir as páginas (GET) não conta.
3. **Rotas cobertas:** `/contas/login/`, `/contas/cadastro/` (e `cadastro/reenviar/`),
   `/contas/senha/recuperar/` e `/admin/login/`.

## Consequências
- Um usuário que erra a senha algumas vezes não encontra o limite; um robô, sim.
- O limite é por IP: um ataque distribuído (muitos IPs contra a mesma conta) passa por ele. Ele é
  medido pelo alerta de pico da [0002](0002-registro-de-logins-recusados-e-alertas.md); o bloqueio por
  conta, se necessário, será outra decisão.
- Vários usuários atrás do mesmo IP (por exemplo, a rede de um órgão) dividem o limite; se isso
  incomodar, aumentar a taxa ou a folga.
