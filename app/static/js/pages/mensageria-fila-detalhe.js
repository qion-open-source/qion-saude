(function () {
    'use strict';

    const dados = JSON.parse(document.getElementById('dados-mensageria-fila-detalhe').textContent);
    document.getElementById('btn-confirmar-cancelar-msg').addEventListener('click', async function () {
        fecharModal('modal-cancelar-msg');
        const resp = await fetch('/mensageria/fila/' + dados.msg_id + '/cancelar', { method: 'POST' });
        if (resp.ok) {
            window.location.href = dados.voltar_url;
        } else {
            const data = await resp.json().catch(() => ({}));
            QiON.UI.showToast(data.erro || 'Erro ao cancelar mensagem', 'error');
        }
    });
})();
