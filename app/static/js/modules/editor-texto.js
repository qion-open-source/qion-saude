(function () {
    'use strict';

    const QiON = window.QiON || (window.QiON = {});

    const _FONTES = ['arial', 'times', 'courier'];
    const _ALINHAMENTOS = ['left', 'center', 'right', 'justify'];
    // Sem as janelas de propriedades da tabela e da célula (cor, borda, fundo): a tabela sai igual na tela e no PDF.
    const _TABELA = { language: 'pt_BR', menus: ['column', 'row', 'merge', 'wrap', 'delete'], toolbarTable: true };
    const _CLASSES_DA_TABELA = [
        'ql-table-better', 'ql-table-block', 'table-th-block', 'table-list', 'ql-table-header', 'ql-cell-focused',
        'ql-cell-selected',
    ];

    const _BARRA = [
        [
            {
                formato: 'font', titulo: 'Fonte',
                opcoes: [['', 'Padrão'], ['arial', 'Arial'], ['times', 'Times'], ['courier', 'Courier']],
            },
            {
                formato: 'size', titulo: 'Tamanho',
                opcoes: [['small', 'Pequeno'], ['', 'Normal'], ['large', 'Grande'], ['huge', 'Muito grande']],
            },
            {
                formato: 'header', titulo: 'Formato',
                opcoes: [['', 'Parágrafo'], ['1', 'Título 1'], ['2', 'Título 2'], ['3', 'Título 3']],
            },
        ],
        [
            { formato: 'bold', titulo: 'Negrito' },
            { formato: 'italic', titulo: 'Itálico' },
            { formato: 'underline', titulo: 'Sublinhado' },
            { formato: 'strike', titulo: 'Tachado' },
            { formato: 'script', valor: 'super', titulo: 'Sobrescrito' },
            { formato: 'script', valor: 'sub', titulo: 'Subscrito' },
            { formato: 'color', titulo: 'Cor do texto', opcoes: [] },
        ],
        [
            { formato: 'list', valor: 'ordered', titulo: 'Lista numerada' },
            { formato: 'list', valor: 'bullet', titulo: 'Lista com marcadores' },
            { formato: 'indent', valor: '-1', titulo: 'Diminuir recuo' },
            { formato: 'indent', valor: '+1', titulo: 'Aumentar recuo' },
        ],
        [
            { formato: 'align', valor: 'left', titulo: 'Alinhar à esquerda' },
            { formato: 'align', valor: 'center', titulo: 'Centralizar' },
            { formato: 'align', valor: 'right', titulo: 'Alinhar à direita' },
            { formato: 'align', valor: 'justify', titulo: 'Justificar' },
        ],
        [
            { formato: 'image', titulo: 'Inserir imagem' },
            { formato: 'table-better', titulo: 'Inserir tabela' },
            { formato: 'clean', titulo: 'Limpar formatação' },
        ],
    ];

    let _registrado = false;

    function _registrar() {
        if (_registrado) return;
        const Fonte = Quill.import('attributors/class/font');
        Fonte.whitelist = _FONTES;
        Quill.register(Fonte, true);
        const Alinhamento = Quill.import('attributors/class/align');
        Alinhamento.whitelist = _ALINHAMENTOS;
        Quill.register(Alinhamento, true);
        const icones = Quill.import('ui/icons');
        icones.align.left = icones.align[''];
        Quill.register('modules/resize', window.QuillResizeModule, true);
        Quill.register('modules/table-better', window.QuillTableBetter, true);
        _registrado = true;
    }

    const _IMAGEM_TEXTOS = {
        altTip: 'Arraste para mudar o tamanho',
        floatLeft: 'Esquerda',
        floatRight: 'Direita',
        center: 'Centro',
        restore: 'Original',
        inputTip: 'Largura em %',
        toolbarLabel: 'Ferramentas da imagem',
        handlerLabel: 'Mudar o tamanho. Use as setas; 0 volta ao tamanho original; Esc fecha.',
    };

    // Mesmo texto dos botões de alinhamento do módulo (data-styles, sem espaços).
    const _ESTILO_ALINHAMENTO = { left: 'float:left', center: 'display:block;margin:auto;', right: 'float:right;' };

    // Largura em % do texto e sem altura fixa: a imagem fica com a mesma proporção na tela e no PDF.
    function _larguraEmPorcento(quill, img) {
        const blot = Quill.find(img);
        if (!blot) return;
        let largura = img.style.width;
        if (largura === 'auto') largura = '';
        if (largura && !largura.endsWith('%')) {
            const estilo = getComputedStyle(quill.root);
            const total = quill.root.clientWidth - parseFloat(estilo.paddingLeft) - parseFloat(estilo.paddingRight);
            if (!total || !img.width) return;
            largura = `${Math.max(5, Math.min(100, Math.round((img.width / total) * 100)))}%`;
        }
        quill.formatText(quill.getIndex(blot), 1, { width: largura || false, height: false }, 'user');
    }

    // Imagem à esquerda ou à direita fica no começo do parágrafo: no PDF (WeasyPrint), a imagem que flutua no
    // meio de uma linha cobre o texto dessa linha.
    function _imagensNoComecoDoParagrafo(quill) {
        const Delta = Quill.import('delta');
        let moveu = false;
        quill.root.querySelectorAll('img').forEach((img) => {
            if (!img.isConnected || (img.style.float !== 'left' && img.style.float !== 'right')) return;
            const blot = Quill.find(img);
            if (!blot) return;
            const indice = quill.getIndex(blot);
            const deslocamento = quill.getLine(indice)[1];
            if (!quill.getText(indice - deslocamento, deslocamento)) return;
            const imagem = quill.getContents(indice, 1);
            const tirar = new Delta().retain(indice).delete(1);
            quill.updateContents(tirar.compose(new Delta().retain(indice - deslocamento).concat(imagem)), 'user');
            moveu = true;
        });
        if (moveu) document.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }));
    }

    function _opcoesImagem(obterQuill) {
        return {
            locale: _IMAGEM_TEXTOS,
            embedTags: ['img'],
            constraints: { lockAspectRatio: true },
            toolbar: { attributesTool: false, sizePresets: [100, 50, 25] },
            onResizeEnd: (img) => _larguraEmPorcento(obterQuill(), img),
            onSelect: (img) => {
                // O módulo só desfaz o alinhamento que ele mesmo pôs; a imagem reaberta ou movida traz o gravado.
                const centro = img.style.display === 'block' && img.style.margin === 'auto';
                const lado = img.style.float || (centro ? 'center' : '');
                if (lado && !img._styles_align) img._styles_align = _ESTILO_ALINHAMENTO[lado];
                const seletor = '#editor-resizer [data-type="align"][data-styles=""]';
                const botao = obterQuill().container.querySelector(seletor);
                if (botao) botao.textContent = 'Sem alinhamento';
            },
        };
    }

    function _controle(item) {
        let el;
        if (item.opcoes) {
            el = document.createElement('select');
            item.opcoes.forEach(([valor, rotulo]) => {
                const op = document.createElement('option');
                if (valor) op.value = valor; else op.selected = true;
                op.textContent = rotulo;
                el.appendChild(op);
            });
        } else {
            el = document.createElement('button');
            el.type = 'button';
            if (item.valor) el.value = item.valor;
        }
        el.className = `ql-${item.formato}`;
        el.title = item.titulo;
        el.setAttribute('aria-label', item.titulo);
        return el;
    }

    function _montarBarra() {
        const barra = document.createElement('div');
        _BARRA.forEach((grupo) => {
            const span = document.createElement('span');
            span.className = 'ql-formats';
            grupo.forEach((item) => span.appendChild(_controle(item)));
            barra.appendChild(span);
        });
        return barra;
    }

    function _rotularSeletores(barra) {
        barra.querySelectorAll('.ql-picker').forEach((seletor) => {
            const rotulo = seletor.querySelector('.ql-picker-label');
            if (rotulo) rotulo.setAttribute('aria-label', seletor.title);
        });
    }

    function criar(editorEl) {
        _registrar();
        const barra = _montarBarra();
        editorEl.parentNode.insertBefore(barra, editorEl);
        const quill = new Quill(editorEl, {
            theme: 'snow',
            modules: {
                toolbar: { container: barra },
                // O Quill 2 põe a imagem solta ou colada como data:; o envio é do QiON.EditorImagem.
                uploader: { handler: () => {} },
                resize: _opcoesImagem(() => quill),
                table: false,
                'table-better': _TABELA,
                keyboard: { bindings: window.QuillTableBetter.keyboardBindings },
            },
        });
        _rotularSeletores(barra);
        quill.on('text-change', (_mudanca, _antes, origem) => {
            if (origem === 'user') _imagensNoComecoDoParagrafo(quill);
        });
        QiON.EditorImagem.anexar(quill, editorEl);
        return quill;
    }

    function converter(quill, html) {
        return quill.clipboard.convert({ html: html || '' });
    }

    // O conteúdo entra por updateContents: com tabela, o setContents do Quill perde as células.
    function substituir(quill, valor, origem) {
        const novo = converter(quill, valor);
        quill.deleteText(0, quill.getLength(), origem);
        quill.updateContents(novo, origem);
        quill.deleteText(quill.getLength() - 1, 1, origem);
    }

    function acrescentar(quill, valor, origem) {
        if (!quill.getText().trim()) {
            substituir(quill, valor, origem);
            return;
        }
        const Delta = Quill.import('delta');
        const separador = new Delta().retain(quill.getLength()).insert('\n');
        quill.updateContents(separador.concat(converter(quill, valor)), origem);
    }

    function carregar(quill, valor, origem) {
        if (valor.trimStart().startsWith('<')) {
            substituir(quill, valor, origem);
        } else if (valor) {
            quill.setText(valor, origem);
        }
    }

    // O Quill 2 grava lista como <ol><li data-list class="ql-indent-N">; tela, PDF e limpeza pedem <ul>/<ol> aninhados.
    function _aninharListas(raiz) {
        raiz.querySelectorAll('ol').forEach((plana) => {
            const fora = document.createDocumentFragment();
            const pilha = [];
            Array.from(plana.children).forEach((li) => {
                const recuo = li.className.match(/\bql-indent-(\d+)\b/);
                const nivel = recuo ? Number(recuo[1]) : 0;
                const tag = li.getAttribute('data-list') === 'ordered' ? 'ol' : 'ul';
                if (recuo) li.classList.remove(recuo[0]);
                if (!li.classList.length) li.removeAttribute('class');
                li.removeAttribute('data-list');
                pilha.length = Math.min(pilha.length, nivel + 1);
                if (pilha.length === nivel + 1 && pilha[nivel].localName !== tag) pilha.pop();
                while (pilha.length < nivel + 1) {
                    const lista = document.createElement(tag);
                    const mae = pilha[pilha.length - 1];
                    if (!mae) fora.appendChild(lista);
                    else (mae.lastElementChild || mae.appendChild(document.createElement('li'))).appendChild(lista);
                    pilha.push(lista);
                }
                pilha[nivel].appendChild(li);
            });
            plana.replaceWith(fora);
        });
    }

    // O módulo de tabela marca células, linhas e listas para o próprio uso; ao reabrir, ele refaz as marcas.
    function _limparTabelas(raiz) {
        raiz.querySelectorAll('temporary').forEach((el) => el.remove());
        raiz.querySelectorAll('table, table *').forEach((el) => {
            el.classList.remove(..._CLASSES_DA_TABELA);
            if (!el.classList.length) el.removeAttribute('class');
            ['data-row', 'data-cell', 'data-class'].forEach((nome) => el.removeAttribute(nome));
        });
        // O PDF (WeasyPrint) não lê width e height da célula: a medida vai para o style.
        raiz.querySelectorAll('td, th').forEach((celula) => {
            ['width', 'height'].forEach((medida) => {
                const valor = celula.getAttribute(medida);
                if (valor === null) return;
                if (!celula.style[medida]) celula.style[medida] = /^\d+(\.\d+)?$/.test(valor) ? `${valor}px` : valor;
                celula.removeAttribute(medida);
            });
        });
    }

    // Largura da tabela em % do texto, até 100%: no PDF (WeasyPrint) a tabela mais larga passa da margem.
    function _larguraDasTabelas(quill, copia) {
        const estilo = getComputedStyle(quill.root);
        const total = quill.root.clientWidth - parseFloat(estilo.paddingLeft) - parseFloat(estilo.paddingRight);
        const vivas = quill.root.querySelectorAll('table');
        copia.querySelectorAll('table').forEach((tabela, i) => {
            const largura = tabela.style.width;
            if (!largura) return;
            const viva = vivas[i];
            const pct = largura.endsWith('%') ? parseFloat(largura) : viva && total && (viva.offsetWidth / total) * 100;
            if (!pct || pct <= 0) return;
            if (largura.endsWith('%') && pct <= 100) return;
            tabela.style.width = `${Math.round(Math.min(100, pct) * 100) / 100}%`;
        });
    }

    // Não usa getSemanticHTML: no Quill 2.0.3 ele troca todo espaço por &nbsp; e tira a classe do item de lista.
    function html(quill) {
        const copia = quill.root.cloneNode(true);
        copia.querySelectorAll('.ql-ui, .ql-cursor').forEach((el) => el.remove());
        _larguraDasTabelas(quill, copia);
        _aninharListas(copia);
        _limparTabelas(copia);
        return copia.innerHTML;
    }

    QiON.EditorTexto = { criar, carregar, substituir, acrescentar, html };
}());
