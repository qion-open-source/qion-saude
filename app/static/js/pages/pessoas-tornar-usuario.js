(function () {
    'use strict';

    const form = document.getElementById('form-tornar-usuario');
    if (!form) return;

    form.addEventListener('submit', function (e) {
        e.preventDefault();
        const pessoaId = form.dataset.pessoaId;
        const btn = form.querySelector('button[type="submit"]');
        if (btn) btn.disabled = true;

        fetch(`/pessoas/${pessoaId}/tornar-usuario`, {
            method: 'POST',
            body: new FormData(form),
        })
        .then((r) => r.json().then((data) => ({ ok: r.ok, data })))
        .then(({ ok, data }) => {
            if (ok) {
                QiON.UI.fecharModal('modal-tornar-usuario');
                abrirModalCredenciais(data.mensagem);
            } else {
                QiON.UI.showToast(data.erro || 'Erro ao criar usuário.', 'error');
            }
        })
        .catch(() => QiON.UI.showToast(QiON.constants.MSG_ERRO_CONEXAO, 'error'))
        .finally(() => { if (btn) btn.disabled = false; });
    });
}());
