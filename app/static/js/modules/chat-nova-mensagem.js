(function () {
    'use strict';

    // ── Limpa o textarea de resposta após envio bem-sucedido (D4/E3.4) ────────
    // Sinalizado via HX-Trigger pelo router: a resposta de erro também é 200
    // (HTMX 1.9 não faz swap de 4xx), então o status HTTP não distingue os casos.
    document.addEventListener('chatMensagemEnviada', function () {
        const textarea = document.getElementById('chat-corpo-resposta');
        if (textarea) textarea.value = '';
    });

    // ── Fecha o modal "Nova mensagem" (ou "Salvar contato"/"Vincular") após sucesso
    // O sucesso vem com HX-Retarget "#chat-painel" (router redireciona a resposta
    // para o painel da conversa); o caminho de erro também usa HX-Retarget, mas
    // para "#modal-nova-mensagem-corpo" (re-render do próprio corpo do modal), e
    // então o modal precisa continuar aberto.
    document.addEventListener('htmx:afterRequest', function (evt) {
        const el = evt.detail.elt;
        const formDoModal = el && el.closest && el.closest('#modal-nova-mensagem');
        if (formDoModal && evt.detail.xhr.getResponseHeader('HX-Retarget') === '#chat-painel') {
            QiON.UI.fecharModal('modal-nova-mensagem');
        }
    });

    // ── Seleção de pessoa dentro do modal "Nova mensagem" ──────────────────────
    // #pessoa-resultados só existe depois que o modal é carregado via HTMX (ao
    // clicar em "+"), e o modal pode estar tanto na página cheia (existe desde o
    // carregamento) quanto no drawer (inserido depois, via hx-get). Por isso a
    // delegação parte de document e qualifica o ancestral a cada evento, em vez
    // de capturar #modal-nova-mensagem uma única vez no carregamento do script —
    // reaproveita QiON.MensageriaFilaForm.selecionarPessoa (sem duplicar a
    // lógica de seleção/opt-in — só a fiação do evento).
    document.addEventListener('click', function (e) {
        const item = e.target.closest('#modal-nova-mensagem #pessoa-resultados .dropdown-item');
        if (!item) return;
        e.stopImmediatePropagation();
        QiON.MensageriaFilaForm.selecionarPessoa(item);
        const hint = document.getElementById(QiON.constants.ID_ERRO_PESSOA);
        if (hint) hint.style.display = 'none';
    }, true);

    document.addEventListener('input', function (e) {
        if (!e.target.closest('#modal-nova-mensagem')) return;
        if (e.target.id !== 'pessoa-busca') return;
        const idInput = document.getElementById('pessoa-id');
        if (idInput) idInput.value = '';
        const numInput = document.getElementById('numero_destino');
        if (numInput) numInput.value = '';
        const campoNum = document.getElementById('campo-numero-destino');
        if (campoNum) campoNum.classList.add('hidden');
        const optinDiv = document.getElementById('optin-status');
        if (optinDiv) optinDiv.innerHTML = '';
        const resultados = document.getElementById('pessoa-resultados');
        if (resultados) resultados.innerHTML = '';
    });
}());
