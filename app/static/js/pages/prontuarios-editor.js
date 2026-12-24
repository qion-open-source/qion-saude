(function () {
    'use strict';

    const dados = JSON.parse(document.getElementById('dados-prontuarios-editor').textContent);
    const _agId = dados.agendamento_id;
    const _prId = dados.prontuario_id;

    // ── Ação do form (campo oculto acao) ─────────────────────────────────────
    // Substitui a lógica que estava inline nos atributos onclick dos botões Assinar/Salvar
    // (ver J4). viaCabecalho=true: botões do cabeçalho, que não são type="submit".
    function definirAcaoProntuario(acao, viaCabecalho) {
        document.getElementById('campo-acao').value = acao;
        if (viaCabecalho) document.getElementById('form-prontuario').requestSubmit();
    }

    let _enviandoFicha = false;
    let _textoNaoSalvo = false;

    function _botoesCabecalho(desabilitar) {
        ['btn-finalizar-header', 'btn-salvar-header', 'btn-assinar-header'].forEach((id) => {
            document.getElementById(id).disabled = desabilitar;
        });
    }

    function _mostrarErroFicha(msg) {
        const errEl = document.getElementById(QiON.constants.ID_ERRO_CONTEUDO);
        errEl.textContent = msg;
        errEl.classList.add('visible');
        errEl.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }

    // ── Inserir modelo ────────────────────────────────────────────────────────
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
                fetch('/prontuarios/modelos/buscar?q=' + encodeURIComponent(q), { signal: _ctrl.signal })
                    .then(r => { if (!r.ok) return []; return r.json(); })  // noqa: J15 — busca enquanto digita, sem aviso a cada tecla
                    .then(lista => {
                        if (!lista.length) { sugestoes.innerHTML = ''; return; }
                        sugestoes.innerHTML =
                            '<ul class="suggestions">'
                            + lista.map(m =>
                                '<li data-id="' + m.id + '">'
                                + (m.descricao ? '<strong>' + escapeHtml(m.descricao) + '</strong> — ' : '')
                                + escapeHtml(m.titulo)
                                + '</li>'
                            ).join('')
                            + '</ul>';
                        sugestoes.querySelectorAll('li').forEach(li => {
                            li.addEventListener('mousedown', async function (e) {
                                e.preventDefault();
                                buscaInput.value = '';
                                sugestoes.innerHTML = '';
                                const resp = await fetch('/prontuarios/modelos/' + this.dataset.id + '/conteudo');
                                if (!resp.ok) {
                                    const padrao = 'Não foi possível carregar o modelo da ficha.';
                                    QiON.UI.showToast(await QiON.UI.mensagemErro(resp, padrao), 'error');
                                    return;
                                }
                                const data = await resp.json();
                                if (!data.html) return;
                                QiON.EditorTexto.acrescentar(quill, data.html, 'user');
                            });
                        });
                    })
                    .catch(e => { if (e.name !== QiON.constants.ERRO_ABORT) throw e; });
            }, 250);
        });

        buscaInput.addEventListener('blur', () => setTimeout(() => { sugestoes.innerHTML = ''; }, 200));
    })();

    // ── Editor Quill ──────────────────────────────────────────────────────────
    const quill = QiON.EditorTexto.criar(document.getElementById('editor-quill'));
    QiON.EditorTexto.carregar(quill, document.getElementById('conteudo').value, 'silent');
    quill.on('text-change', function (delta, antigo, origem) {
        if (origem === 'user') _textoNaoSalvo = true;
    });
    window.addEventListener('beforeunload', function (e) {
        if (_enviandoFicha || !_textoNaoSalvo) return;
        e.preventDefault();
        e.returnValue = '';
    });

    document.getElementById('form-prontuario').addEventListener('submit', function (e) {
        if (quill.getText().trim() === '') {
            e.preventDefault();
            e.stopImmediatePropagation();
            const errEl = document.getElementById(QiON.constants.ID_ERRO_CONTEUDO);
            errEl.textContent = 'O conteúdo da ficha é obrigatório.';
            errEl.classList.add('visible');
            errEl.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
            return;
        }
        document.getElementById(QiON.constants.ID_ERRO_CONTEUDO).classList.remove('visible');
    }, true);

    document.getElementById('form-prontuario').addEventListener('formdata', (e) => {
        e.formData.set('conteudo', QiON.EditorTexto.html(quill));
    });

    // Falha com o motivo do servidor; erro de rede cai no texto padrão de quem chamou.
    async function _falhaDoServidor(resp, padrao) {
        const falha = new Error(await QiON.UI.mensagemErro(resp, padrao));
        falha.doServidor = true;
        return falha;
    }

    function _motivo(erro, padrao) {
        return erro && erro.doServidor ? erro.message : padrao;
    }

    // ── Salvar e assinar: gravam pelo fetch; o erro fica na tela com o texto ──
    function _salvarFicha(acao) {
        const form = document.getElementById('form-prontuario');
        const fd = new FormData(form);
        fd.set('acao', acao);
        fd.set('conteudo', QiON.EditorTexto.html(quill));
        return fetch(form.action, { method: 'POST', body: fd, redirect: 'follow' }).then(async (resp) => {
            if (!resp.ok) throw await _falhaDoServidor(resp, 'Não foi possível salvar a ficha.');
            return resp.url;
        });
    }

    document.getElementById('form-prontuario').addEventListener('submit', function (e) {
        e.preventDefault();
        if (_enviandoFicha) return;
        _enviandoFicha = true;
        _botoesCabecalho(true);
        const acao = document.getElementById('campo-acao').value;
        const padrao = acao === 'assinar'
            ? 'Não foi possível salvar e assinar a ficha. Tente de novo.'
            : 'Não foi possível salvar a ficha. Tente de novo.';
        _salvarFicha(acao)
            .then((url) => { window.location.href = url; })
            .catch((erro) => {
                _enviandoFicha = false;
                _botoesCabecalho(false);
                _mostrarErroFicha(_motivo(erro, padrao));
            });
    });

    // ── Finalizar Atendimento ─────────────────────────────────────────────────
    function _concluirAtendimento() {
        return fetch(QiON.constants.URL_ATENDIMENTO + '/' + _agId + QiON.constants.URL_STATUS_SUFIXO, {
            method: 'POST',
            headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
            body: 'status=concluido',
        }).then(async (resp) => {
            if (!resp.ok) throw await _falhaDoServidor(resp, QiON.constants.MSG_ERRO_FINALIZAR_ATENDIMENTO);
            _enviandoFicha = true;
            window.location.href = resp.headers.get('HX-Redirect') || resp.url;
        });
    }

    function abrirFinalizarAtendimento() {
        abrirModal(_textoNaoSalvo ? 'modal-finalizar-pendente' : 'modal-finalizar');
    }

    function _salvarEFinalizar(acao) {
        fecharModal('modal-finalizar-pendente');
        if (quill.getText().trim() === '') {
            _mostrarErroFicha('O conteúdo da ficha é obrigatório.');
            return;
        }
        _enviandoFicha = true;
        _botoesCabecalho(true);
        _salvarFicha(acao)
            .then((urlFicha) => _concluirAtendimento().catch(() => { window.location.href = urlFicha; }))
            .catch((erro) => {
                _enviandoFicha = false;
                _botoesCabecalho(false);
                _mostrarErroFicha(_motivo(erro, 'Não foi possível salvar a ficha.') + ' O atendimento não foi finalizado.');
            });
    }

    document.getElementById('btn-confirmar-finalizar').addEventListener('click', function () {
        fecharModal('modal-finalizar');
        _concluirAtendimento().catch((erro) => {
            QiON.UI.showToast(_motivo(erro, QiON.constants.MSG_ERRO_CONEXAO), 'error');
        });
    });
    document.getElementById('btn-finalizar-salvar-assinar').addEventListener('click', function () {
        _salvarEFinalizar('assinar');
    });
    document.getElementById('btn-finalizar-salvar').addEventListener('click', function () {
        _salvarEFinalizar('salvar');
    });

    window.definirAcaoProntuario = definirAcaoProntuario;
    window.abrirFinalizarAtendimento = abrirFinalizarAtendimento;
})();
