(function () {
    'use strict';

    const QiON = window.QiON;
    const quill = QiON.EditorTexto.criar(document.getElementById('editor-quill'));
    QiON.EditorTexto.carregar(quill, document.getElementById('conteudo').value);
    document.getElementById('form-modelo').addEventListener('formdata', (e) => {
        e.formData.set('conteudo', QiON.EditorTexto.html(quill));
    });
}());
