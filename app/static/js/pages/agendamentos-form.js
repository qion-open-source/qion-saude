(function () {
    'use strict';

    const dados = JSON.parse(document.getElementById('dados-agendamentos-form').textContent);
    const radios   = document.querySelectorAll('input[name="tipo"]');
    const blocoPac = document.getElementById('bloco-paciente');
    const blocoSv  = document.getElementById('bloco-servicos');
    const blocoOp  = document.getElementById('bloco-operadora');
    const labelObs = document.getElementById('label-observacoes');
    const pacHid   = document.getElementById('paciente_id');

    // Permissões vindas do servidor
    const CD = dados.campos_disabled;

    function aplicarTipo(tipo) {
        const ehAtend = tipo === 'atendimento';
        if (blocoPac) blocoPac.style.display = ehAtend ? '' : 'none';
        if (blocoSv)  blocoSv.style.display  = ehAtend ? '' : 'none';
        if (blocoOp)  blocoOp.style.display  = ehAtend ? '' : 'none';
        if (labelObs) {
            labelObs.textContent = ehAtend ? 'Observações' : 'Descrição';
            labelObs.classList.toggle('required', !ehAtend);
        }
        if (!ehAtend && pacHid) pacHid.value = '';
    }

    // Estado inicial
    const tipoAtual = document.querySelector('input[name="tipo"]:checked');
    if (tipoAtual) aplicarTipo(tipoAtual.value);

    // Só conecta listener de tipo se o campo não estiver bloqueado
    if (!CD.tipo) {
        radios.forEach(r => r.addEventListener('change', () => aplicarTipo(r.value)));
    }

    // ── Autocomplete de paciente ────────────────────────────────────────────
    const buscaInput = document.getElementById('paciente-busca');
    const sugestoes  = document.getElementById('paciente-sugestoes');
    let timer;
    let _buscaCtrl;

    if (buscaInput && sugestoes && !CD.paciente) {
        buscaInput.addEventListener('input', function () {
            clearTimeout(timer);
            if (_buscaCtrl) _buscaCtrl.abort();
            const q = this.value.trim();
            if (q.length < 2) { sugestoes.innerHTML = ''; return; }
            timer = setTimeout(() => {
                _buscaCtrl = new AbortController();
                fetch(QiON.constants.URL_ATENDIMENTO_PACIENTES_BUSCAR, {
                    method: 'POST', body: new URLSearchParams({ q }), signal: _buscaCtrl.signal,
                })
                    .then(r => { if (!r.ok) return []; return r.json(); })  // noqa: J15 — busca enquanto digita, sem aviso a cada tecla
                    .then(lista => {
                        if (!lista.length) { sugestoes.innerHTML = ''; return; }
                        sugestoes.innerHTML = `<ul class="suggestions">
                            ${lista.map(p => `
                                <li data-id="${p.id}" data-nome="${escapeHtml(p.nome)}">
                                    ${escapeHtml(p.nome)}${p.cpf ? ' — ' + escapeHtml(p.cpf) : ''}
                                </li>`).join('')}
                            </ul>`;
                        sugestoes.querySelectorAll('li').forEach(li => {
                            li.addEventListener('mousedown', function (e) {
                                e.preventDefault();
                                document.getElementById('paciente_id').value = this.dataset.id;
                                buscaInput.value = this.dataset.nome;
                                sugestoes.innerHTML = '';
                            });
                        });
                    })
                    .catch(e => { if (e.name !== QiON.constants.ERRO_ABORT) throw e; });
            }, 250);
        });
        buscaInput.addEventListener('blur', () => setTimeout(() => sugestoes.innerHTML = '', 200));
    }

    // ── Autocomplete de profissional responsável ────────────────────────────
    const profBuscaInput = document.getElementById('profissional-busca');
    const profSugestoes  = document.getElementById('profissional-sugestoes');
    let profTimer;
    let _profBuscaCtrl;

    if (profBuscaInput && profSugestoes) {
        profBuscaInput.addEventListener('input', function () {
            clearTimeout(profTimer);
            if (_profBuscaCtrl) _profBuscaCtrl.abort();
            const q = this.value.trim();
            if (q.length < 2) { profSugestoes.innerHTML = ''; return; }
            profTimer = setTimeout(() => {
                _profBuscaCtrl = new AbortController();
                fetch('/atendimento/profissionais/buscar?q=' + encodeURIComponent(q), { signal: _profBuscaCtrl.signal })
                    .then(r => { if (!r.ok) return []; return r.json(); })  // noqa: J15 — busca enquanto digita, sem aviso a cada tecla
                    .then(lista => {
                        if (!lista.length) { profSugestoes.innerHTML = ''; return; }
                        profSugestoes.innerHTML = `<ul class="suggestions">
                            ${lista.map(p => `
                                <li data-id="${p.id}" data-nome="${escapeHtml(p.nome)}${p.identidade ? ' — ' + escapeHtml(p.identidade) : ''}">
                                    ${escapeHtml(p.nome)}${p.identidade ? ' — ' + escapeHtml(p.identidade) : ''}
                                </li>`).join('')}
                            </ul>`;
                        profSugestoes.querySelectorAll('li').forEach(li => {
                            li.addEventListener('mousedown', function (e) {
                                e.preventDefault();
                                document.getElementById('usuario_id_responsavel').value = this.dataset.id;
                                profBuscaInput.value = this.dataset.nome;
                                profSugestoes.innerHTML = '';
                            });
                        });
                    })
                    .catch(e => { if (e.name !== QiON.constants.ERRO_ABORT) throw e; });
            }, 250);
        });
        profBuscaInput.addEventListener('blur', () => setTimeout(() => profSugestoes.innerHTML = '', 200));
    }

    // ── Autocomplete de operadora ────────────────────────────────────────────
    const opBuscaInput = document.getElementById('operadora-busca');
    const opSugestoes   = document.getElementById('operadora-sugestoes');
    let opTimer;
    let _opBuscaCtrl;

    if (opBuscaInput && opSugestoes) {
        opBuscaInput.addEventListener('input', function () {
            clearTimeout(opTimer);
            if (_opBuscaCtrl) _opBuscaCtrl.abort();
            const q = this.value.trim();
            if (q.length < 2) { opSugestoes.innerHTML = ''; return; }
            opTimer = setTimeout(() => {
                _opBuscaCtrl = new AbortController();
                fetch('/atendimento/operadoras/buscar?q=' + encodeURIComponent(q), { signal: _opBuscaCtrl.signal })
                    .then(r => { if (!r.ok) return []; return r.json(); })  // noqa: J15 — busca enquanto digita, sem aviso a cada tecla
                    .then(lista => {
                        if (!lista.length) { opSugestoes.innerHTML = ''; return; }
                        opSugestoes.innerHTML = `<ul class="suggestions">
                            ${lista.map(o => `
                                <li data-id="${o.id}" data-nome="${escapeHtml(o.nome)}">
                                    ${escapeHtml(o.nome)}
                                </li>`).join('')}
                            </ul>`;
                        opSugestoes.querySelectorAll('li').forEach(li => {
                            li.addEventListener('mousedown', function (e) {
                                e.preventDefault();
                                document.getElementById('operadora_id').value = this.dataset.id;
                                opBuscaInput.value = this.dataset.nome;
                                opSugestoes.innerHTML = '';
                            });
                        });
                    })
                    .catch(e => { if (e.name !== QiON.constants.ERRO_ABORT) throw e; });
            }, 250);
        });
        opBuscaInput.addEventListener('blur', () => setTimeout(() => opSugestoes.innerHTML = '', 200));
    }

    // ── Auto-preenchimento de data_hora_fim ─────────────────────────────
    if (!CD.inicio) {
        const DURACAO_POR_DIA = dados.duracao_por_dia;
        const inpInicio = document.getElementById('data_hora_inicio');
        const inpFim    = document.getElementById('data_hora_fim');
        const errFim    = inpFim ? inpFim.closest('.form-group').querySelector('.error-msg') : null;

        function validarIntervalo() {
            if (!inpInicio || !inpFim || !inpInicio.value || !inpFim.value) return;
            const ok = new Date(inpFim.value) > new Date(inpInicio.value);
            if (errFim) errFim.textContent = ok ? '' : 'Fim deve ser posterior ao início';
            inpFim.setCustomValidity(ok ? '' : 'Fim deve ser posterior ao início');
        }

        if (inpInicio) {
            inpInicio.addEventListener('change', function () {
                const val = this.value;
                if (!val) return;
                const dt = new Date(val);
                const diaSemana = dt.getDay() + 1;  // 1=Dom…7=Sáb
                const duracao = DURACAO_POR_DIA[diaSemana] ?? 30;
                const fimDate = new Date(dt.getTime() + duracao * 60000);
                const pad = n => String(n).padStart(2, '0');
                const fimStr = `${fimDate.getFullYear()}-${pad(fimDate.getMonth()+1)}-${pad(fimDate.getDate())}T${pad(fimDate.getHours())}:${pad(fimDate.getMinutes())}`;
                if (inpFim) inpFim.value = fimStr;
                validarIntervalo();
            });
        }
        if (inpFim) {
            inpFim.addEventListener('change', validarIntervalo);
        }
    }

    // ── Cadastro rápido de paciente ─────────────────────────────────────
    const btnNovoPac = document.getElementById('btn-novo-paciente');
    if (btnNovoPac) {
        btnNovoPac.addEventListener('click', () => {
            document.getElementById('modal-pac-erro').style.display = 'none';
            document.getElementById('form-novo-paciente').reset();
            abrirModal('modal-novo-paciente');
        });
    }

    const formNovoPac = document.getElementById('form-novo-paciente');
    if (formNovoPac) {
        function usarPaciente(pacienteId, nome) {
            document.getElementById('paciente_id').value = pacienteId;
            document.getElementById('paciente-busca').value = nome;
            document.getElementById('paciente-sugestoes').innerHTML = '';
            fecharModal('modal-novo-paciente');
        }
        QiON.CadastroRapidoPessoa.ligarEnvio(formNovoPac, {
            url: '/pacientes/novo-inline',
            erroId: 'modal-pac-erro',
            msgErro: 'Erro ao cadastrar paciente.',
            aoSucesso: (json) => usarPaciente(json.paciente_id, json.nome),
            aoUsar: (c) => usarPaciente(c.paciente_id, c.nome_completo),
        });
    }
})();
