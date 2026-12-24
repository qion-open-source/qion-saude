(function () {
    'use strict';

    const QiON = window.QiON || (window.QiON = {});

    const ZOOM_MIN = 0.25;
    const ZOOM_MAX = 4;
    const ZOOM_STEP = 0.25;

    let imagens = [];        // [{src, nome, data, agendamentoId, tipo}]
    let indiceAtual = -1;
    let indiceComparar = -1;
    let compararAtivo = false;
    let zoom = 1;
    let rotacao = 0;
    let brilho = 100;
    let contraste = 100;
    let invertido = false;
    let panX = 0;
    let panY = 0;
    let arrastando = false;
    let arrastoInicioX = 0;
    let arrastoInicioY = 0;
    let ultimoElementoFocado = null;
    let cargaTokenAtual = 0;

    function _viewer() {
        return document.getElementById('galeria-viewer');
    }

    function _thumbs() {
        return Array.from(document.querySelectorAll('[data-galeria-thumb]'));
    }

    function _coletarImagens() {
        return _thumbs().map((el) => ({
            src: el.dataset.galeriaSrc,
            download: el.dataset.galeriaDownload,
            nome: el.dataset.galeriaNome || '',
            data: el.dataset.galeriaData || '',
            agendamentoId: el.dataset.galeriaAgendamento || '',
            tipo: ['pdf', 'video'].includes(el.dataset.galeriaTipo) ? el.dataset.galeriaTipo : 'imagem',
        }));
    }

    function _resetAjustes() {
        zoom = 1;
        rotacao = 0;
        brilho = 100;
        contraste = 100;
        invertido = false;
        panX = 0;
        panY = 0;
        const viewer = _viewer();
        if (!viewer) return;
        const brilhoInput = viewer.querySelector('[data-viewer-brilho]');
        const contrasteInput = viewer.querySelector('[data-viewer-contraste]');
        if (brilhoInput) brilhoInput.value = '100';
        if (contrasteInput) contrasteInput.value = '100';
        const btnInverter = viewer.querySelector('[data-viewer-action="inverter"]');
        if (btnInverter) btnInverter.classList.remove('active');
    }

    function _aplicarTransform() {
        const viewer = _viewer();
        if (!viewer) return;
        const transform = `translate(${panX}px, ${panY}px) scale(${zoom}) rotate(${rotacao}deg)`;
        const filtro = `brightness(${brilho}%) contrast(${contraste}%)${invertido ? ' invert(1)' : ''}`;
        viewer.querySelectorAll('[data-viewer-img], [data-viewer-img-compare]').forEach((img) => {
            img.style.transform = transform;
            img.style.filter = filtro;
        });
    }

    function _precarregar(item) {
        if (!item || !item.src || item.tipo !== 'imagem') return;
        const img = new Image();
        img.src = item.src;
    }

    function _atualizarPosicaoEFilmstrip() {
        const viewer = _viewer();
        if (!viewer) return;
        const posicao = viewer.querySelector('[data-viewer-posicao]');
        if (posicao) posicao.textContent = `${indiceAtual + 1} de ${imagens.length}`;
        viewer.querySelectorAll('.galeria-viewer-filmstrip-item').forEach((item, i) => {
            item.classList.toggle('active', i === indiceAtual);
        });
        const prevBtn = viewer.querySelector('[data-viewer-action="anterior"]');
        const nextBtn = viewer.querySelector('[data-viewer-action="proxima"]');
        if (prevBtn) prevBtn.disabled = indiceAtual <= 0;
        if (nextBtn) nextBtn.disabled = indiceAtual >= imagens.length - 1;
    }

    function _atualizarMetadados(item) {
        const viewer = _viewer();
        if (!viewer) return;
        const metaData = viewer.querySelector('[data-viewer-metadado-data]');
        const metaArquivo = viewer.querySelector('[data-viewer-metadado-arquivo]');
        const metaLink = viewer.querySelector('[data-viewer-metadado-link]');
        if (metaData) metaData.textContent = item.data;
        if (metaArquivo) metaArquivo.textContent = item.nome;
        if (metaLink) {
            if (item.agendamentoId) {
                metaLink.href = `/atendimento/${item.agendamentoId}`;
                metaLink.classList.remove('d-none');
            } else {
                metaLink.classList.add('d-none');
            }
        }
    }

    function _montarFilmstrip() {
        const viewer = _viewer();
        const filmstrip = viewer && viewer.querySelector('[data-viewer-filmstrip]');
        if (!filmstrip) return;
        filmstrip.innerHTML = '';
        imagens.forEach((item, i) => {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'galeria-viewer-filmstrip-item';
            btn.dataset.viewerFilmstripIndex = String(i);
            btn.setAttribute('role', 'option');
            btn.setAttribute('aria-label', item.nome || `Arquivo ${i + 1}`);
            if (item.tipo !== 'imagem') {
                const icone = document.createElement('span');
                icone.className = 'galeria-viewer-filmstrip-pdf';
                const i2 = document.createElement('i');
                i2.className = item.tipo === 'video' ? 'fa-solid fa-file-video' : 'fa-solid fa-file-pdf';
                i2.setAttribute('aria-hidden', 'true');
                icone.appendChild(i2);
                btn.appendChild(icone);
            } else {
                const img = document.createElement('img');
                img.src = item.src;
                img.alt = '';
                img.loading = 'lazy';
                img.className = 'galeria-img';
                btn.appendChild(img);
            }
            filmstrip.appendChild(btn);
        });
    }

    function _pararVideo() {
        const viewer = _viewer();
        const video = viewer && viewer.querySelector('[data-viewer-video]');
        if (!video) return;
        video.pause();
        video.removeAttribute('src');
        video.load();
    }

    function _carregarImagemPrincipal(item) {
        const viewer = _viewer();
        if (!viewer) return;
        const img = viewer.querySelector('[data-viewer-img]');
        const pdf = viewer.querySelector('[data-viewer-pdf]');
        const video = viewer.querySelector('[data-viewer-video]');
        const erro = viewer.querySelector('[data-viewer-erro]');
        const legenda = viewer.querySelector('[data-viewer-legenda]');
        const dataEl = viewer.querySelector('[data-viewer-data]');
        const download = viewer.querySelector('[data-viewer-download]');
        const novaAba = viewer.querySelector('[data-viewer-nova-aba]');
        const ehPdf = item.tipo === 'pdf';
        const ehVideo = item.tipo === 'video';
        const naoImagem = ehPdf || ehVideo;
        if (naoImagem && compararAtivo) _alternarComparar();
        if (erro) erro.classList.add('d-none');
        viewer.querySelectorAll('[data-viewer-so-imagem]').forEach((el) => {
            el.classList.toggle('d-none', naoImagem);
        });
        if (img) {
            cargaTokenAtual += 1;
            img.dataset.viewerCargaToken = String(cargaTokenAtual);
            img.classList.toggle('d-none', naoImagem);
            if (naoImagem) {
                img.removeAttribute('src');
            } else {
                img.src = item.src;
            }
            img.alt = item.nome;
        }
        if (pdf) {
            pdf.classList.toggle('d-none', !ehPdf);
            pdf.src = ehPdf ? item.src : 'about:blank';
            pdf.title = item.nome;
        }
        _pararVideo();
        if (video) {
            video.classList.toggle('d-none', !ehVideo);
            if (ehVideo) video.src = item.src;
            video.setAttribute('aria-label', item.nome || 'Vídeo');
        }
        if (legenda) legenda.textContent = item.nome;
        if (dataEl) dataEl.textContent = item.data;
        if (download) download.setAttribute('href', item.download);
        if (novaAba) novaAba.setAttribute('href', item.src);
        _atualizarMetadados(item);
    }

    function _irPara(indice) {
        if (indice < 0 || indice >= imagens.length) return;
        indiceAtual = indice;
        _resetAjustes();
        _aplicarTransform();
        _carregarImagemPrincipal(imagens[indiceAtual]);
        _atualizarPosicaoEFilmstrip();
        _precarregar(imagens[indiceAtual - 1]);
        _precarregar(imagens[indiceAtual + 1]);
    }

    function _definirComparar(indice) {
        const viewer = _viewer();
        if (!viewer || indice < 0 || indice >= imagens.length) return;
        if (imagens[indice].tipo !== 'imagem') return;
        indiceComparar = indice;
        const item = imagens[indice];
        const imgCompare = viewer.querySelector('[data-viewer-img-compare]');
        const erroCompare = viewer.querySelector('[data-viewer-erro-compare]');
        if (erroCompare) erroCompare.classList.add('d-none');
        if (imgCompare) {
            imgCompare.classList.remove('d-none');
            imgCompare.src = item.src;
            imgCompare.alt = item.nome;
        }
        _aplicarTransform();
    }

    function _alternarComparar() {
        const viewer = _viewer();
        if (!viewer) return;
        compararAtivo = !compararAtivo;
        const canvasCompare = viewer.querySelector('[data-viewer-canvas-compare]');
        const btn = viewer.querySelector('[data-viewer-action="comparar"]');
        if (canvasCompare) canvasCompare.classList.toggle('d-none', !compararAtivo);
        if (btn) btn.classList.toggle('active', compararAtivo);
        if (compararAtivo) {
            if (indiceComparar === -1 && indiceAtual >= 0) _definirComparar(indiceAtual);
        } else {
            indiceComparar = -1;
            const imgCompare = viewer.querySelector('[data-viewer-img-compare]');
            if (imgCompare) imgCompare.src = '';
        }
    }

    function abrir(indiceInicial, elementoOrigem) {
        imagens = _coletarImagens();
        if (!imagens.length) return;
        const viewer = _viewer();
        if (!viewer) return;
        ultimoElementoFocado = elementoOrigem || document.activeElement;
        compararAtivo = false;
        indiceComparar = -1;
        const canvasCompare = viewer.querySelector('[data-viewer-canvas-compare]');
        if (canvasCompare) canvasCompare.classList.add('d-none');
        const btnComparar = viewer.querySelector('[data-viewer-action="comparar"]');
        if (btnComparar) btnComparar.classList.remove('active');
        _montarFilmstrip();
        viewer.style.display = 'flex';
        viewer.setAttribute('aria-hidden', 'false');
        _irPara(indiceInicial);
        const fechar = viewer.querySelector('[data-viewer-action="fechar"]');
        if (fechar) fechar.focus();
    }

    function fechar() {
        const viewer = _viewer();
        if (!viewer) return;
        if (compararAtivo) _alternarComparar();
        if (window.fecharModal) window.fecharModal('modal-galeria-metadados');
        const pdf = viewer.querySelector('[data-viewer-pdf]');
        if (pdf) pdf.src = 'about:blank';
        _pararVideo();
        _resetAjustes();
        _aplicarTransform();
        viewer.style.display = 'none';
        viewer.setAttribute('aria-hidden', 'true');
        if (ultimoElementoFocado && typeof ultimoElementoFocado.focus === 'function') {
            ultimoElementoFocado.focus();
        }
        ultimoElementoFocado = null;
    }

    function _estaAberto() {
        const viewer = _viewer();
        return !!viewer && viewer.style.display === 'flex';
    }

    function _zoomPara(valor) {
        zoom = Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, valor));
        _aplicarTransform();
    }

    function _rotacionar() {
        rotacao = (rotacao + 90) % 360;
        _aplicarTransform();
    }

    function _inverter() {
        invertido = !invertido;
        const viewer = _viewer();
        const btn = viewer && viewer.querySelector('[data-viewer-action="inverter"]');
        if (btn) btn.classList.toggle('active', invertido);
        _aplicarTransform();
    }

    function _restaurar() {
        _resetAjustes();
        _aplicarTransform();
    }

    // ── Delegação de eventos ────────────────────────────────────────────────

    document.addEventListener('click', (e) => {
        const thumb = e.target.closest('[data-galeria-thumb]');
        if (thumb) {
            abrir(_thumbs().indexOf(thumb), thumb);
            return;
        }

        const filmItem = e.target.closest('.galeria-viewer-filmstrip-item');
        if (filmItem) {
            const indice = Number(filmItem.dataset.viewerFilmstripIndex);
            if (compararAtivo) {
                _definirComparar(indice);
            } else {
                _irPara(indice);
            }
            return;
        }

        const acaoEl = e.target.closest('[data-viewer-action]');
        if (acaoEl) {
            const acao = acaoEl.dataset.viewerAction;
            if (acao === 'fechar') fechar();
            else if (acao === 'anterior') _irPara(indiceAtual - 1);
            else if (acao === 'proxima') _irPara(indiceAtual + 1);
            else if (acao === 'zoom-in') _zoomPara(zoom + ZOOM_STEP);
            else if (acao === 'zoom-out') _zoomPara(zoom - ZOOM_STEP);
            else if (acao === 'rotacionar') _rotacionar();
            else if (acao === 'inverter') _inverter();
            else if (acao === 'restaurar') _restaurar();
            else if (acao === 'comparar') _alternarComparar();
            return;
        }

        // Clique no fundo escuro (fora do conteúdo do viewer) fecha, como nos modais.
        if (e.target.id === 'galeria-viewer') {
            fechar();
        }
    });

    document.addEventListener('dblclick', (e) => {
        if (!e.target.closest('[data-viewer-canvas]')) return;
        _zoomPara(zoom >= ZOOM_MAX - ZOOM_STEP ? 1 : 2);
    });

    document.addEventListener('wheel', (e) => {
        if (!_estaAberto()) return;
        if (!e.target.closest('[data-viewer-canvas]')) return;
        e.preventDefault();
        _zoomPara(zoom + (e.deltaY < 0 ? ZOOM_STEP : -ZOOM_STEP));
    }, { passive: false });

    document.addEventListener('input', (e) => {
        if (e.target.matches('[data-viewer-brilho]')) {
            brilho = Number(e.target.value);
            _aplicarTransform();
        } else if (e.target.matches('[data-viewer-contraste]')) {
            contraste = Number(e.target.value);
            _aplicarTransform();
        }
    });

    document.addEventListener('error', (e) => {
        const viewer = _viewer();
        if (!viewer) return;
        if (e.target.matches('[data-viewer-img]')) {
            if (Number(e.target.dataset.viewerCargaToken) !== cargaTokenAtual) return;
            e.target.classList.add('d-none');
            const erro = viewer.querySelector('[data-viewer-erro]');
            if (erro) erro.classList.remove('d-none');
        } else if (e.target.matches('[data-viewer-img-compare]')) {
            e.target.classList.add('d-none');
            const erro = viewer.querySelector('[data-viewer-erro-compare]');
            if (erro) erro.classList.remove('d-none');
        }
    }, true);

    // ── Pan (arrastar quando ampliado) ──────────────────────────────────────

    document.addEventListener('mousedown', (e) => {
        const img = e.target.closest('[data-viewer-img]');
        if (!img || zoom <= 1) return;
        arrastando = true;
        arrastoInicioX = e.clientX - panX;
        arrastoInicioY = e.clientY - panY;
    });
    document.addEventListener('mousemove', (e) => {
        if (!arrastando) return;
        panX = e.clientX - arrastoInicioX;
        panY = e.clientY - arrastoInicioY;
        _aplicarTransform();
    });
    document.addEventListener('mouseup', () => { arrastando = false; });
    document.addEventListener('touchstart', (e) => {
        const img = e.target.closest('[data-viewer-img]');
        if (!img || zoom <= 1 || !e.touches[0]) return;
        arrastando = true;
        arrastoInicioX = e.touches[0].clientX - panX;
        arrastoInicioY = e.touches[0].clientY - panY;
    }, { passive: true });
    document.addEventListener('touchmove', (e) => {
        if (!arrastando || !e.touches[0]) return;
        panX = e.touches[0].clientX - arrastoInicioX;
        panY = e.touches[0].clientY - arrastoInicioY;
        _aplicarTransform();
    }, { passive: true });
    document.addEventListener('touchend', () => { arrastando = false; });

    // ── Teclado (navegação + fechar + reset de zoom + focus trap) ───────────

    document.addEventListener('keydown', (e) => {
        if (!_estaAberto()) return;
        if (e.key === 'Escape') { fechar(); return; }
        // Sliders de brilho/contraste e o tocador de vídeo usam as setas nativamente — não sequestrar
        // a navegação de imagem/zoom quando o foco está neles.
        if (e.target.matches('input, video, [contenteditable]')) {
            if (e.key === 'Tab') { /* segue para o focus trap abaixo */ } else { return; }
        }
        if (e.key === 'ArrowLeft') { _irPara(indiceAtual - 1); return; }
        if (e.key === 'ArrowRight') { _irPara(indiceAtual + 1); return; }
        if (e.key === 'Home') { _irPara(0); return; }
        if (e.key === 'End') { _irPara(imagens.length - 1); return; }
        if (e.key === '0') { _zoomPara(1); return; }
        if (e.key === 'Tab') {
            const viewer = _viewer();
            if (!viewer) return;
            const focaveis = Array.from(
                viewer.querySelectorAll('button:not([disabled]), a[href], input, iframe')
            ).filter((el) => !el.closest('.d-none'));
            if (!focaveis.length) return;
            const primeiro = focaveis[0];
            const ultimo = focaveis[focaveis.length - 1];
            if (e.shiftKey && document.activeElement === primeiro) {
                e.preventDefault();
                ultimo.focus();
            } else if (!e.shiftKey && document.activeElement === ultimo) {
                e.preventDefault();
                primeiro.focus();
            }
        }
    });

    QiON.GaleriaViewer = { abrir, fechar };
}());
