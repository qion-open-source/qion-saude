(function () {
    'use strict';

    // Item 3.43: o cache do histórico está desligado (base.html); apaga a cópia gravada antes disso.
    try {
        localStorage.removeItem('htmx-history-cache');
    } catch {
        // navegador sem localStorage: não há o que apagar
    }

    // ── Toast via headers de resposta HTMX ───────────────────────────────────

    // Os três headers são lidos independentemente do status: uma resposta 2xx pode
    // legitimamente carregar X-Toast-Error (mutação parcial falhou, página segue OK)
    // ou X-Toast-Warning (ex.: filtro de data ignorado por formato inválido — BR9).
    // O fallback pro corpo JSON (erro/detail) só entra em respostas ≥400 sem
    // X-Toast-Error; HX-Retarget continua suprimindo o toast de erro no fluxo ≥400
    // (a mensagem amigável já vem por swap inline — ver htmx:beforeSwap abaixo).
    // O backend envia o texto do toast percent-encoded (app/utils.py::aplicar_toast)
    // porque header não-ASCII quebra entre Starlette (latin-1) e o cliente.
    // Falha de envio de anexos sem mensagem do servidor: o aviso é da própria tela (envio-anexos.js)
    function _ehEnvioAnexos(el) {
        return !!(el && el.closest && el.closest('[data-envio-anexos]'));
    }

    function _msg(raw) {
        if (!raw) return raw;
        try { return decodeURIComponent(raw); } catch { return raw; }
    }

    document.addEventListener('htmx:afterRequest', (evt) => {
        const xhr      = evt.detail.xhr;
        const status   = xhr.status;
        const retarget = !!xhr.getResponseHeader('HX-Retarget');

        const sucesso = _msg(xhr.getResponseHeader('X-Toast-Success'));
        if (sucesso) QiON.UI.showToast(sucesso, 'success');

        const aviso = _msg(xhr.getResponseHeader('X-Toast-Warning'));
        if (aviso) QiON.UI.showToast(aviso, 'warning');

        if (status >= 400 && retarget) return;
        if (status >= 400 && _ehEnvioAnexos(evt.detail.elt)) return;

        let erro = _msg(xhr.getResponseHeader('X-Toast-Error'));
        if (!erro && status >= 400) {
            try {
                const body = JSON.parse(xhr.responseText);
                erro = body.erro || body.detail || `Erro ${status}`;
            } catch {
                erro = `Erro ${status}`;
            }
        }
        if (erro) QiON.UI.showToast(erro, 'error');
    });

    document.addEventListener('htmx:sendError', (evt) => {
        if (_ehEnvioAnexos(evt.detail.elt)) return;
        QiON.UI.showToast('Sem conexão com o servidor', 'warning');
    });

    // Item 19.171: no Voltar sem cópia guardada o htmx 1.9 não lê o HX-Redirect; leva a aba ao destino.
    document.addEventListener('htmx:historyCacheMissLoad', (evt) => {
        const destino = evt.detail.xhr.getResponseHeader('HX-Redirect');
        if (destino) window.location.assign(destino);
    });

    // Habilita o swap da mensagem amigável já preparada pelo backend (partial +
    // HX-Retarget) mesmo em respostas 4xx/5xx, onde o responseHandling padrão do
    // HTMX 1.9 bloqueia o swap por padrão.
    document.addEventListener('htmx:beforeSwap', (evt) => {
        const xhr = evt.detail.xhr;
        if (xhr.status >= 400 && xhr.getResponseHeader('HX-Retarget')) {
            evt.detail.shouldSwap = true;
            evt.detail.isError = false;
        }
    });

    // ── Re-inicialização pós-swap ─────────────────────────────────────────────

    document.addEventListener('htmx:afterSwap', () => {
        QiON.UI.setActiveNav();
        QiON.UI.initAlertDismiss();
    });

    // ── Validação de responsável antes do request ─────────────────────────────

    document.addEventListener('htmx:beforeRequest', (evt) => {
        const el = evt.detail.elt;
        if (!el || !el.hasAttribute || !el.hasAttribute('data-validate-resp')) return;
        if (!el.querySelector('[name="pessoa_id"]').value) {
            evt.preventDefault();
            const hint = el.querySelector('[data-resp-hint]');
            if (hint) hint.style.display = 'block';
        }
    });

    // ── Recalcular página ao trocar tamanho (não resetar para a página 1) ─────
    // Ao trocar "itens por página" (<select class="pag-tamanho">, de
    // partials/paginacao.html ou partials/mensageria/chat_paginacao.html),
    // recalcula a página a partir do primeiro registro visível da página atual
    // em vez de sempre voltar para a página 1 (ex.: pág. 3 com 5/página mostra
    // o registro nº11; trocar para 20/página deve continuar mostrando o nº11,
    // não voltar ao nº1). O primeiro registro visível vem de
    // data-primeiro-visivel (calculado no template a partir de paginacao.pagina/
    // por_pagina); o novo tamanho vem do próprio valor do <select> (parameters.
    // page_size, incluído automaticamente pelo HTMX via name="page_size").
    document.addEventListener('htmx:configRequest', (evt) => {
        const el = evt.detail.elt;
        if (!el || !el.classList || !el.classList.contains('pag-tamanho')) return;
        const primeiroVisivel = parseInt(el.dataset.primeiroVisivel, 10);
        const novoTamanho = parseInt(evt.detail.parameters.page_size, 10);
        if (!primeiroVisivel || !novoTamanho) return;
        evt.detail.parameters.primeiro_registro = primeiroVisivel;
        evt.detail.parameters.page = Math.floor((primeiroVisivel - 1) / novoTamanho) + 1;
    });

    // ── Scroll para âncora via parâmetro _anchor ──────────────────────────────

    (function () {
        const params = new URLSearchParams(window.location.search);
        const anchor = params.get('_anchor');
        if (!anchor) return;
        const row = document.getElementById(anchor);
        if (!row) return;
        row.scrollIntoView({ behavior: 'smooth', block: 'center' });
        row.classList.add('row-highlight');
        params.delete('_anchor');
        const clean = params.toString() ? ('?' + params.toString()) : window.location.pathname;
        history.replaceState(null, '', clean);
        const table = row.closest('table');
        if (table) {
            table.addEventListener('click', () => row.classList.remove('row-highlight'), { once: true });
        }
    }());
}());
