(function () {
    'use strict';

    const QiON = window.QiON || (window.QiON = {});

    const _formularios = [];

    function _config(formEl) {
        return _formularios.find((f) => formEl.matches(f.selector));
    }

    function _atualizarOpacidades(grupo) {
        grupo.querySelectorAll('input[type="checkbox"]').forEach((c) => {
            const span = c.closest('label').querySelector('span');
            if (span) span.style.opacity = c.checked ? '1' : '.35';
        });
    }

    function init(formSelector, options) {
        if (_formularios.some((f) => f.selector === formSelector)) return;
        _formularios.push({
            selector: formSelector,
            touchedField: options && options.touchedField,
        });
    }

    function limpar(formSelector) {
        const formEl = document.querySelector(formSelector);
        if (!formEl) return;
        formEl.querySelectorAll('.chips-section input[type="checkbox"]').forEach((cb) => { cb.checked = false; });
        formEl.querySelectorAll('.chips-section span.status-badge').forEach((s) => { s.style.opacity = '1'; });
        const config = _config(formEl);
        if (config && config.touchedField) {
            const hidden = formEl.querySelector(`input[name="${config.touchedField}"]`);
            if (hidden) hidden.value = '0';
        }
        // Dispara a rebusca via htmx.ajax (não htmx.trigger): evitamos despachar um
        // evento 'change' real, que seria recapturado pelo próprio listener abaixo e
        // reabriria a lógica de "primeiro clique" sobre um estado que acabamos de zerar.
        const primeiroChip = formEl.querySelector('.chips-section input[type="checkbox"]');
        const url = primeiroChip && primeiroChip.getAttribute('hx-get');
        const target = primeiroChip && primeiroChip.getAttribute('hx-target');
        if (primeiroChip && url && target && window.htmx) {
            htmx.ajax('GET', url, { source: primeiroChip, target, values: { page: 1 } });
        }
    }

    // Fase de captura (não bubble): roda antes do listener hx-trigger="change" que o
    // HTMX anexa diretamente no checkbox, para corrigir os demais checkboxes do grupo
    // ANTES do HTMX ler o form via hx-include e disparar a requisição.
    // Delegado no document (em vez de por-checkbox) para sobreviver a swaps HTMX que
    // substituem o <form> inteiro (ex.: troca de aba no perfil clínico).
    document.addEventListener('change', (e) => {
        const cb = e.target.closest('.chips-section input[type="checkbox"]');
        if (!cb) return;
        const formEl = cb.closest('form');
        if (!formEl) return;
        const config = _config(formEl);
        if (!config) return;

        const grupo = cb.closest('.chips-section');
        const hidden = config.touchedField ? formEl.querySelector(`input[name="${config.touchedField}"]`) : null;
        const jaTocado = hidden ? hidden.value === '1' : false;

        if (!jaTocado) {
            // Primeira interação: até aqui todos os badges estavam implicitamente
            // ativos (nenhum checkbox marcado = "sem filtro" = mostra tudo). O clique
            // deve desativar SÓ este badge — os demais precisam virar seleção explícita
            // (marcados) para continuar incluídos no filtro por status IN (...).
            grupo.querySelectorAll('input[type="checkbox"]').forEach((outro) => {
                outro.checked = (outro !== cb);
            });
        }
        // Cliques seguintes (grupo já tocado): o toggle nativo do checkbox já reflete
        // a intenção do usuário (marcado = incluído, desmarcado = excluído).

        _atualizarOpacidades(grupo);
        if (hidden) hidden.value = '1';
    }, true);

    QiON.FiltroChips = { init, limpar };
}());
