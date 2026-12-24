(function () {
    'use strict';

    // Envio de anexos da agenda e do paciente (form com data-envio-anexos="#<caixa de progresso>"):
    // confere o tamanho antes de enviar, mostra o progresso e, se o envio não terminar, sai do
    // "Enviando…" com um aviso na própria tela. Os limites vêm da caixa (data-max-*, de arquivos_util).

    const QiON = window.QiON || (window.QiON = {});
    const MB = 1024 * 1024;

    function _ehEnvio(el) {
        return !!(el && el.hasAttribute && el.hasAttribute('data-envio-anexos'));
    }

    function _caixa(form) {
        return document.querySelector(form.getAttribute('data-envio-anexos'));
    }

    function _limites(caixa) {
        return {
            maxArquivo: Number(caixa.dataset.maxArquivo),
            maxGrande: Number(caixa.dataset.maxGrande),
            maxEnvio: Number(caixa.dataset.maxEnvio),
            extensoesGrandes: (caixa.dataset.extensoesGrandes || '').split(',').filter(Boolean),
        };
    }

    function _limiteMb(bytes) {
        return Math.round(bytes / MB) + ' MB';
    }

    function _listaTipos(extensoes) {
        const nomes = extensoes.map((e) => e.replace('.', '').toUpperCase());
        return nomes.length > 1 ? nomes.slice(0, -1).join(', ') + ' e ' + nomes[nomes.length - 1] : nomes.join('');
    }

    function _arquivos(form) {
        return [...form.querySelectorAll('input[type="file"]')].flatMap((i) => [...i.files]);
    }

    // Limpa a seleção: sem isso, escolher o mesmo arquivo de novo não dispara o envio
    function _limparSelecao(form) {
        form.querySelectorAll('input[type="file"]').forEach((i) => { i.value = ''; });
    }

    function _aviso(caixa, texto) {
        const alvo = document.querySelector(caixa.dataset.erro);
        if (!alvo) return;
        alvo.className = texto ? 'alert-error text-sm mb-2' : 'd-none text-danger text-base mb-2';
        alvo.textContent = texto;
    }

    function conferirTamanho(arquivos, limites) {
        let total = 0;
        for (const arq of arquivos) {
            const ponto = arq.name.lastIndexOf('.');
            const ext = ponto >= 0 ? arq.name.slice(ponto).toLowerCase() : '';
            const grande = limites.extensoesGrandes.includes(ext);
            const max = grande ? limites.maxGrande : limites.maxArquivo;
            if (arq.size > max) {
                const regra = grande ? `para ${_listaTipos(limites.extensoesGrandes)}` : 'por arquivo';
                return `"${arq.name}" tem ${QiON.Format.fmtMbParaCima(arq.size)} e passa do limite de `
                    + `${QiON.Format.fmtMbParaBaixo(max)} ${regra}. Nada foi enviado.`;
            }
            total += arq.size;
        }
        if (total > limites.maxEnvio) {
            return `Os arquivos somam ${QiON.Format.fmtMbParaCima(total)} e passam do limite de `
                + `${QiON.Format.fmtMbParaBaixo(limites.maxEnvio)} por envio.`
                + ' Envie em partes menores. Nada foi enviado.';
        }
        return '';
    }

    function _restante(segundos) {
        return segundos < 60 ? 'falta menos de 1 min' : `faltam cerca de ${Math.ceil(segundos / 60)} min`;
    }

    document.addEventListener('htmx:beforeRequest', (evt) => {
        const form = evt.detail.elt;
        if (!_ehEnvio(form)) return;
        const caixa = _caixa(form);
        if (!caixa) return;
        const problema = conferirTamanho(_arquivos(form), _limites(caixa));
        if (problema) {
            evt.preventDefault();
            _limparSelecao(form);
        }
        _aviso(caixa, problema);
    });

    document.addEventListener('htmx:beforeSend', (evt) => {
        const form = evt.detail.elt;
        if (!_ehEnvio(form)) return;
        const caixa = _caixa(form);
        if (!caixa) return;
        const barra = caixa.querySelector('progress');
        const texto = caixa.querySelector('[data-envio-texto]');
        const inicio = Date.now();
        barra.value = 0;
        texto.textContent = 'Iniciando o envio…';
        caixa.classList.remove('d-none');
        evt.detail.xhr.upload.addEventListener('progress', (e) => {
            if (!e.lengthComputable || !e.total) return;
            const pct = Math.min(100, Math.round((e.loaded / e.total) * 100));
            barra.value = pct;
            if (e.loaded >= e.total) {
                texto.textContent = 'Arquivos enviados. Conferindo no servidor…';
                return;
            }
            const segundos = (Date.now() - inicio) / 1000;
            const estimativa = segundos >= 2 && e.loaded > 0
                ? ` · ${_restante(((e.total - e.loaded) * segundos) / e.loaded)}`
                : '';
            // Item 24.147: o enviado desce e o total sobe na segunda casa; os dois só se igualam no fim (texto acima).
            texto.textContent = `${pct}% — ${QiON.Format.fmtMbParaBaixo(e.loaded)} de `
                + `${QiON.Format.fmtMbParaCima(e.total)}${estimativa}`;
        });
    });

    document.addEventListener('htmx:afterRequest', (evt) => {
        const form = evt.detail.elt;
        if (!_ehEnvio(form)) return;
        _limparSelecao(form);
        const caixa = _caixa(form);
        if (!caixa) return;
        caixa.classList.add('d-none');
        const xhr = evt.detail.xhr;
        if (!xhr || (xhr.status >= 200 && xhr.status < 400)) return;
        // Recusa explicada pelo servidor (HX-Retarget para o aviso da tela): a mensagem dele já aparece
        if (xhr.status >= 400 && xhr.getResponseHeader('HX-Retarget')) return;
        const limite = _limiteMb(_limites(caixa).maxEnvio);
        if (xhr.status === 413) {
            _aviso(caixa, `O envio passou do limite de ${limite} e foi recusado. Envie em partes menores.`);
        } else if (xhr.status === 0) {
            _aviso(caixa, `O envio não terminou: a conexão caiu ou o envio passou de ${limite}.`
                + ' Confira a lista de anexos e tente de novo.');
        } else {
            _aviso(caixa, `O envio falhou (erro ${xhr.status}). Confira a lista de anexos e tente de novo.`);
        }
    });

    // Arrastar e soltar na área de envio: entrega os arquivos ao campo, que dispara o envio
    function _zona(evt) {
        return evt.target.closest ? evt.target.closest('form[data-envio-anexos] .dropzone') : null;
    }

    document.addEventListener('dragover', (evt) => {
        const zona = _zona(evt);
        if (!zona) return;
        evt.preventDefault();
        zona.classList.add('drag-over');
    });

    document.addEventListener('dragleave', (evt) => {
        const zona = _zona(evt);
        if (zona) zona.classList.remove('drag-over');
    });

    document.addEventListener('drop', (evt) => {
        const zona = _zona(evt);
        if (!zona) return;
        evt.preventDefault();
        zona.classList.remove('drag-over');
        const input = document.getElementById(zona.getAttribute('for'));
        if (!input || input.disabled) return;
        const dt = new DataTransfer();
        [...evt.dataTransfer.files].forEach((f) => dt.items.add(f));
        input.files = dt.files;
        input.dispatchEvent(new Event('change', { bubbles: true }));
    });
}());
