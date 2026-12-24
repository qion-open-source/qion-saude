(function () {
    'use strict';

    const area = document.getElementById('envio-pacote');
    if (!area) return;

    const urlPacotes = area.dataset.urlPacotes;
    const tamanhoParte = Number(area.dataset.tamanhoParte);
    const entrada = document.getElementById('envio-arquivo');
    const botaoEnviar = document.getElementById('btn-envio-iniciar');
    const botaoRetomar = document.getElementById('btn-envio-retomar');
    const barra = document.getElementById('envio-progresso');
    const situacao = document.getElementById('envio-situacao');
    const TENTATIVAS_POR_PARTE = 3;

    let arquivo = null;
    let uuid = null;
    let partesEnviadas = false;
    let enviando = false;

    function mostrarSituacao(texto) {
        situacao.textContent = texto;
    }

    function esperar(ms) {
        return new Promise((resolve) => { setTimeout(resolve, ms); });
    }

    async function chamar(url, opcoes) {
        const resp = await fetch(url, { credentials: 'same-origin', ...opcoes });
        let dados = {};
        try {
            dados = await resp.json();
        } catch (e) {
            dados = {};
        }
        if (!resp.ok) {
            const erro = new Error(dados.detail || dados.erro || `Resposta ${resp.status} do servidor.`);
            erro.status = resp.status;
            throw erro;
        }
        return dados;
    }

    async function enviarParte(numero, total) {
        const inicio = numero * tamanhoParte;
        const corpo = new FormData();
        corpo.append('arquivo', arquivo.slice(inicio, inicio + tamanhoParte), `parte-${numero}`);
        for (let tentativa = 1; ; tentativa += 1) {
            try {
                await chamar(`${urlPacotes}/${uuid}/chunks/${numero}`, { method: 'POST', body: corpo });
                return;
            } catch (e) {
                if (e.status || tentativa >= TENTATIVAS_POR_PARTE) throw e;
                mostrarSituacao(`Conexão instável na parte ${numero + 1} de ${total}; tentando de novo…`);
                await esperar(2000 * tentativa);
            }
        }
    }

    function atualizarProgresso(enviadas, total) {
        const percentual = Math.floor((enviadas / total) * 100);
        barra.value = percentual;
        mostrarSituacao(`Enviando a parte ${enviadas + 1} de ${total} (${percentual}%).`);
    }

    async function enviar() {
        if (enviando || !arquivo) return;
        enviando = true;
        botaoEnviar.disabled = true;
        entrada.disabled = true;
        botaoRetomar.classList.add('hidden');
        try {
            if (!uuid) {
                uuid = (await chamar(urlPacotes, { method: 'POST' })).uuid;
            }
            const total = Math.max(1, Math.ceil(arquivo.size / tamanhoParte));
            if (!partesEnviadas) {
                const status = await chamar(`${urlPacotes}/${uuid}/status`, { method: 'GET' });
                for (let numero = status.proximo_numero_esperado; numero < total; numero += 1) {
                    atualizarProgresso(numero, total);
                    await enviarParte(numero, total);
                }
                partesEnviadas = true;
            }
            barra.value = 100;
            mostrarSituacao('Arquivo recebido. Descompactando e conferindo o pacote; isso pode levar alguns minutos.');
            // Item 24.143: pacote grande segue descompactando no servidor; a resposta "extraindo" pede outra chamada.
            while ((await chamar(`${urlPacotes}/${uuid}/finalizar`, { method: 'POST' })).status === 'extraindo') {
                await esperar(2000);
            }
            enviando = false;
            window.location.assign(`${urlPacotes}/${uuid}/mapeamento`);
        } catch (e) {
            const motivo = e.status ? e.message : 'sem conexão com o servidor.';
            mostrarSituacao(`O envio parou: ${motivo} Use "Retomar envio" para continuar de onde parou.`);
            QiON.UI.showToast('O envio do pacote parou. Veja o motivo na tela.', 'error');
            botaoRetomar.classList.remove('hidden');
            entrada.disabled = false;
        } finally {
            enviando = false;
        }
    }

    entrada.addEventListener('change', () => {
        arquivo = entrada.files[0] || null;
        uuid = null;
        partesEnviadas = false;
        barra.value = 0;
        botaoRetomar.classList.add('hidden');
        if (arquivo && !arquivo.name.toLowerCase().endsWith('.zip')) {
            arquivo = null;
            mostrarSituacao('Escolha um arquivo .zip.');
        } else if (arquivo && arquivo.size === 0) {
            arquivo = null;
            mostrarSituacao('O arquivo escolhido está vazio.');
        } else if (arquivo) {
            mostrarSituacao(`${arquivo.name}: ${(arquivo.size / 1048576).toFixed(1)} MB, pronto para enviar.`);
        } else {
            mostrarSituacao('');
        }
        botaoEnviar.disabled = !arquivo;
    });
    botaoEnviar.addEventListener('click', enviar);
    botaoRetomar.addEventListener('click', enviar);
    window.addEventListener('beforeunload', (e) => {
        if (enviando) {
            e.preventDefault();
            e.returnValue = '';
        }
    });
}());
