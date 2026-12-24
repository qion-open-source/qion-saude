(function () {
    'use strict';

    const QiON = window.QiON || (window.QiON = {});

    // ── Validação de CPF ──────────────────────────────────────────────────────

    function validarCPF(cpf) {
        const limpo = cpf.replace(/\D/g, '');
        if (limpo.length !== 11 || /^(\d)\1+$/.test(limpo)) return false;
        let soma = 0;
        for (let i = 0; i < 9; i++) soma += parseInt(limpo[i]) * (10 - i);
        let resto = (soma * 10) % 11;
        if (resto === 10 || resto === 11) resto = 0;
        if (resto !== parseInt(limpo[9])) return false;
        soma = 0;
        for (let i = 0; i < 10; i++) soma += parseInt(limpo[i]) * (11 - i);
        resto = (soma * 10) % 11;
        if (resto === 10 || resto === 11) resto = 0;
        return resto === parseInt(limpo[10]);
    }

    // ── Helpers de erro de campo ──────────────────────────────────────────────

    // O campo de senha fica dentro de .campo-senha; a .error-msg é irmã desse invólucro.
    function _grupoDoCampo(campo) {
        const pai = campo.parentElement;
        return pai.classList.contains('campo-senha') ? pai.parentElement : pai;
    }

    function _setError(campo, msg) {
        campo.classList.add('error');
        const errEl = _grupoDoCampo(campo).querySelector('.error-msg');
        if (errEl) {
            errEl.textContent = msg;
            errEl.classList.add('visible');
        }
    }

    function _clearError(campo) {
        campo.classList.remove('error');
        const errEl = _grupoDoCampo(campo).querySelector('.error-msg');
        if (errEl) {
            errEl.textContent = '';
            errEl.classList.remove('visible');
        }
    }

    // Campo sem .error-msg (primeiro acesso e convite): o aviso vai no elemento de id dado, logo depois do campo.
    function mostrarErroCampo(id, msg) {
        const el = document.getElementById(id);
        const inp = el.previousElementSibling;
        el.textContent = msg;
        el.style.display = msg ? 'block' : 'none';
        inp.classList.toggle('error', !!msg);
    }

    // ── Máscaras de digitação (CPF / telefone) ──────────────────────────────
    // Reformatam o valor enquanto o usuário digita. `if (!campo) return;` cobre
    // páginas onde o campo pode não existir (ex.: aceitar_convite.html sem convite
    // válido), dispensando guarda no chamador.

    function mascaraCPF(campo) {
        if (!campo) return;
        campo.addEventListener('input', function () {
            const d = campo.value.replace(/\D/g, '').slice(0, 11);
            if (d.length > 9)      campo.value = d.slice(0, 3) + '.' + d.slice(3, 6) + '.' + d.slice(6, 9) + '-' + d.slice(9);
            else if (d.length > 6) campo.value = d.slice(0, 3) + '.' + d.slice(3, 6) + '.' + d.slice(6);
            else if (d.length > 3) campo.value = d.slice(0, 3) + '.' + d.slice(3);
            else                   campo.value = d;
        });
    }

    // Número começando com "+" (outro país) fica sem a máscara brasileira: só "+" e até 15 dígitos (E.164).
    function mascaraTelefone(campo) {
        if (!campo) return;
        campo.addEventListener('input', function () {
            if (campo.value.trim().startsWith('+')) {
                campo.value = '+' + campo.value.replace(/\D/g, '').slice(0, 15);
                return;
            }
            const d = campo.value.replace(/\D/g, '').slice(0, 11);
            if (d.length > 10)     campo.value = '(' + d.slice(0, 2) + ') ' + d.slice(2, 7) + '-' + d.slice(7);
            else if (d.length > 6) campo.value = '(' + d.slice(0, 2) + ') ' + d.slice(2, 6) + '-' + d.slice(6);
            else if (d.length > 2) campo.value = '(' + d.slice(0, 2) + ') ' + d.slice(2);
            else if (d.length > 0) campo.value = '(' + d;
            else                   campo.value = d;
        });
    }

    const MSG_TELEFONE_INVALIDO = 'Telefone inválido — informe DDD + número (de outro país: + e o código do país)';

    function telefoneValido(valor) {
        const limpo = valor.replace(/\D/g, '');
        if (valor.trim().startsWith('+')) return limpo.length >= 8 && limpo.length <= 15;
        return limpo.length >= 10 && limpo.length <= 13;
    }

    // ── validateForm ──────────────────────────────────────────────────────────

    function validateForm(formEl) {
        let valido = true;

        formEl.querySelectorAll('.error-msg').forEach((el) => {
            el.classList.remove('visible');
            el.textContent = '';
        });
        formEl.querySelectorAll('.error').forEach((el) => el.classList.remove('error'));

        formEl.querySelectorAll('[required]').forEach((campo) => {
            if (!campo.value.trim()) {
                _setError(campo, 'Campo obrigatório');
                valido = false;
            }
        });

        formEl.querySelectorAll('[data-validate="cpf"]').forEach((campo) => {
            if (campo.value && !validarCPF(campo.value)) {
                _setError(campo, 'CPF inválido');
                valido = false;
            }
        });

        formEl.querySelectorAll('[data-validate="email"]').forEach((campo) => {
            if (campo.value && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(campo.value)) {
                _setError(campo, 'E-mail inválido');
                valido = false;
            }
        });

        formEl.querySelectorAll('[data-validate="telefone"]').forEach((campo) => {
            if (campo.value && !telefoneValido(campo.value)) {
                _setError(campo, MSG_TELEFONE_INVALIDO);
                valido = false;
            }
        });

        return valido;
    }

    // ── Handlers de blur por tipo de campo ───────────────────────────────────

    document.addEventListener('DOMContentLoaded', () => {
        document.querySelectorAll('[data-validate="cpf"]').forEach((campo) => {
            campo.addEventListener('blur', () => {
                _clearError(campo);
                if (campo.value && !validarCPF(campo.value)) _setError(campo, 'CPF inválido');
            });
        });

        document.querySelectorAll('[data-validate="telefone"]').forEach((campo) => {
            campo.addEventListener('blur', () => {
                _clearError(campo);
                if (campo.value && !telefoneValido(campo.value)) _setError(campo, MSG_TELEFONE_INVALIDO);
            });
        });

        document.querySelectorAll('[data-validate="email"]').forEach((campo) => {
            campo.addEventListener('blur', () => {
                _clearError(campo);
                if (campo.value && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(campo.value)) {
                    _setError(campo, 'E-mail inválido');
                }
            });
        });
    });

    // ── Submit handler global ─────────────────────────────────────────────────

    document.addEventListener('submit', (evt) => {
        const form = evt.target;
        if (form.dataset.validate === 'false') return;
        if (!validateForm(form)) {
            evt.preventDefault();
            evt.stopPropagation();
        }
    });

    // ── Namespace público ─────────────────────────────────────────────────────

    QiON.Validation = {
        validateForm, validarCPF, mascaraCPF, mascaraTelefone, telefoneValido, mostrarErroCampo, MSG_TELEFONE_INVALIDO,
    };

    // Alias global — chamadas diretas em templates
    window.validateForm = validateForm;
}());
