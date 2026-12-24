(function () {
    'use strict';

    // Mantém #pag-atual sincronizado com a página de qualquer request em #lista-fila.
    document.getElementById('lista-fila').addEventListener('htmx:configRequest', function (evt) {
        const p = evt.detail.parameters.page;
        if (p !== undefined) document.getElementById('pag-atual').value = p;
    });

    (function () {
        const btn = document.getElementById('btn-confirmar-cancelar-msg');
        btn.addEventListener('click', async function () {
            const id = this.dataset.msgId;
            fecharModal('modal-cancelar-msg');
            const resp = await fetch(`/mensageria/fila/${id}/cancelar`, { method: 'POST' });
            if (resp.ok) {
                htmx.ajax('GET', '/mensageria/fila/buscar', {
                    source: '#lista-fila',
                    target: '#lista-fila',
                    swap: 'innerHTML',
                });
            } else {
                QiON.UI.showToast(await QiON.UI.mensagemErro(resp, 'Erro ao cancelar mensagem'), 'error');
            }
        });
        window.confirmarCancelarMsg = function (id) {
            btn.dataset.msgId = id;
            abrirModal('modal-cancelar-msg');
        };
    }());

    QiON.FiltroChips.init('#form-filtros', { touchedField: 'status_tocado' });
}());
