(function () {
    'use strict';

    const dados = JSON.parse(document.getElementById('dados-prontuarios-finalizar').textContent);
    const _agId = dados.agendamento_id;
    document.getElementById('btn-confirmar-finalizar').addEventListener('click', function () {
        fecharModal('modal-finalizar');
        const finalizado = finalizarAtendimento(_agId);
        if (dados.reabrir_se_falhar) finalizado.then((ok) => { if (!ok) abrirModal('modal-finalizar'); });
    });
})();
