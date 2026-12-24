(function () {
    'use strict';

    function abrirModalCredenciais(texto) {
        const el = document.getElementById('credenciais-texto');
        if (el) el.textContent = texto;
        QiON.UI.abrirModal('modal-credenciais');
    }

    function copiarCredenciais() {
        const el = document.getElementById('credenciais-texto');
        const texto = el ? el.textContent : '';
        navigator.clipboard.writeText(texto).then(() => {
            QiON.UI.showToast('Credenciais copiadas!', 'success');
        }).catch(() => {
            QiON.UI.showToast(QiON.constants.MSG_ERRO_COPIAR, 'error');
        });
    }

    document.addEventListener('click', function (e) {
        if (e.target.closest('#btn-copiar-credenciais')) copiarCredenciais();
    });

    window.abrirModalCredenciais = abrirModalCredenciais;
    window.copiarCredenciais = copiarCredenciais;
}());
