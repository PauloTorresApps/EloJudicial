// Estado das etapas da síntese (templates/sintese/_etapas.html; sintese/docs/0009). Fica no x-data da seção, fora do
// trecho que o htmx troca a cada 3 s: as etapas que o usuário abriu ou fechou e a rolagem de cada lista sobrevivem
// à troca. Sem rolagem do usuário, a lista acompanha a peça em processamento.
function etapasDaSintese() {
    return {
        abertas: {},
        rolagem: {},

        aberta(chave, padrao) {
            return this.abertas[chave] ?? padrao;
        },

        alternar(chave, detalhes) {
            this.abertas[chave] = !detalhes.open;  // o clique ainda não trocou o open
        },

        restaurar(chave, lista) {
            this.$nextTick(() => {
                if (this.rolagem[chave] !== undefined) {
                    lista.scrollTop = this.rolagem[chave];
                    return;
                }
                const atual = lista.querySelector('.elo-etapa-item--processando');
                if (atual) lista.scrollTop = atual.offsetTop - 8;
            });
        },

        // Rolagem feita pelo usuário (roda, toque, teclado): daí em diante a lista não segue mais a peça.
        guardar(chave, lista) {
            this.rolagem[chave] = lista.scrollTop;
        },

        atualizar(chave, lista) {
            if (this.rolagem[chave] !== undefined) this.rolagem[chave] = lista.scrollTop;
        },
    };
}
