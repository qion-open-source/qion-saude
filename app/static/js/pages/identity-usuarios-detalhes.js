(function () {
    'use strict';

    document.addEventListener('click', function (e) {
        if (!e.target.closest('#btn-confirmar-codigo-verificacao')) return;
        const actions = document.querySelector('#modal-confirmar-codigo-verificacao .modal-actions');
        const usuarioId = actions ? actions.dataset.usuarioId : null;
        if (!usuarioId) return;
        const btn = e.target.closest('#btn-confirmar-codigo-verificacao');
        btn.disabled = true;

        fetch(`/identity/usuarios/${usuarioId}/enviar-codigo-verificacao`, { method: 'POST' })
            .then((r) => r.json().then((data) => ({ ok: r.ok, data })))
            .then(({ ok, data }) => {
                if (ok) {
                    QiON.UI.fecharModal('modal-confirmar-codigo-verificacao');
                    QiON.UI.showToast(data.mensagem || 'Código de verificação enviado.', 'success');
                } else {
                    QiON.UI.showToast(data.erro || 'Erro ao enviar código de verificação.', 'error');
                }
            })
            .catch(() => QiON.UI.showToast(QiON.constants.MSG_ERRO_CONEXAO, 'error'))
            .finally(() => { btn.disabled = false; });
    });
}());
