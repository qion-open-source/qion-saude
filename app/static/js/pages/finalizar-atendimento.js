(function () {
    'use strict';

    // Botão "Finalizar Atendimento" das telas da ficha: em erro mostra o motivo e não sai da tela.
    async function finalizarAtendimento(agId) {
        let resp;
        try {
            resp = await fetch(QiON.constants.URL_ATENDIMENTO + '/' + agId + QiON.constants.URL_STATUS_SUFIXO, {
                method: 'POST',
                headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
                body: 'status=concluido',
            });
        } catch {
            QiON.UI.showToast(QiON.constants.MSG_ERRO_CONEXAO, 'error');
            return false;
        }
        if (!resp.ok) {
            QiON.UI.showToast(await QiON.UI.mensagemErro(resp, QiON.constants.MSG_ERRO_FINALIZAR_ATENDIMENTO), 'error');
            return false;
        }
        const destino = resp.headers.get('HX-Redirect');
        if (destino) window.location.href = destino;
        else window.location.reload();
        return true;
    }

    window.finalizarAtendimento = finalizarAtendimento;
}());
