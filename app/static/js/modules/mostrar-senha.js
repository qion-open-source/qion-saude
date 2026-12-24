(function () {
    'use strict';

    function alternar(botao, mostrar) {
        const campo = document.getElementById(botao.dataset.mostrarSenha);
        if (!campo) return;
        campo.type = mostrar ? 'text' : 'password';
        botao.setAttribute('aria-pressed', mostrar ? 'true' : 'false');
        botao.setAttribute('aria-label', mostrar ? 'Ocultar senha' : 'Mostrar senha');
        botao.textContent = mostrar ? 'Ocultar' : 'Mostrar';
    }

    document.addEventListener('click', (evt) => {
        const botao = evt.target.closest('[data-mostrar-senha]');
        if (!botao) return;
        alternar(botao, botao.getAttribute('aria-pressed') !== 'true');
    });

    // A senha volta a ficar escondida antes do envio, para o navegador não tratá-la como texto comum.
    document.addEventListener('submit', (evt) => {
        if (evt.defaultPrevented) return;
        evt.target.querySelectorAll('[data-mostrar-senha][aria-pressed="true"]').forEach((botao) => {
            alternar(botao, false);
        });
    });
}());
