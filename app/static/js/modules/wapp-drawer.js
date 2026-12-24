(function () {
    'use strict';

    const QiON = window.QiON || (window.QiON = {});
    const _setCookie = QiON.UI.setCookie;  // ui.js carrega antes — reuso, sem cópia (J13)

    function _drawer() {
        return document.getElementById('global-drawer');
    }

    function _overlay() {
        return document.getElementById('global-drawer-overlay');
    }

    function _resizer() {
        return document.getElementById('global-drawer-resizer');
    }

    function _root() {
        return document.getElementById('global-drawer-root');
    }

    function _marcarBotaoAtivo(ativo) {
        const btn = document.getElementById('btn-wapp-drawer');
        if (btn) btn.classList.toggle('sb-wapp-ativo', ativo);
    }

    function _onOverlayClick() {
        fecharDrawer();
    }

    function _onKeydown(e) {
        if (e.key === 'Escape') fecharDrawer();
    }

    function abrirDrawer() {
        const drawer = _drawer();
        if (!drawer) return;
        drawer.classList.add('wapp-drawer-open');
        const overlay = _overlay();
        if (overlay) {
            overlay.classList.add('wapp-drawer-open');
            overlay.addEventListener('click', _onOverlayClick);
        }
        const resizer = _resizer();
        if (resizer) resizer.classList.add('wapp-drawer-open');
        document.addEventListener('keydown', _onKeydown);
        _setCookie('qion_wapp_drawer_open', '1');
        _marcarBotaoAtivo(true);
        if (!drawer.dataset.carregado) {
            drawer.dataset.carregado = '1';
            htmx.ajax('GET', '/mensageria/chat/drawer', { target: '#global-drawer', swap: 'innerHTML' });
        }
    }

    function fecharDrawer() {
        const drawer = _drawer();
        if (drawer) drawer.classList.remove('wapp-drawer-open');
        const overlay = _overlay();
        if (overlay) {
            overlay.classList.remove('wapp-drawer-open');
            overlay.removeEventListener('click', _onOverlayClick);
        }
        const resizer = _resizer();
        if (resizer) resizer.classList.remove('wapp-drawer-open');
        document.removeEventListener('keydown', _onKeydown);
        _setCookie('qion_wapp_drawer_open', '0');
        _marcarBotaoAtivo(false);
    }

    function toggleDrawer() {
        const drawer = _drawer();
        if (drawer && drawer.classList.contains('wapp-drawer-open')) fecharDrawer();
        else abrirDrawer();
    }

    function minimizarParaDrawer() {
        _setCookie('qion_wapp_drawer_open', '1');
        const referrer = document.referrer;
        const mesmoDominio = referrer && new URL(referrer).origin === window.location.origin;
        window.location.href = mesmoDominio ? referrer : QiON.constants.URL_ATENDIMENTO;
    }

    // ── Redimensionamento do drawer (arrasto do handle + teclado) ──────────
    let _arrastando = false;

    function _clamp(valor, min, max) {
        return Math.min(Math.max(valor, min), max);
    }

    function _limites() {
        const cs = getComputedStyle(document.documentElement);
        return {
            min: parseFloat(cs.getPropertyValue('--wapp-drawer-w-min')),
            max: Math.min(
                parseFloat(cs.getPropertyValue('--wapp-drawer-w-max-abs')),
                window.innerWidth * 0.8
            ),
        };
    }

    function _larguraAtual() {
        const root = _root();
        return root ? parseFloat(getComputedStyle(root).getPropertyValue('--wapp-drawer-w')) : 0;
    }

    function _aplicarLargura(largura) {
        const root = _root();
        if (root) root.style.setProperty('--wapp-drawer-w', largura + 'px');
        const resizer = _resizer();
        if (resizer) resizer.setAttribute('aria-valuenow', String(Math.round(largura)));
    }

    function _persistirLargura(largura) {
        _setCookie('qion_wapp_drawer_w', String(Math.round(largura)));
    }

    // Largura inicial (cookie) vem via data-wapp-drawer-w, não aria-valuenow/
    // style templados: Jinja não resolvido dispara axe aria-valid-attr-value e
    // webhint no-inline-styles. Reusa _aplicarLargura para não duplicar lógica.
    (function _inicializarLargura() {
        const root = _root();
        if (!root) return;
        const valor = parseFloat(root.dataset.wappDrawerW);
        if (!Number.isNaN(valor)) _aplicarLargura(valor);
    }());

    function _onResizerPointerDown(e) {
        const resizer = _resizer();
        if (!resizer) return;
        _arrastando = true;
        resizer.setPointerCapture(e.pointerId);
        document.body.classList.add('wapp-drawer-resizing');
        const drawer = _drawer();
        if (drawer) drawer.classList.add('wapp-drawer-resizing');
    }

    function _onResizerPointerMove(e) {
        if (!_arrastando) return;
        const { min, max } = _limites();
        _aplicarLargura(_clamp(window.innerWidth - e.clientX, min, max));
    }

    function _onResizerPointerUp(e) {
        if (!_arrastando) return;
        _arrastando = false;
        const resizer = _resizer();
        if (resizer && resizer.hasPointerCapture(e.pointerId)) {
            resizer.releasePointerCapture(e.pointerId);
        }
        document.body.classList.remove('wapp-drawer-resizing');
        const drawer = _drawer();
        if (drawer) drawer.classList.remove('wapp-drawer-resizing');
        _persistirLargura(_larguraAtual());
    }

    const _TECLA_PASSO = { ArrowLeft: -20, ArrowRight: 20 };

    function _onResizerKeydown(e) {
        if (!(e.key in _TECLA_PASSO) && e.key !== 'Home' && e.key !== 'End') return;
        e.preventDefault();
        const { min, max } = _limites();
        let largura;
        if (e.key === 'Home') largura = min;
        else if (e.key === 'End') largura = max;
        else largura = _clamp(_larguraAtual() + _TECLA_PASSO[e.key], min, max);
        _aplicarLargura(largura);
        _persistirLargura(largura);
    }

    document.addEventListener('pointerdown', (e) => {
        if (e.target.closest('#global-drawer-resizer')) _onResizerPointerDown(e);
    });
    document.addEventListener('pointermove', _onResizerPointerMove);
    document.addEventListener('pointerup', _onResizerPointerUp);
    document.addEventListener('pointercancel', _onResizerPointerUp);
    document.addEventListener('keydown', (e) => {
        if (e.target.closest && e.target.closest('#global-drawer-resizer')) _onResizerKeydown(e);
    });

    // Handler delegado para [data-wapp-drawer-toggle] — botão do rodapé do
    // sidebar (abre/fecha) e botão "fechar" dentro do próprio drawer (sempre
    // aberto quando clicável, então toggle equivale a fechar).
    document.addEventListener('click', (e) => {
        if (e.target.closest('[data-wapp-drawer-toggle]')) toggleDrawer();
        if (e.target.closest('#btn-chat-minimizar')) minimizarParaDrawer();
    });

    QiON.WappDrawer = { abrirDrawer, fecharDrawer, toggleDrawer, minimizarParaDrawer };
}());
