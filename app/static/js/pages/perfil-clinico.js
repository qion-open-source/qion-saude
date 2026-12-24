(function () {
    'use strict';

    document.addEventListener('click', (e) => {
        const tab = e.target.closest('.tab-link');
        if (!tab) return;
        const nav = tab.closest('.tabs');
        if (!nav) return;
        nav.querySelectorAll('.tab-link').forEach((t) => {
            t.classList.remove('active');
            t.setAttribute('aria-selected', 'false');
        });
        tab.classList.add('active');
        tab.setAttribute('aria-selected', 'true');
    });

    QiON.FiltroChips.init('#form-filtros-agendamentos-pc', { touchedField: 'status_tocado' });
    QiON.FiltroChips.init('#form-filtros-documentos-pc', { touchedField: 'status_tocado' });
}());
