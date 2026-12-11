{% autoescape off %}# Síntese do processo {{ processo.numero_formatado }}

{% if processo.classe %}- Classe: {{ processo.classe }}
{% endif %}{% if processo.orgao_julgador %}- Órgão julgador: {{ processo.orgao_julgador }}
{% endif %}- Perspectiva: {{ perspectiva }}
- Considera os documentos até o evento {{ ultimo_evento }}; {{ analisados }} de {{ total }} documento(s) analisado(s).

{% if sem_ia_desde == 1 %}Linha do tempo montada sem IA, a partir dos eventos e documentos do processo: as peças não foram lidas, e a situação atual traz só o que os movimentos do tribunal mostram. Confira nas peças citadas antes de usar.
{% else %}Texto gerado com o auxílio de um modelo de IA, a partir das peças ingeridas. Confira nas peças citadas antes de usar.
{% if sem_ia_desde %}
A redação pela IA falhou na fase {{ sem_ia_desde }}: dali em diante, só a linha do tempo, montada sem IA, e a situação atual traz só o que os movimentos do tribunal mostram.
{% endif %}{% endif %}
## Situação atual
{% if situacao_processo %}
Situação do processo, pelos movimentos do tribunal: **{{ situacao_processo }}**.
{% endif %}{% for grupo in situacao %}
### {{ grupo.titulo }}

{% for item in grupo.itens %}- **{{ item.situacao }}**: {{ item.descricao }}{% if item.envolvido %} ({{ item.envolvido }}){% endif %}{% if item.prazo_dias %}, prazo de {{ item.prazo_dias }} dias{% endif %} {{ item.citacoes }}
{% endfor %}{% empty %}{% if sem_ia_desde %}
Sem a leitura das peças pela IA, os pedidos, determinações, medidas, obrigações e questões não são listados.
{% else %}
Nenhum pedido, determinação, medida, obrigação ou questão registrado.
{% endif %}{% endfor %}{% if decisoes %}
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
