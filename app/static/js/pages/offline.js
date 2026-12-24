(function () {
    'use strict';

    function fmtHora(iso) {
        if (!iso) return '';
        return new Date(iso).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
    }

    const STATUS_LABELS = {
        agendado:       'Agendado',
        confirmado:     'Confirmado',
        em_atendimento: 'Em atendimento',
        em_espera:      'Em espera',
        concluido:      'Concluído',
        faltou:         'Faltou',
        remarcado:      'Remarcado',
        desmarcado:     'Desmarcado',
        cancelado:      'Cancelado',
    };

    function statusBadge(s) {
        const label = QiON.Format.escapeHtml(STATUS_LABELS[s] || s);
        return `<span class="status-badge status-${QiON.Format.escapeHtml(s)}">${label}</span>`;
    }

    function renderAgenda(agenda) {
        const el = document.getElementById('agenda-container');
        if (!agenda.length) {
            el.innerHTML = '<p class="text-muted text-sm">Sem agenda em cache para hoje.</p>';
            return;
        }
        el.innerHTML = agenda.map(a =>
            `<div class="offline-item">`
            + `<div><div class="fw-medium">${QiON.Format.escapeHtml(a.paciente_nome || '—')}</div>`
            + `<div class="text-muted text-sm text-nowrap">${fmtHora(a.data_hora_inicio)} – ${fmtHora(a.data_hora_fim)}</div></div>`
            + statusBadge(a.status)
            + `</div>`
        ).join('');
    }

    function renderPacientes(pacientes) {
        const el = document.getElementById('pacientes-container');
        if (!pacientes.length) {
            el.innerHTML = '<p class="text-muted text-sm">Sem pacientes em cache.</p>';
            return;
        }
        const lista = pacientes.slice(0, 20);
        el.innerHTML = lista.map(p =>
            `<div class="offline-item">`
            + `<div class="fw-medium">${QiON.Format.escapeHtml(p.nome_completo)}</div>`
            + `<div class="text-muted text-sm text-nowrap">${QiON.Format.escapeHtml(QiON.Format.fmtTelefone(p.telefone))}</div>`
            + `</div>`
        ).join('');
        if (pacientes.length > 20) {
            el.innerHTML += `<p class="text-muted text-sm mt-2">+ ${pacientes.length - 20} pacientes no sistema</p>`;
        }
    }

    try {
        Promise.all([
            window.qionOffline.lerStore('agenda'),
            window.qionOffline.lerStore('pacientes'),
            window.qionOffline.lerMeta('ultima_sync'),
        ]).then(([agenda, pacientes, ultimaSync]) => {
            renderAgenda(agenda);
            renderPacientes(pacientes);
            if (ultimaSync) {
                document.getElementById('sync-info').textContent =
                    'Cache atualizado em ' + new Date(ultimaSync).toLocaleString('pt-BR');
            }
        });
    } catch (err) {
        console.warn('[QiON offline] Inicialização de cache falhou:', err);
    }

    window.addEventListener('online', () => {
        window.location.href = QiON.constants.URL_ATENDIMENTO;
    });

    let _pingOkCount = 0;
    (function pollServidor() {
        setTimeout(() => {
            if (document.visibilityState !== 'visible') {
                pollServidor();
                return;
            }
            fetch('/api/ping').then(r => {
                if (r.ok) {
                    _pingOkCount++;
                    if (_pingOkCount >= 2) {
                        window.location.href = QiON.constants.URL_ATENDIMENTO;
                    } else {
                        pollServidor();
                    }
                } else {
                    _pingOkCount = 0;
                    pollServidor();
                }
            }).catch(() => {
                _pingOkCount = 0;
                pollServidor();
            });
        }, 1000);
    }());
}());
