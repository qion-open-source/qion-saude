(function () {
    'use strict';

    // Idempotente — o partial é recarregado via HTMX e pode ser re-inserido.
    if (document._pacAnexosHandlerReady) return;
    document._pacAnexosHandlerReady = true;

    document.addEventListener('click', function (e) {
        const opener = e.target.closest('[data-action="open-remover-anexo-pac"]');
        if (opener) {
            const modal = document.getElementById('modal-remover-anexo-pac');
            if (modal) {
                modal.dataset.removeUrl = opener.dataset.removeUrl;
                const nomeEl = document.getElementById('remover-anexo-pac-nome');
                if (nomeEl) nomeEl.textContent = opener.dataset.nome || '';
                abrirModal('modal-remover-anexo-pac');
            }
            return;
        }
        const confirmar = e.target.closest('[data-action="confirmar-remover-anexo-pac"]');
        if (confirmar) {
            const modal = document.getElementById('modal-remover-anexo-pac');
            if (!modal) return;
            const url = modal.dataset.removeUrl;
            fecharModal('modal-remover-anexo-pac');
            htmx.ajax('DELETE', url, { target: '#anexos-paciente-container', swap: 'innerHTML' });
        }
    });
}());
