(function () {
    'use strict';

    function copiarMensagemConvite(btn) {
        const texto = btn.dataset.mensagemConvite || '';
        navigator.clipboard.writeText(texto).then(() => {
            showToast('Mensagem de convite copiada!', 'success');
        }).catch(() => {
            showToast(QiON.constants.MSG_ERRO_COPIAR, 'error');
        });
    }

    function enviarConviteWhatsapp(btn) {
        const conviteId = btn.dataset.conviteId;
        btn.disabled = true;
        fetch(`/identity/usuarios/convites/${conviteId}/enviar-whatsapp`, { method: 'POST' })
            .then(async (r) => {
                if (!r.ok || r.redirected) {
                    QiON.UI.showToast(await QiON.UI.mensagemErro(r, 'Não foi possível enviar o convite.'), 'error');
                    return;
                }
                QiON.UI.showToast('Convite enfileirado para envio via WhatsApp.', 'success');
            })
            .catch(() => {
                QiON.UI.showToast(QiON.constants.MSG_ERRO_REDE, 'error');
            })
            .finally(() => { btn.disabled = false; });
    }

    window.copiarMensagemConvite = copiarMensagemConvite;
    window.enviarConviteWhatsapp = enviarConviteWhatsapp;
}());
