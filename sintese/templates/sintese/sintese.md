{% autoescape off %}# Síntese do processo {{ processo.numero_formatado }}

{% if processo.classe %}- Classe: {{ processo.classe }}
{% endif %}{% if processo.orgao_julgador %}- Órgão julgador: {{ processo.orgao_julgador }}
{% endif %}- Perspectiva: {{ perspectiva }}
- Considera os documentos até o evento {{ ultimo_evento }}; {{ analisados }} de {{ total }} documento(s) analisado(s).

Texto gerado com o auxílio de um modelo de IA, a partir das peças ingeridas. Confira nas peças citadas antes de usar.

## Situação atual
{% if situacao_processo %}
Situação do processo, pelos movimentos do tribunal: **{{ situacao_processo }}**.
{% endif %}{% for grupo in situacao %}
### {{ grupo.titulo }}

{% for item in grupo.itens %}- **{{ item.situacao }}**: {{ item.descricao }}{% if item.envolvido %} ({{ item.envolvido }}){% endif %}{% if item.prazo_dias %}, prazo de {{ item.prazo_dias }} dias{% endif %} {{ item.citacoes }}
{% endfor %}{% empty %}
Nenhum pedido, determinação, medida, obrigação ou questão registrado.
{% endfor %}{% if decisoes %}
### Decisões

{% for d in decisoes %}- Evento {{ d.numero }} ({{ d.descricao }}): **{{ d.situacao }}**{{ d.por }} [doc:{{ d.id }}]
{% endfor %}{% endif %}
## Histórico por fase
{% for f in fases %}
### {{ f.ordem }}. {{ f.nome }}

{{ f.narrativa }}
{% endfor %}{% if alertas %}
## Alertas

{% for a in alertas %}- ({{ a.get_nivel_display|lower }}) {{ a.mensagem }}
{% endfor %}{% endif %}{% endautoescape %}
