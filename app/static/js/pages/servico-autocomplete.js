(function () {
    'use strict';

    function formatarValorBr(v) {
        return v.toFixed(2).replace('.', ',');
    }

    document.body.addEventListener('htmx:afterSwap', (evt) => {
        if (evt.detail.target.id !== 'modal-servico-corpo') return;
        const busca = document.getElementById('sv-novo-busca');
        if (!busca) return;
        const hidId = document.getElementById('sv-novo-id');
        const valorInput = document.getElementById('sv-novo-valor');
        const sugs  = document.getElementById('sv-novo-sugestoes');
        const form  = document.getElementById('form-sv-novo');
        let timer, _ctrl;

        busca.focus();

        busca.addEventListener('input', function () {
            clearTimeout(timer);
            if (_ctrl) _ctrl.abort();
            hidId.value = '';
            busca.setCustomValidity('');
            const q = this.value.trim();
            if (q.length < 2) { sugs.innerHTML = ''; return; }
            timer = setTimeout(() => {
                _ctrl = new AbortController();
                fetch(`/atendimento/servicos/buscar-todos?q=${encodeURIComponent(q)}`, { signal: _ctrl.signal })
                    .then((r) => { if (!r.ok) return []; return r.json(); })  // noqa: J15 — busca enquanto digita, sem aviso a cada tecla
                    .then((lista) => {
                        if (!lista.length) { sugs.innerHTML = ''; return; }
                        sugs.innerHTML = '<ul class="suggestions">'
                            + lista.map((s) =>
                                `<li data-id="${s.id}" data-label="${escapeHtml(s.codigo + ' — ' + s.descricao)}" data-valor="${s.valor_unitario}">`
                                + `<span class="fw-semibold text-muted">${escapeHtml(s.codigo)}</span>`
                                + ` — ${escapeHtml(s.descricao)}</li>`
                            ).join('')
                            + '</ul>';
                        sugs.querySelectorAll('li').forEach((li) => {
                            li.addEventListener('mousedown', (e) => {
                                e.preventDefault();
                                hidId.value = li.dataset.id;
                                busca.value = li.dataset.label;
                                busca.setCustomValidity('');
                                sugs.innerHTML = '';
                                const valorCatalogo = parseFloat(li.dataset.valor);
                                if (form.dataset.particular === '1' && valorCatalogo > 0 && valorInput) {
                                    valorInput.value = formatarValorBr(valorCatalogo);
                                }
                            });
                        });
                    })
                    .catch((e) => { if (e.name !== QiON.constants.ERRO_ABORT) throw e; });
            }, 250);
        });

        busca.addEventListener('blur', () => setTimeout(() => { sugs.innerHTML = ''; }, 200));

        form.addEventListener('submit', (e) => {
            if (!hidId.value) {
                e.preventDefault();
                busca.setCustomValidity('Selecione um serviço da lista de sugestões');
                busca.reportValidity();
            }
        });
    });
}());
