QiON.ChatPainel = (function () {
    'use strict';

    const LIMIAR_PROXIMO_FIM_PX = 80;
    let _pertoDoFimAntesDoSwap = true;

    function scrollThreadParaFim() {
        const thread = document.getElementById('chat-thread');
        if (thread) thread.scrollTop = thread.scrollHeight;
    }

    function marcarItemAtivo(idAtivo) {
        document.querySelectorAll('.chat-item').forEach((item) => {
            item.classList.toggle('chat-item-ativo', item.id === idAtivo);
        });
    }

    function _ehAutoRefreshDoPainel(evt) {
        const origem = evt.detail.requestConfig && evt.detail.requestConfig.elt;
        return !!(origem && origem.id === 'chat-painel-autorefresh');
    }

    // ── Polling de 30 s (item 3.15): só força o scroll se o usuário já lia o fim da thread ──
    document.addEventListener('htmx:beforeSwap', function (evt) {
        const alvo = evt.detail.target;
        if (!alvo || alvo.id !== 'chat-thread' || !_ehAutoRefreshDoPainel(evt)) return;
        // Item 3.44: trocar as bolhas apagaria o áudio ou vídeo que está tocando; adia para o próximo ciclo
        const tocando = Array.from(alvo.querySelectorAll('audio, video')).some((m) => !m.paused && !m.ended);
        if (tocando) {
            evt.detail.shouldSwap = false;
            return;
        }
        const distanciaDoFim = alvo.scrollHeight - alvo.scrollTop - alvo.clientHeight;
        _pertoDoFimAntesDoSwap = distanciaDoFim <= LIMIAR_PROXIMO_FIM_PX;
    });

    // ── Auto-scroll da thread + marcação de item ativo — reage a #chat-painel/
    // #chat-thread em qualquer tela (página cheia OU drawer; nunca os dois
    // simultaneamente) ──
    document.addEventListener('htmx:afterSwap', function (evt) {
        const alvo = evt.detail.target;
        if (!alvo) return;
        if (alvo.id === 'chat-painel') {
            scrollThreadParaFim();
            const origem = evt.detail.requestConfig && evt.detail.requestConfig.elt;
            if (origem && origem.classList && origem.classList.contains('chat-item')) {
                marcarItemAtivo(origem.id);
                if (window.matchMedia('(max-width: 768px)').matches) {
                    const shell = alvo.closest('.chat-shell-page');
                    if (shell) shell.classList.add('chat-mobile-conversa-aberta');
                }
            }
        } else if (alvo.id === 'chat-thread') {
            if (!_ehAutoRefreshDoPainel(evt) || _pertoDoFimAntesDoSwap) {
                scrollThreadParaFim();
            }
        }
    });

    // ── Navegação mobile: botão "voltar" fecha a conversa e reexibe a lista ──
    document.addEventListener('click', function (evt) {
        if (!evt.target.closest('.chat-painel-voltar')) return;
        const shell = evt.target.closest('.chat-shell-page');
        if (shell) shell.classList.remove('chat-mobile-conversa-aberta');
    });

    return { marcarItemAtivo, scrollThreadParaFim };
}());
