(function () {
    'use strict';

    // Idempotente: a lista de templates é recarregada via HTMX.
    if (document._templatesExclusaoHandlerReady) return;
    document._templatesExclusaoHandlerReady = true;

    document.addEventListener('click', function (e) {
        const opener = e.target.closest('[data-action="open-excluir-template"]');
        if (opener) {
            const modal = document.getElementById('modal-excluir-template');
            if (modal) {
                modal.dataset.excluirUrl = opener.dataset.excluirUrl;
                modal.dataset.alvo = opener.dataset.alvo;
                const nomeEl = document.getElementById('excluir-template-nome');
                if (nomeEl) nomeEl.textContent = opener.dataset.nome || '';
                abrirModal('modal-excluir-template');
            }
            return;
        }
        const confirmar = e.target.closest('[data-action="confirmar-excluir-template"]');
        if (confirmar) {
            const modal = document.getElementById('modal-excluir-template');
            if (!modal) return;
            fecharModal('modal-excluir-template');
            htmx.ajax('POST', modal.dataset.excluirUrl, { target: modal.dataset.alvo, swap: 'innerHTML' });
        }
    });
}());
