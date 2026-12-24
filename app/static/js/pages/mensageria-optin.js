(function () {
    'use strict';

    document.getElementById('lista-optin').addEventListener('htmx:configRequest', function (evt) {
        const p = evt.detail.parameters.page;
        if (p !== undefined) document.getElementById('pag-atual').value = p;
    });

    (function () {
        const btn = document.getElementById('btn-confirmar-revogar');
        btn.addEventListener('click', async function () {
            const pessoaId = this.dataset.pessoaId;
            const numero   = this.dataset.numero;
            const motivo   = document.getElementById('revogar-motivo').value.trim();
            const fd = new FormData();
            fd.append('pessoa_id', pessoaId);
            fd.append('numero', numero);
            if (motivo) fd.append('motivo', motivo);
            btn.disabled = true;
            try {
                const resp = await fetch('/mensageria/optin/revogar', { method: 'POST', body: fd });
                if (resp.ok) {
                    document.getElementById('revogar-motivo').value = '';
                    fecharModal('modal-revogar-optin');
                    htmx.ajax('GET', '/mensageria/optin/buscar', { source: '#lista-optin', target: '#lista-optin', swap: 'innerHTML' });
                } else {
                    QiON.UI.showToast(await QiON.UI.mensagemErro(resp, 'Erro ao revogar'), 'error');
                }
            } catch {
                QiON.UI.showToast(QiON.constants.MSG_ERRO_CONEXAO, 'error');
            } finally {
                btn.disabled = false;
            }
        });

        function confirmarRevogar(pessoaId, numero, nome) {
            if (btn.dataset.pessoaId !== pessoaId || btn.dataset.numero !== numero) {
                document.getElementById('revogar-motivo').value = '';
            }
            btn.dataset.pessoaId = pessoaId;
            btn.dataset.numero   = numero;
            document.getElementById('revogar-nome').textContent  = nome;
            abrirModal('modal-revogar-optin');
        }

        async function concederOptin(pessoaId, numero) {
            const fd = new FormData();
            fd.append('pessoa_id', pessoaId);
            fd.append('numero', numero);
            const resp = await fetch('/mensageria/optin/conceder', { method: 'POST', body: fd });
            if (resp.ok) {
                htmx.ajax('GET', '/mensageria/optin/buscar', { source: '#lista-optin', target: '#lista-optin', swap: 'innerHTML' });
            } else {
                QiON.UI.showToast(await QiON.UI.mensagemErro(resp, 'Erro ao conceder'), 'error');
            }
        }

        // Delegado (sobrevive a swaps HTMX da lista) — lê os dados via dataset em
        // vez de onclick com valores interpolados no HTML (evita XSS quando
        // nome/telefone contêm aspas, FE-01).
        document.addEventListener('click', function (e) {
            const btnRevogar = e.target.closest('[data-revogar-pessoa-id]');
            if (btnRevogar) {
                confirmarRevogar(
                    btnRevogar.dataset.revogarPessoaId,
                    btnRevogar.dataset.revogarNumero,
                    btnRevogar.dataset.revogarNome,
                );
                return;
            }
            const btnConceder = e.target.closest('[data-conceder-pessoa-id]');
            if (btnConceder) {
                concederOptin(btnConceder.dataset.concederPessoaId, btnConceder.dataset.concederNumero);
            }
        });
    }());

    QiON.FiltroChips.init('#form-filtros-optin', { touchedField: 'situacao_tocado' });
}());
