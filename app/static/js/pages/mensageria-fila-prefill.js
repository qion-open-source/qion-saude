(function () {
    'use strict';

    const dados = JSON.parse(document.getElementById('dados-mensageria-fila-prefill').textContent);
    // Só depois do DOMContentLoaded: htmx.ajax antes de o htmx iniciar o body deixa htmx-request presa nele.
    document.addEventListener('DOMContentLoaded', function () {
        const pessoaId = dados.pessoa_id;
        const pessoaNome = dados.pessoa_nome;
        const pessoaTel = dados.pessoa_telefone;
        const numero = dados.numero;
        if (pessoaId) {
            QiON.MensageriaFilaForm.selecionarPessoa({ dataset: { id: pessoaId, nome: pessoaNome, telefone: pessoaTel } });
        } else if (numero) {
            const numInput = document.getElementById('numero_destino');
            if (numInput) numInput.value = numero;
            const campoNum = document.getElementById('campo-numero-destino');
            if (campoNum) campoNum.classList.remove('hidden');
        }
    });
})();
