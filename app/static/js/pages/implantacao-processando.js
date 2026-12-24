(function () {
    'use strict';

    // A validação leva minutos e só responde no fim: sem aviso a tela parece travada e o 2º clique valida de novo.
    function marcarProcessando(evt) {
        const form = evt.target;
        if (!form.matches('form[data-processando]') || evt.defaultPrevented) return;
        if (form.dataset.enviando === '1') {
            evt.preventDefault();
            return;
        }
        form.dataset.enviando = '1';
        form.querySelectorAll('button[type="submit"]').forEach((botao) => {
            botao.dataset.rotulo = botao.textContent;
            botao.textContent = 'Processando…';
            botao.disabled = true;
        });
        const aviso = form.querySelector('[data-processando-aviso]');
        if (aviso) aviso.textContent = form.dataset.processando;
    }

    // Voltar pelo navegador reaproveita a página em memória com o botão ainda travado.
    function liberarAoVoltar(evt) {
        if (!evt.persisted) return;
        document.querySelectorAll('form[data-processando]').forEach((form) => {
            delete form.dataset.enviando;
            form.querySelectorAll('button[type="submit"]').forEach((botao) => {
                botao.textContent = botao.dataset.rotulo || botao.textContent;
                botao.disabled = false;
            });
            const aviso = form.querySelector('[data-processando-aviso]');
            if (aviso) aviso.textContent = '';
        });
    }

    document.addEventListener('submit', marcarProcessando);
    window.addEventListener('pageshow', liberarAoVoltar);
}());
