# 0001. Configuração que falha fechada: sem chave nem depuração de reserva

- **Status:** Aceita
- **Data:** 2026-12-08
- **Origem:** auditoria de segurança (item 2, segredos no código, e item 8, erros detalhados)

## Contexto
O `config/settings.py` tinha valores de reserva para quando faltasse configuração: uma `SECRET_KEY`
escrita no código e `DEBUG` ligado. Um servidor que subisse sem o `.env` (ou com a variável com o nome
errado) funcionaria normalmente, mas com uma chave que qualquer pessoa com acesso ao repositório conhece
(e que assina links de ativação, mensagens e cookies) e mostrando, em cada erro, caminhos, código e
configurações. Nada avisava do problema.

## Decisão
1. **Sem `DJANGO_DEBUG`, a depuração fica desligada.** Quem quer os erros detalhados liga no `.env`.
2. **Sem `DJANGO_SECRET_KEY`, o sistema não sobe** (`ImproperlyConfigured`), salvo com `DEBUG` ligado
   ou nos testes, que usam uma chave descartável sem valor fora da máquina.
3. **Em produção (`ELOJUDICIAL_PRODUCAO=True`), o sistema recusa subir** com `DEBUG` ligado ou com uma
   chave de exemplo (começada por `django-insecure` ou `troque`, o texto do `.env.example`).
4. **Sem as senhas dos serviços, o `docker compose` não sobe** (`compose.yaml`): `POSTGRES_PASSWORD`,
   `REDIS_PASSWORD` e `REDIS_FILA_PASSWORD` usam `${VAR:?mensagem}`, sem a senha fixa de reserva. O nome do
   banco e do usuário continuam com padrão, porque não são segredos.

## Consequências
- Erro de configuração aparece na subida, com a mensagem do que falta, e não em produção, em silêncio.
- O desenvolvimento não muda: o `.env` de desenvolvimento já define a chave e `DJANGO_DEBUG=True`.
- O build da imagem continua passando a própria chave ao `collectstatic` (`Dockerfile`).
- A chave antiga continua no histórico do Git: é inútil desde que nenhum ambiente a use, e a nova
  chave de cada ambiente vem só do `.env`.
