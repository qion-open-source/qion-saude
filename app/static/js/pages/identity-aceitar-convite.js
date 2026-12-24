(function () {
    'use strict';

    const cpf = document.getElementById('cpf');
    if (!cpf) return;
    QiON.Validation.mascaraCPF(cpf);
    cpf.addEventListener('blur', function() {
        QiON.Validation.mostrarErroCampo('cpf-err', cpf.value && !QiON.Validation.validarCPF(cpf.value) ? 'CPF inválido' : '');
    });

    const tel = document.getElementById('telefone');
    QiON.Validation.mascaraTelefone(tel);
    tel.addEventListener('blur', function() {
        const invalido = tel.value && !QiON.Validation.telefoneValido(tel.value);
        QiON.Validation.mostrarErroCampo('tel-err', invalido ? QiON.Validation.MSG_TELEFONE_INVALIDO : '');
    });
})();
