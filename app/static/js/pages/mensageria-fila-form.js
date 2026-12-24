(function () {
    'use strict';

    const formEl = document.getElementById('form-msg');
    if (formEl) {
        formEl.addEventListener('submit', function (e) {
            const pessoaId = document.getElementById('pessoa-id');
            const erroDiv = document.getElementById(QiON.constants.ID_ERRO_PESSOA);
            if (pessoaId && !pessoaId.value) {
                e.preventDefault();
                if (erroDiv) {
                    erroDiv.textContent = 'Selecione uma pessoa antes de enviar.';
                    erroDiv.classList.remove('hidden');
                }
                return;
            }
            if (erroDiv) erroDiv.classList.add('hidden');
        });
    }

    const resultadosEl = document.getElementById('pessoa-resultados');
    if (resultadosEl) {
        resultadosEl.addEventListener('click', function (e) {
            const item = e.target.closest('.dropdown-item');
            if (!item) return;
            e.stopImmediatePropagation();
            QiON.MensageriaFilaForm.selecionarPessoa(item);
        }, true);
    }

    const pessoaBuscaEl = document.getElementById('pessoa-busca');
    if (pessoaBuscaEl) {
        pessoaBuscaEl.addEventListener('input', function () {
            const idInput = document.getElementById('pessoa-id');
            if (idInput) idInput.value = '';
            const numInput = document.getElementById('numero_destino');
            if (numInput) numInput.value = '';
            const campoNum = document.getElementById('campo-numero-destino');
            if (campoNum) campoNum.classList.add('hidden');
            const optinDiv = document.getElementById('optin-status');
            if (optinDiv) optinDiv.innerHTML = '';
            const resultados = document.getElementById('pessoa-resultados');
            if (resultados) resultados.innerHTML = '';
        });
    }

    QiON.CadastroRapidoPessoa.init();

    const formNovaPessoa = document.getElementById('form-nova-pessoa');
    if (formNovaPessoa) {
        QiON.CadastroRapidoPessoa.ligarEnvio(formNovaPessoa, {
            url: QiON.constants.URL_PESSOA_NOVA_INLINE,
            erroId: 'modal-np-erro',
            msgErro: QiON.constants.MSG_ERRO_CADASTRAR_PESSOA,
            aoSucesso(json) {
                document.getElementById('pessoa-id').value = json.pessoa_id;
                document.getElementById('pessoa-busca').value = json.nome;
                document.getElementById('pessoa-resultados').innerHTML = '';
                const numInput = document.getElementById('numero_destino');
                if (numInput) numInput.value = json.telefone || '';
                const campoNum = document.getElementById('campo-numero-destino');
                if (campoNum) campoNum.classList.toggle('hidden', !json.telefone);
                if (json.pessoa_id) {
                    htmx.ajax('GET', QiON.constants.URL_PESSOAS + json.pessoa_id + QiON.constants.URL_OPTIN_WIDGET_SUFIXO, {
                        target: '#optin-status',
                        swap: 'innerHTML',
                    });
                }
                fecharModal('modal-nova-pessoa');
            },
        });
    }

    // Init: modo editar com agendamento pré-existente
    const cbAgendar = document.getElementById('checkbox-agendar');
    const inpAgendar = document.getElementById('agendado_para');
    if (cbAgendar && inpAgendar && inpAgendar.getAttribute('data-initial-value')) {
        cbAgendar.checked = true;
        QiON.MensageriaFilaForm.toggleAgendar();
        inpAgendar.value = inpAgendar.getAttribute('data-initial-value');
    }
}());
