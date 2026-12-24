(function () {
    'use strict';

    document.addEventListener('DOMContentLoaded', () => {
        const form = document.getElementById('form-alterar-senha');
        if (!form) return;

        const senhaNovaEl = document.getElementById('senha_nova');
        const senhaConfirmEl = document.getElementById('senha_nova_confirm');

        function setError(campo, msg) {
            campo.classList.add('error');
            const errEl = campo.closest('.form-group').querySelector('.error-msg');
            if (errEl) { errEl.textContent = msg; errEl.classList.add('visible'); }
        }

        function clearError(campo) {
            campo.classList.remove('error');
            const errEl = campo.closest('.form-group').querySelector('.error-msg');
            if (errEl) { errEl.textContent = ''; errEl.classList.remove('visible'); }
        }

        function checkMatch() {
            if (senhaNovaEl.value && senhaConfirmEl.value) {
                if (senhaNovaEl.value !== senhaConfirmEl.value) {
                    setError(senhaConfirmEl, 'As senhas não coincidem');
                } else {
                    clearError(senhaConfirmEl);
                }
            } else {
                clearError(senhaConfirmEl);
            }
        }

        senhaNovaEl.addEventListener('input', checkMatch);
        senhaConfirmEl.addEventListener('input', checkMatch);

        form.addEventListener('submit', (evt) => {
            if (senhaNovaEl.value !== senhaConfirmEl.value) {
                setError(senhaConfirmEl, 'As senhas não coincidem');
                evt.preventDefault();
                evt.stopPropagation();
                senhaConfirmEl.focus();
            }
        });
    });
}());
