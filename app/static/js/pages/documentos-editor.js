(function () {
    'use strict';

    const QiON = window.QiON;
    const quill = QiON.EditorTexto.criar(document.getElementById('editor-quill'));
    QiON.EditorTexto.carregar(quill, document.getElementById('conteudo').value);

    document.getElementById('form-documento').addEventListener('submit', function (e) {
        const profId = document.getElementById('usuario_id_responsavel');
        if (profId && !profId.value) {
            e.preventDefault();
            e.stopImmediatePropagation();
            const errProf = document.getElementById('erro-profissional-responsavel');
            if (errProf) {
                errProf.textContent = 'Selecione o profissional responsável.';
                errProf.classList.add('visible');
                errProf.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
            }
            return;
        }
        const errProf = document.getElementById('erro-profissional-responsavel');
        if (errProf) errProf.classList.remove('visible');

        if (quill.getText().trim() === '') {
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

    document.getElementById('form-documento').addEventListener('formdata', (e) => {
        e.formData.set('conteudo', QiON.EditorTexto.html(quill));
    });

    // ── Autocomplete de modelos ───────────────────────────────────────────────
    (function () {
        const buscaInput = document.getElementById('modelo-busca');
        const sugestoes  = document.getElementById('modelo-sugestoes');
        let timer, _ctrl;

        buscaInput.addEventListener('input', function () {
            clearTimeout(timer);
            if (_ctrl) _ctrl.abort();
            const q = this.value.trim();
            if (q.length < 2) { sugestoes.innerHTML = ''; return; }
            timer = setTimeout(() => {
                _ctrl = new AbortController();
                fetch(`/documentos/modelos/buscar?q=${encodeURIComponent(q)}`, { signal: _ctrl.signal })
                    .then((r) => { if (!r.ok) return []; return r.json(); })  // noqa: J15 — busca enquanto digita, sem aviso a cada tecla
                    .then((lista) => {
                        if (!lista.length) { sugestoes.innerHTML = ''; return; }
                        sugestoes.innerHTML = '<ul class="suggestions">'
                            + lista.map((m) =>
                                `<li data-id="${m.id}" data-titulo="${escapeHtml(m.titulo)}">`
                                + (m.descricao ? `<strong>${escapeHtml(m.descricao)}</strong> — ` : '')
                                + escapeHtml(m.titulo)
                                + '</li>'
                            ).join('')
                            + '</ul>';
                        sugestoes.querySelectorAll('li').forEach((li) => {
                            li.addEventListener('mousedown', (e) => {
                                e.preventDefault();
                                document.getElementById('modelo-id-selecionado').value = li.dataset.id;
                                buscaInput.value = li.dataset.titulo;
                                sugestoes.innerHTML = '';
                            });
                        });
                    })
                    .catch((e) => { if (e.name !== QiON.constants.ERRO_ABORT) throw e; });
            }, 250);
        });

        buscaInput.addEventListener('blur', () => setTimeout(() => { sugestoes.innerHTML = ''; }, 200));
    }());

    async function carregarModelo() {
        const id = document.getElementById('modelo-id-selecionado').value;
        if (!id) return;
        const resp = await fetch(`/documentos/modelos/${id}/conteudo-interpolado`);
        if (!resp.ok) {
            QiON.UI.showToast(await QiON.UI.mensagemErro(resp, 'Não foi possível carregar o modelo.'), 'error');
            return;
        }
        const data = await resp.json();
        if (data.erro) return;
        QiON.EditorTexto.substituir(quill, data.html);
        if (data.tipos_compativeis) document.getElementById('titulo').value = data.tipos_compativeis;
        document.getElementById('tipos_compativeis').value = data.tipos_compativeis || '';
        const valorFonte = data.fonte_cabecalho || 'auto';
        const radioFonte = document.querySelector(`input[name="fonte_cabecalho"][value="${valorFonte}"]`);
        if (radioFonte) radioFonte.checked = true;
    }

    window.carregarModelo = carregarModelo;

    // ── Cadastro rápido de pessoa ─────────────────────────────────────────────
    QiON.CadastroRapidoPessoa.init();

    const formNovaPessoa = document.getElementById('form-nova-pessoa');
    if (formNovaPessoa) {
        QiON.CadastroRapidoPessoa.ligarEnvio(formNovaPessoa, {
            url: QiON.constants.URL_PESSOA_NOVA_INLINE,
            erroId: 'modal-np-erro',
            msgErro: QiON.constants.MSG_ERRO_CADASTRAR_PESSOA,
            aoSucesso(json) {
                document.getElementById('pessoa-doc-id').value = json.pessoa_id;
                document.getElementById('pessoa-busca').value = json.nome;
                document.getElementById('resp-resultados').innerHTML = '';
                fecharModal('modal-nova-pessoa');
            },
        });
    }
}());
