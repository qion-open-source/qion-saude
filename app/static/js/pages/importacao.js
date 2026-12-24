(function () {
    'use strict';

    const container = document.getElementById('import-container');
    const dropzone  = document.getElementById('dropzone');
    const fileInput = document.getElementById('arquivo-input');
    if (!dropzone) return;

    const QiON = window.QiON || (window.QiON = {});

    const urlAnalisar  = dropzone.dataset.urlAnalisar;
    const urlConfirmar = dropzone.dataset.urlConfirmar;
    let arquivoAtual = null;
    const MSG_FALHA_CONEXAO = 'Falha de conexão. Verifique sua internet e tente novamente.';

    function mostrarSpinner(msg) {
        container.innerHTML =
            '<div class="card"><div class="importar-loading">'
            + '<div class="spinner"></div><p>' + msg + '</p></div></div>';
    }

    function mostrarErro(mensagem) {
        container.innerHTML = '';
        const card = document.createElement('div');
        card.className = 'card';
        const alerta = document.createElement('div');
        alerta.className = 'alert alert-error';
        alerta.textContent = mensagem;
        const acoes = document.createElement('div');
        acoes.className = 'form-actions';
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'btn btn-primary';
        btn.textContent = 'Tentar novamente';
        btn.addEventListener('click', cancelarImportacao);
        acoes.appendChild(btn);
        card.appendChild(alerta);
        card.appendChild(acoes);
        container.appendChild(card);
    }

    async function analisarArquivo(file) {
        arquivoAtual = file;
        mostrarSpinner('Analisando arquivo…');
        try {
            const fd = new FormData();
            fd.append('arquivo', file);
            const resp = await fetch(urlAnalisar, { method: 'POST', body: fd });
            if (!resp.ok || resp.redirected) {
                mostrarErro(await QiON.UI.mensagemErro(resp, 'Não foi possível analisar o arquivo.'));
                return;
            }
            container.innerHTML = await resp.text();
        } catch (e) {
            mostrarErro(MSG_FALHA_CONEXAO);
        }
    }

    async function confirmarImportacao() {
        if (!arquivoAtual) return;
        mostrarSpinner('Importando…');
        try {
            const fd = new FormData();
            fd.append('arquivo', arquivoAtual);
            const resp = await fetch(urlConfirmar, { method: 'POST', body: fd });
            if (!resp.ok || resp.redirected) {
                mostrarErro(await QiON.UI.mensagemErro(resp, 'Não foi possível importar o arquivo.'));
                return;
            }
            container.innerHTML = await resp.text();
        } catch (e) {
            mostrarErro(MSG_FALHA_CONEXAO);
        }
    }

    function cancelarImportacao() {
        location.reload();
    }

    QiON.Importacao = { confirmar: confirmarImportacao, cancelar: cancelarImportacao };
    window.confirmarImportacao = confirmarImportacao;
    window.cancelarImportacao = cancelarImportacao;

    dropzone.addEventListener('dragover', (e) => { e.preventDefault(); dropzone.classList.add('drag-over'); });
    dropzone.addEventListener('dragleave', () => { dropzone.classList.remove('drag-over'); });
    dropzone.addEventListener('drop', (e) => {
        e.preventDefault();
        dropzone.classList.remove('drag-over');
        const file = e.dataTransfer.files[0];
        if (file) analisarArquivo(file);
    });
    dropzone.addEventListener('click', (e) => {
        if (e.target !== fileInput) fileInput.click();
    });
    fileInput.addEventListener('change', () => {
        if (fileInput.files[0]) analisarArquivo(fileInput.files[0]);
    });
}());
