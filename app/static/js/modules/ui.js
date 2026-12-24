(function () {
    'use strict';

    const QiON = window.QiON || (window.QiON = {});

    // ── Toast ─────────────────────────────────────────────────────────────────

    const _TIPOS_TOAST = ['success', 'error', 'warning', 'info'];

    function _criarContainer() {
        const div = document.createElement('div');
        div.id = 'toast-container';
        div.className = 'toast-container';
        document.body.appendChild(div);
        return div;
    }

    function showToast(msg, tipo = 'info') {
        const container = document.getElementById('toast-container') || _criarContainer();
        const toast = document.createElement('div');
        toast.className = `toast toast-${_TIPOS_TOAST.includes(tipo) ? tipo : 'info'}`;
        toast.textContent = msg;
        toast.addEventListener('click', () => toast.remove());
        container.appendChild(toast);
        setTimeout(() => toast.remove(), 5000);
    }

    // Ordem: {"erro"}/{"detail"} do JSON, X-Toast-Error (percent-encoded), texto padrão.
    async function mensagemErro(resp, padrao) {
        try {
            const dados = await resp.clone().json();
            if (dados && typeof dados.erro === 'string' && dados.erro) return dados.erro;
            if (dados && typeof dados.detail === 'string' && dados.detail) return dados.detail;
        } catch { /* corpo não é JSON */ }
        const cabecalho = resp.headers.get('X-Toast-Error');
        if (cabecalho) {
            try { return decodeURIComponent(cabecalho); } catch { return cabecalho; }
        }
        return padrao;
    }

    // ── Alert dismiss ─────────────────────────────────────────────────────────

    function _dispensarAlert(el) {
        if (el.classList.contains('alert-hiding')) return;
        el.classList.add('alert-hiding');
        el.addEventListener('transitionend', () => el.remove(), { once: true });
    }

    function initAlertDismiss() {
        document.querySelectorAll('.alert:not([data-alert-init])').forEach((el) => {
            el.dataset.alertInit = '1';
            const btn = document.createElement('button');
            btn.className = 'alert-btn-fechar';
            btn.type = 'button';
            btn.setAttribute('aria-label', 'Fechar');
            btn.textContent = '×';
            btn.addEventListener('click', () => _dispensarAlert(el));
            el.appendChild(btn);
            if (el.classList.contains('alert-success') && !el.hasAttribute('data-alert-fixo')) {
                setTimeout(() => _dispensarAlert(el), 2000);
            }
        });
    }

    // ── Sidebar ───────────────────────────────────────────────────────────────

    function _setCookie(name, value) {
        document.cookie =
            name + '=' + value +
            '; path=/; SameSite=Strict; Max-Age=31536000';
    }

    function _initSidebar() {
        const sidebar = document.getElementById('sidebar');
        const toggle  = document.getElementById('sb-toggle');

        // Estado inicial (collapsed/open) já vem correto do SSR via cookie —
        // não reler aqui evita reaplicar um estado divergente sobre o DOM
        // já renderizado (FOUC).
        if (toggle && sidebar) {
            toggle.addEventListener('click', () => {
                const collapsed = sidebar.classList.toggle('collapsed');
                _setCookie('qion_sidebar_collapsed', collapsed ? '1' : '0');
            });
        }

        // Drawer mobile — sempre inicia fechado (sem cookie); CSS decide
        // o que é visível em cada breakpoint, o JS opera as classes incondicionalmente.
        const mobToggle = document.getElementById('mob-menu-toggle');
        const overlay   = document.getElementById('sb-overlay');
        if (sidebar && mobToggle && overlay) {
            const fecharDrawer = () => {
                sidebar.classList.remove('mob-open');
                overlay.classList.remove('visible');
            };
            const abrirDrawer = () => {
                sidebar.classList.add('mob-open');
                overlay.classList.add('visible');
            };
            mobToggle.addEventListener('click', () => {
                if (sidebar.classList.contains('mob-open')) fecharDrawer();
                else abrirDrawer();
            });
            overlay.addEventListener('click', fecharDrawer);
            sidebar.querySelectorAll('.sb-item').forEach((item) => {
                item.addEventListener('click', fecharDrawer);
            });
        }

        if (!sidebar) return;

        document.querySelectorAll('.sb-group-header').forEach((header) => {
            const key  = 'qion_group_' + header.dataset.group;
            const body = document.getElementById('group-' + header.dataset.group);
            if (!body) return;

            header.addEventListener('click', () => {
                const isOpen = header.classList.contains('open');
                header.classList.toggle('open', !isOpen);
                body.classList.toggle('closed', isOpen);
                _setCookie(key, isOpen ? '0' : '1');
            });
        });
    }

    // ── Active nav ────────────────────────────────────────────────────────────

    function setActiveNav() {
        const path  = window.location.pathname;
        const items = document.querySelectorAll('#sidebar a.sb-item');

        items.forEach((a) => a.classList.remove('active'));

        let bestMatch = null;
        let bestLen   = 0;
        items.forEach((a) => {
            const href = a.getAttribute('href');
            if (!href || href === '/') return;
            const hrefNorm = href.replace(/\/$/, '');
            if ((path === hrefNorm || path.startsWith(hrefNorm + '/')) && hrefNorm.length > bestLen) {
                bestLen   = hrefNorm.length;
                bestMatch = a;
            }
        });

        if (bestMatch) {
            bestMatch.classList.add('active');
            const body = bestMatch.closest('.sb-group-body');
            if (body && body.classList.contains('closed')) {
                body.classList.remove('closed');
                const header = body.previousElementSibling;
                if (header && header.dataset.group) {
                    header.classList.add('open');
                    _setCookie('qion_group_' + header.dataset.group, '1');
                }
            }
        }
    }

    // ── Modal helpers ─────────────────────────────────────────────────────────

    function abrirModal(id) {
        const el = document.getElementById(id);
        if (el) el.style.display = 'flex';
    }

    function fecharModal(id) {
        const el = document.getElementById(id);
        if (el) el.style.display = 'none';
    }

    // Handler delegado para [data-modal-open] e [data-modal-close]: único jeito de abrir e fechar
    // modal nos templates (item 24.134; data-acao não chama abrirModal nem fecharModal).
    document.addEventListener('click', (e) => {
        const opener = e.target.closest('[data-modal-open]');
        if (opener) { abrirModal(opener.dataset.modalOpen); return; }

        const closer = e.target.closest('[data-modal-close]');
        if (closer) {
            if (closer.classList.contains('modal-overlay') && e.target !== closer) return;
            fecharModal(closer.dataset.modalClose);
        }
    });

    // ── Bootstrap ─────────────────────────────────────────────────────────────

    document.addEventListener('DOMContentLoaded', () => {
        _initSidebar();
        setActiveNav();
        initAlertDismiss();
    });

    // ── Namespace público ─────────────────────────────────────────────────────

    // setCookie exposto p/ reuso (wapp-drawer.js) — evita cópia duplicada (J13)
    QiON.UI = { showToast, mensagemErro, abrirModal, fecharModal, setActiveNav, initAlertDismiss, setCookie: _setCookie };

    // Aliases globais — usados pelos .js das telas (app/static/js/pages/) e pelo acoes.js
    window.abrirModal = abrirModal;
    window.fecharModal = fecharModal;
    window.showToast   = showToast;
}());
