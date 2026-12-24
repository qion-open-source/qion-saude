// Item 24.120: as ações das telas saem do HTML (onclick=, onchange=, hx-on:: e filtro no hx-trigger),
// porque a CSP valendo bloqueia código escrito no HTML. Regras dos atributos em docs/js_architecture.md (J4).
(function () {
    'use strict';

    const _INTERVALO = /^(\d+)s$/;

    function _argumentos(el) {
        const bruto = el.getAttribute('data-acao-args');
        const args = bruto === null ? [] : JSON.parse(bruto);
        if (el.hasAttribute('data-acao-com-elemento')) args.push(el);
        return args;
    }

    function _executar(el, atributo) {
        const nome = el.getAttribute(atributo);
        const funcao = window[nome];
        if (typeof funcao !== 'function') {
            console.error('QiON: ação sem função global: ' + nome);
            return;
        }
        funcao.apply(window, _argumentos(el));
    }

    // Do elemento do evento para fora, na ordem em que o evento subia pelos onclick= de antes
    function _subindo(inicio, seletor, visitar) {
        let el = inicio instanceof Element ? inicio.closest(seletor) : null;
        while (el) {
            visitar(el);
            el = el.parentElement ? el.parentElement.closest(seletor) : null;
        }
    }

    document.addEventListener('click', function (evento) {
        _subindo(evento.target, '[data-acao]', function (el) {
            _executar(el, 'data-acao');
        });
    });

    document.addEventListener('change', function (evento) {
        _subindo(evento.target, '[data-ao-mudar]', function (el) {
            _executar(el, 'data-ao-mudar');
        });
    });

    document.addEventListener('keyup', function (evento) {
        if (evento.key !== 'Enter' && evento.key !== ' ') return;
        _subindo(evento.target, '[data-tecla-ativar]', function (el) {
            htmx.trigger(el, 'teclaAtivar');
        });
    });

    document.addEventListener('htmx:afterSwap', function (evento) {
        _subindo(evento.target, '[data-apos-troca-abrir-modal]', function (el) {
            window.abrirModal(el.getAttribute('data-apos-troca-abrir-modal'));
        });
    });

    function _pausado(el) {
        if (document.visibilityState !== 'visible') return true;
        if (!el.hasAttribute('data-poll-so-drawer-aberto')) return false;
        return el.closest('#global-drawer:not(.wapp-drawer-open)') !== null;
    }

    function _iniciarPoll(el) {
        if (el._qionPoll) return;
        const partes = _INTERVALO.exec(el.getAttribute('data-poll-visivel') || '');
        if (!partes) {
            console.error('QiON: data-poll-visivel inválido: ' + el.getAttribute('data-poll-visivel'));
            return;
        }
        el._qionPoll = setInterval(function () {
            if (!el.isConnected) {
                clearInterval(el._qionPoll);
                return;
            }
            if (!_pausado(el)) htmx.trigger(el, 'pollVisivel');
        }, Number(partes[1]) * 1000);
    }

    // Resposta 286 para a repetição, como o every do htmx fazia (app/routers/implantacao.py)
    document.addEventListener('htmx:afterRequest', function (evento) {
        const el = evento.detail.elt;
        if (el && el._qionPoll && evento.detail.xhr && evento.detail.xhr.status === 286) {
            clearInterval(el._qionPoll);
        }
    });

    htmx.onLoad(function (raiz) {
        if (!(raiz instanceof Element)) return;
        if (raiz.matches('[data-poll-visivel]')) _iniciarPoll(raiz);
        raiz.querySelectorAll('[data-poll-visivel]').forEach(_iniciarPoll);
    });
})();
