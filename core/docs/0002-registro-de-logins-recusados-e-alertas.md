# 0002. Registro de logins recusados e alerta por e-mail

- **Status:** Aceita
- **Data:** 2026-12-08
- **Origem:** auditoria de segurança (item 10, registros que denunciam ataque)

## Contexto
Um login recusado não deixava rastro, e nenhum erro chegava a alguém: uma tentativa de adivinhar senhas
ou uma sequência de erros 500 passava em silêncio, e só seria notada por reclamação de usuário.

## Decisão
1. **Cada login recusado vai para o log** (`core/seguranca.py`, sinal `user_login_failed`), em WARNING no
   logger `core.seguranca`, com o identificador digitado (até 150 caracteres) e o IP real (`X-Real-IP`,
   definido pelo nginx). A senha nunca: o Django a retira das credenciais antes do sinal.
2. **Pico de recusas vira alerta**: um contador no cache (Redis, comum aos processos do gunicorn) soma as
   recusas de todo o sistema numa janela de 10 minutos; na 30ª, um ERROR, uma vez por janela.
3. **ERROR vai por e-mail aos ADMINS** (`ELOJUDICIAL_ADMINS` no `.env`): o alerta de pico, os erros 500
   (`django.request`) e as requisições suspeitas (`django.security`, por exemplo falha de CSRF ou Host
   inválido). Sem ADMINS, ficam só no console.

## Consequências
- O identificador digitado no login (usuário ou e-mail) aparece no log, junto do IP: é o mínimo para
  investigar, e é dado pessoal. Os logs do servidor precisam do mesmo cuidado que o banco.
- O contador é do sistema todo, não por conta: mede o ataque, não o bloqueia. O bloqueio por IP fica no
  nginx (limite de requisições), e o bloqueio por conta, se vier, será outra decisão.
- O alerta depende do envio de e-mail (`EMAIL_HOST`); sem ele, o e-mail sai no console.
