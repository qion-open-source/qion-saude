(function () {
    'use strict';

    QiON.FiltroChips.init('#form-filtros-documentos', { touchedField: 'status_tocado' });
    QiON.FiltroChips.init('#form-filtros-documentos-pessoa', { touchedField: 'status_tocado' });
}());

(function () {
    'use strict';

    const form = document.getElementById('form-assinar-icp');
    if (!form) return;
    form.addEventListener('submit', function (e) {
        if (form.dataset.enviando) {
            e.preventDefault();
            return;
        }
        form.dataset.enviando = '1';
        const btn = document.getElementById('btn-assinar-icp');
        btn.disabled = true;
        btn.textContent = 'Assinando…';
        form.querySelectorAll('[data-modal-close]').forEach((el) => { el.disabled = true; });
    });
}());

QiON.DocumentosEnvioWapp = (function () {
    'use strict';

    function _preencherAgora() {
        const el = document.getElementById('wapp-agendado-para');
        if (!el) return;
        const agora = new Date();
        const pad = (n) => String(n).padStart(2, '0');
        el.value = agora.getFullYear() + '-' +
                   pad(agora.getMonth() + 1) + '-' +
                   pad(agora.getDate()) + 'T' +
                   pad(agora.getHours()) + ':' +
                   pad(agora.getMinutes());
    }

    function _enviar(docId) {
        const agendado = document.getElementById('wapp-agendado-para').value;

        const finalidadeEl = document.getElementById('wapp-finalidade');
        if (finalidadeEl && !finalidadeEl.value) {
            QiON.UI.showToast('Selecione a finalidade do envio.', 'error');
            return;
        }

        const arquivoEl = document.querySelector(
            '#modal-enviar-whatsapp input[name="arquivo_id"]:not([disabled])'
        );
        const arquivoId = arquivoEl
            ? (arquivoEl.type === 'radio'
                ? document.querySelector('#modal-enviar-whatsapp input[name="arquivo_id"]:checked')?.value
                : arquivoEl.value)
            : null;

        if (!arquivoId) {
            QiON.UI.showToast('Selecione o arquivo a ser enviado.', 'error');
            return;
        }

        const body = new URLSearchParams({
            arquivo_id: arquivoId,
            finalidade: finalidadeEl ? finalidadeEl.value : '',
            agendado_para: agendado,
        });

        const btn = document.getElementById('btn-confirmar-envio-wapp');
        if (btn) btn.disabled = true;

        fetch(`/documentos/${docId}/enviar-whatsapp`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
            body: body.toString(),
        })
        .then((r) => r.json().then((data) => ({ ok: r.ok, data })))
        .then(({ ok, data }) => {
            if (ok) {
                QiON.UI.fecharModal('modal-enviar-whatsapp');
                QiON.UI.showToast(
                    data.programada ? 'Mensagem programada com sucesso.' : 'Mensagem enviada com sucesso.',
                    'success'
                );
            } else {
                QiON.UI.showToast(data.erro || 'Erro ao programar envio.', 'error');
            }
        })
        .catch(() => QiON.UI.showToast(QiON.constants.MSG_ERRO_CONEXAO, 'error'))
        .finally(() => { if (btn) btn.disabled = false; });
    }

    document.addEventListener('click', function (e) {
        const opener = e.target.closest('[data-modal-open="modal-enviar-whatsapp"]');
        if (opener) { _preencherAgora(); return; }

        const confirmar = e.target.closest('#btn-confirmar-envio-wapp');
        if (confirmar) { _enviar(confirmar.dataset.docId); }
    });

    return { enviar: _enviar };
}());
