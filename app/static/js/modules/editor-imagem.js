(function () {
    'use strict';

    const QiON = window.QiON || (window.QiON = {});

    const _PLACEHOLDER = 'Enviando imagem…';

    function _somenteImagens(lista) {
        return Array.from(lista || []).filter((f) => f.type.startsWith('image/'));
    }

    // Item 24.148: o limite é o do servidor (data-imagem-max-bytes no editor); a imagem maior nem é enviada.
    function _passaDoLimite(file, max) {
        return `"${file.name}" tem ${QiON.Format.fmtMbParaCima(file.size)} e passa do limite de `
            + `${QiON.Format.fmtMbParaBaixo(max)}. Escolha uma imagem menor. Nada foi enviado.`;
    }

    function enviarImagem(quill, contexto, file) {
        const max = Number(quill.container.dataset.imagemMaxBytes) || 0;
        if (max && file.size > max) {
            if (QiON.UI) QiON.UI.showToast(_passaDoLimite(file, max), 'error');
            return;
        }
        const range = quill.getSelection(true) || { index: quill.getLength() };
        const idx = range.index;
        quill.insertText(idx, _PLACEHOLDER, 'user');
        const fd = new FormData();
        fd.append('arquivo', file);
        fetch(`/api/editor/imagens/${contexto}`, { method: 'POST', body: fd })
            .then((resp) => {
                if (resp.status === 413) throw new Error('grande-demais');
                if (!resp.ok) throw new Error('upload-falhou');
                return resp.json();
            })
            .then((data) => {
                quill.deleteText(idx, _PLACEHOLDER.length, 'silent');
                quill.insertEmbed(idx, 'image', data.url, 'user');
                quill.setSelection(idx + 1, 0, 'silent');
            })
            .catch((erro) => {
                quill.deleteText(idx, _PLACEHOLDER.length, 'silent');
                const texto = erro.message === 'grande-demais'
                    ? 'A imagem passa do tamanho que o servidor aceita. Escolha uma imagem menor.'
                    : 'Falha ao enviar imagem.';
                if (QiON.UI) QiON.UI.showToast(texto, 'error');
            });
    }

    function _initToolbar(quill, contexto) {
        const toolbar = quill.getModule('toolbar');
        if (!toolbar) return;
        toolbar.addHandler('image', () => {
            const input = document.createElement('input');
            input.type = 'file';
            input.accept = 'image/*';
            input.addEventListener('change', () => {
                const file = input.files[0];
                if (file) enviarImagem(quill, contexto, file);
            });
            input.click();
        });
    }

    // Captura o `paste` num ancestral de quill.root, na fase de captura, para
    // rodar antes do listener nativo do Quill (mesmo alvo → ordem de registro,
    // não de fase, decide quem roda primeiro) e descartar a inserção Base64.
    function _initPaste(quill, contexto) {
        const container = quill.root.parentElement;
        container.addEventListener('paste', (e) => {
            const arquivos = _somenteImagens(e.clipboardData && e.clipboardData.files);
            if (!arquivos.length) return;
            e.preventDefault();
            e.stopPropagation();
            arquivos.forEach((file) => enviarImagem(quill, contexto, file));
        }, true);
    }

    function _initDrop(quill, contexto) {
        quill.root.addEventListener('drop', (e) => {
            const arquivos = _somenteImagens(e.dataTransfer && e.dataTransfer.files);
            if (!arquivos.length) return;
            e.preventDefault();
            e.stopPropagation();
            arquivos.forEach((file) => enviarImagem(quill, contexto, file));
        });
    }

    function _indicePeloPonto(quill, x, y) {
        let nativo = null;
        if (document.caretRangeFromPoint) {
            nativo = document.caretRangeFromPoint(x, y);
        } else if (document.caretPositionFromPoint) {
            const pos = document.caretPositionFromPoint(x, y);
            if (pos) {
                nativo = document.createRange();
                nativo.setStart(pos.offsetNode, pos.offset);
            }
        }
        const normalizado = nativo && quill.selection.normalizeNative(nativo);
        return normalizado ? quill.selection.normalizedToRange(normalizado).index : null;
    }

    // O Quill 2 bloqueia o arrastar dentro do texto (dragstart com preventDefault); para imagem, o QiON
    // libera o arrastar e faz a mudança de lugar pelo próprio Quill, numa única alteração (desfaz com Ctrl+Z).
    function _initArrastar(quill) {
        const container = quill.root.parentElement;
        let origem = null;
        container.addEventListener('dragstart', (e) => {
            const img = e.target;
            if (!(img instanceof HTMLImageElement) || !quill.root.contains(img) || !quill.isEnabled()) return;
            const blot = Quill.find(img);
            if (!blot) return;
            e.stopPropagation();
            origem = quill.getIndex(blot);
            e.dataTransfer.effectAllowed = 'move';
        }, true);
        container.addEventListener('dragend', () => { origem = null; }, true);
        container.addEventListener('drop', (e) => {
            if (origem === null) return;
            e.preventDefault();
            e.stopPropagation();
            const de = origem;
            origem = null;
            const destino = _indicePeloPonto(quill, e.clientX, e.clientY);
            if (destino === null || destino === de || destino === de + 1) return;
            const Delta = Quill.import('delta');
            const alvo = destino > de ? destino - 1 : destino;
            const tirar = new Delta().retain(de).delete(1);
            const colocar = new Delta().retain(alvo).concat(quill.getContents(de, 1));
            quill.updateContents(tirar.compose(colocar), 'user');
            quill.setSelection(alvo + 1, 0, 'silent');
        }, true);
    }

    function anexar(quill, container) {
        _initArrastar(quill);
        const contexto = container && container.dataset.contextoImagem;
        if (!contexto) return;
        _initToolbar(quill, contexto);
        _initPaste(quill, contexto);
        _initDrop(quill, contexto);
    }

    QiON.EditorImagem = { anexar, enviarImagem };
}());
