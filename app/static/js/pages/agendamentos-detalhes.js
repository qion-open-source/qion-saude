(function () {
    'use strict';

    const dados = JSON.parse(document.getElementById('dados-agendamentos-detalhes').textContent);
    const _agId = dados.agendamento_id;

    document.body.addEventListener('fecharModalServico', () => fecharModal('modal-servico'));

    (function () {
        const btn = document.getElementById('btn-confirmar-reabrir-atendimento');
        if (!btn) return;
        btn.addEventListener('click', function () {
            fecharModal('modal-reabrir-atendimento');
            fetch(QiON.constants.URL_ATENDIMENTO + '/' + _agId + QiON.constants.URL_REABRIR_SUFIXO, { method: 'POST', redirect: 'follow' })
                .then(async resp => {
                    if (!resp.ok) {
                        const data = await resp.json().catch(() => ({}));
                        QiON.UI.showToast(data.erro || 'Erro ao reabrir atendimento', 'error');
                        return;
                    }
                    window.location.href = resp.url;
                })
                .catch(() => {
                    QiON.UI.showToast('Sem conexão com o servidor', 'error');
                });
        });
    })();

    (function () {
        const btnConfirmar = document.getElementById('btn-confirmar-remover-servico');
        if (!btnConfirmar) return;

        function confirmarRemoverServico(relId, descricao) {
            document.getElementById('remover-servico-desc').textContent = descricao;
            btnConfirmar.dataset.relId = relId;
            abrirModal('modal-remover-servico');
        }
        window.confirmarRemoverServico = confirmarRemoverServico;

        btnConfirmar.addEventListener('click', async function () {
            fecharModal('modal-remover-servico');
            let resp;
            try {
                resp = await fetch(QiON.constants.URL_ATENDIMENTO + '/' + _agId + '/servicos/' + this.dataset.relId + QiON.constants.URL_REMOVER_SUFIXO, { method: 'POST' });
            } catch {
                QiON.UI.showToast(QiON.constants.MSG_ERRO_CONEXAO, 'error');
                return;
            }
            if (!resp.ok || resp.redirected) {
                QiON.UI.showToast(await QiON.UI.mensagemErro(resp, 'Não foi possível remover o serviço.'), 'error');
                return;
            }
            const container = document.getElementById('servicos-container');
            container.innerHTML = await resp.text();
            htmx.process(container);
        });
    })();

    function reenviarMensagem(tipo) {
        fetch(QiON.constants.URL_ATENDIMENTO + '/' + _agId + '/reenviar', {
            method: 'POST',
            headers: {'Content-Type': 'application/x-www-form-urlencoded'},
            body: 'tipo_mensagem=' + tipo,
        })
        .then(async r => {
            if (!r.ok || r.redirected) {
                QiON.UI.showToast(await QiON.UI.mensagemErro(r, 'Não foi possível reenviar a mensagem.'), 'error');
                return;
            }
            QiON.UI.showToast('Mensagem enfileirada com sucesso.', 'success');
        })
        .catch(() => {
            QiON.UI.showToast(QiON.constants.MSG_ERRO_REDE, 'error');
        });
    }

    // Auto-preenche "Novo fim" com base na duração padrão do dia escolhido e avisa se fora do expediente
    (function () {
        const inicio = document.getElementById('remarcar-inicio');
        const fim = document.getElementById('remarcar-fim');
        if (!inicio || !fim) return;
        const duracaoPorDia = dados.duracao_por_dia;
        const horarioPorDia = dados.horario_expediente_por_dia;
        const errInicio = inicio.closest('.form-group').querySelector('.error-msg');

        function validarExpediente() {
            if (!inicio.value || !fim.value) {
                if (errInicio) errInicio.textContent = '';
                inicio.setCustomValidity('');
                return;
            }
            const diaSemana = new Date(inicio.value).getDay() + 1;  // JS: 0=Dom→1, 1=Seg→2, …, 6=Sáb→7
            const cfg = horarioPorDia[diaSemana];
            const horaIni = inicio.value.slice(11, 16);
            const horaFim = fim.value.slice(11, 16);
            const ok = !!cfg && cfg.hora_inicio <= horaIni && cfg.hora_fim >= horaFim;
            if (errInicio) errInicio.textContent = ok ? '' : 'Fora do expediente configurado';
            inicio.setCustomValidity(ok ? '' : 'Fora do expediente configurado');
        }

        inicio.addEventListener('change', function () {
            if (!this.value) {
                validarExpediente();
                return;
            }
            const dt = new Date(this.value);
            const diaSemana = dt.getDay() + 1;  // JS: 0=Dom→1, 1=Seg→2, …, 6=Sáb→7
            const duracao = duracaoPorDia[diaSemana] || 30;
            const dtFim = new Date(dt.getTime() + duracao * 60000);
            const pad = n => String(n).padStart(2, '0');
            fim.value = `${dtFim.getFullYear()}-${pad(dtFim.getMonth() + 1)}-${pad(dtFim.getDate())}T${pad(dtFim.getHours())}:${pad(dtFim.getMinutes())}`;
            validarExpediente();
        });
    })();

    // Autocomplete no modal de conversão compromisso → atendimento
    (function () {
        const busca = document.getElementById('conv-paciente-busca');
        const hidId = document.getElementById('conv-paciente-id');
        const sugs  = document.getElementById('conv-paciente-sugestoes');
        if (!busca) return;
        let timer;
        let _ctrl;
        busca.addEventListener('input', function () {
            clearTimeout(timer);
            if (_ctrl) _ctrl.abort();
            const q = this.value.trim();
            if (q.length < 2) { sugs.innerHTML = ''; return; }
            timer = setTimeout(() => {
                _ctrl = new AbortController();
                fetch(QiON.constants.URL_ATENDIMENTO_PACIENTES_BUSCAR, { method: 'POST', body: new URLSearchParams({ q }), signal: _ctrl.signal })
                    .then(r => { if (!r.ok) return []; return r.json(); })  // noqa: J15 — busca enquanto digita, sem aviso a cada tecla
                    .then(lista => {
                        if (!lista.length) { sugs.innerHTML = ''; return; }
                        sugs.innerHTML = `<ul class="suggestions">
                            ${lista.map(p => `<li data-id="${p.id}" data-nome="${escapeHtml(p.nome)}">
                                ${escapeHtml(p.nome)}${p.cpf ? ' — ' + escapeHtml(p.cpf) : ''}
                            </li>`).join('')}</ul>`;
                        sugs.querySelectorAll('li').forEach(li => {
                            li.addEventListener('mousedown', function (e) {
                                e.preventDefault();
                                hidId.value   = this.dataset.id;
                                busca.value   = this.dataset.nome;
                                sugs.innerHTML = '';
                            });
                        });
                    });
            }, 250);
        });
        busca.addEventListener('blur', () => setTimeout(() => sugs.innerHTML = '', 200));
    })();

    (function () {
        const btnConfirmar = document.getElementById('btn-confirmar-remover-anexo');
        if (!btnConfirmar) return;

        function confirmarRemoverAnexo(anexoId, nome) {
            document.getElementById('remover-anexo-nome').textContent = nome;
            btnConfirmar.dataset.anexoId = anexoId;
            abrirModal('modal-remover-anexo');
        }
        window.confirmarRemoverAnexo = confirmarRemoverAnexo;

        btnConfirmar.addEventListener('click', async function () {
            fecharModal('modal-remover-anexo');
            await htmx.ajax(
                'DELETE',
                QiON.constants.URL_ATENDIMENTO + '/' + _agId + '/anexos/' + this.dataset.anexoId,
                { target: '#anexos-container', swap: 'innerHTML' }
            );
        });
    })();

    window.reenviarMensagem = reenviarMensagem;
})();
