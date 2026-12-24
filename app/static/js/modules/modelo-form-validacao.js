(function () {
    'use strict';

    const QiON = window.QiON || (window.QiON = {});

    // Bloqueia o submit de #form-modelo se o editor Quill (#editor-quill) estiver
    // vazio. Compartilhado entre o formulário de modelo de Documentos e o de
    // Prontuários — mesma tela, mesmo campo, mesma regra nos dois módulos.
    function init() {
        const formEl = document.getElementById('form-modelo');
        if (!formEl) return;
        formEl.addEventListener('submit', function (e) {
            const qlEditor = document.querySelector('#editor-quill .ql-editor');
            if (!qlEditor || !qlEditor.textContent.trim()) {
                e.preventDefault();
                e.stopImmediatePropagation();
                const errEl = document.getElementById(QiON.constants.ID_ERRO_CONTEUDO);
                if (errEl) {
                    errEl.textContent = QiON.constants.MSG_CONTEUDO_OBRIGATORIO;
                    errEl.classList.add('visible');
                    errEl.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
                }
                return;
            }
            const errEl = document.getElementById(QiON.constants.ID_ERRO_CONTEUDO);
            if (errEl) errEl.classList.remove('visible');
        }, true);
    }

    QiON.ModeloFormValidacao = { init };
}());
