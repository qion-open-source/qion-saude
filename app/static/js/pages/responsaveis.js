(function () {
    'use strict';

    // Idempotente — o partial é carregado via HTMX e pode ser re-inserido.
    if (document._respHandlerReady) return;
    document._respHandlerReady = true;

    document.addEventListener('click', function (e) {
        const opener = e.target.closest('[data-action="open-remover-resp"]');
        if (opener) {
            const modal = document.getElementById('modal-remover-resp');
            if (modal) {
                modal.dataset.removeUrl = opener.dataset.removeUrl;
                abrirModal('modal-remover-resp');
            }
            return;
        }
        const confirmar = e.target.closest('[data-action="confirmar-remover-resp"]');
        if (confirmar) {
            const modal = document.getElementById('modal-remover-resp');
            if (!modal) return;
            const url = modal.dataset.removeUrl;
            fecharModal('modal-remover-resp');
            htmx.ajax('DELETE', url, { target: '#responsaveis-lista', swap: 'innerHTML' });
        }
    });
}());
