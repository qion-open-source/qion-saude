(function () {
    'use strict';

    const dados = JSON.parse(document.getElementById('dados-prontuarios-lista-agendamento').textContent);
    const _agId = dados.agendamento_id;

    if (dados.em_atendimento) {
        (function () {
            const btnFinalizar = document.getElementById('btn-confirmar-finalizar');
            btnFinalizar.addEventListener('click', function () {
                fecharModal('modal-finalizar');
                finalizarAtendimento(_agId);
            });

            let _prontuarioParaRemover = null;
            window.confirmarRemover = function (prontuarioId) {
                _prontuarioParaRemover = prontuarioId;
                abrirModal('modal-remover');
            };
            document.getElementById('btn-confirmar-remover').addEventListener('click', function () {
                fecharModal('modal-remover');
                if (!_prontuarioParaRemover) return;
                fetch('/prontuarios/' + _prontuarioParaRemover + QiON.constants.URL_REMOVER_SUFIXO, {
                    method: 'POST',
                    redirect: 'follow',
                }).then(async resp => {
                    if (!resp.ok) {
                        const data = await resp.json().catch(() => ({}));
                        QiON.UI.showToast(data.erro || 'Não foi possível remover a ficha', 'error');
                        return;
                    }
                    window.location.href = resp.url;
                }).catch(() => {
                    QiON.UI.showToast('Sem conexão com o servidor', 'error');
                });
            });

            let _prontuarioParaReabrir = null;
            window.confirmarReabrir = function (prontuarioId) {
                _prontuarioParaReabrir = prontuarioId;
                abrirModal('modal-reabrir-prontuario');
            };
            document.getElementById('btn-confirmar-reabrir-prontuario').addEventListener('click', function () {
                fecharModal('modal-reabrir-prontuario');
                if (!_prontuarioParaReabrir) return;
                fetch('/prontuarios/' + _prontuarioParaReabrir + QiON.constants.URL_REABRIR_SUFIXO, {
                    method: 'POST',
                    redirect: 'follow',
                }).then(async resp => {
                    if (!resp.ok) {
                        const data = await resp.json().catch(() => ({}));
                        QiON.UI.showToast(data.erro || 'Não foi possível reabrir a ficha', 'error');
                        return;
                    }
                    window.location.href = resp.url;
                }).catch(() => {
                    QiON.UI.showToast('Sem conexão com o servidor', 'error');
                });
            });
        })();
    }
})();
