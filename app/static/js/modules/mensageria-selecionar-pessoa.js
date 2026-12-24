QiON.MensageriaFilaForm = (function () {
    'use strict';

    function toggleAgendar() {
        const cb = document.getElementById('checkbox-agendar');
        const div = document.getElementById('campo-agendado-para');
        const inp = document.getElementById('agendado_para');
        if (!cb || !div || !inp) return;
        if (cb.checked) {
            div.classList.remove('hidden');
            inp.required = true;
            inp.focus();
        } else {
            div.classList.add('hidden');
            inp.required = false;
            inp.value = '';
        }
    }

    function selecionarPessoa(el) {
        const pessoaId = el.dataset.id;
        const nome = el.dataset.nome;
        const telefone = el.dataset.telefone || '';
        const idInput = document.getElementById('pessoa-id');
        const buscaInput = document.getElementById('pessoa-busca');
        const numInput = document.getElementById('numero_destino');
        const resultadosDiv = document.getElementById('pessoa-resultados');
        if (idInput) idInput.value = pessoaId;
        if (buscaInput) buscaInput.value = nome;
        if (numInput) numInput.value = telefone;
        const campoNum = document.getElementById('campo-numero-destino');
        if (campoNum) campoNum.classList.toggle('hidden', !telefone);
        if (resultadosDiv) resultadosDiv.innerHTML = '';
        if (pessoaId) {
            htmx.ajax('GET', QiON.constants.URL_PESSOAS + pessoaId + QiON.constants.URL_OPTIN_WIDGET_SUFIXO, {
                target: '#optin-status',
                swap: 'innerHTML',
            });
        }
    }

    return { toggleAgendar, selecionarPessoa };
}());

window.toggleAgendar = QiON.MensageriaFilaForm.toggleAgendar;
