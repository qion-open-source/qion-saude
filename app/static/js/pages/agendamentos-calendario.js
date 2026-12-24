(function () {
    'use strict';

    const dados = JSON.parse(document.getElementById('dados-agendamentos-calendario').textContent);
    const DATA_INICIAL = dados.data_atual;
    const VIEW_MAP = { dia: 'timeGridDay', semana: 'timeGridWeek', mes: 'dayGridMonth' };
    const IS_MOBILE = window.matchMedia('(max-width: 768px)').matches;
    const IS_TOUCH = window.matchMedia('(pointer: coarse)').matches;
    // Mobile: Dia é a única view permitida (Semana/Mês proibidas) — força incondicionalmente,
    // mesmo quando a URL de retorno (ex.: "← Voltar" de detalhes.html, redirects pós-salvar/
    // status) carrega view=semana explícito.
    const viewInicial = IS_MOBILE ? 'timeGridDay' : (VIEW_MAP[dados.view] || 'timeGridWeek');
    // duracao_padrao_minutos por dia_semana (1=Dom…7=Sáb); fallback 30 min
    const DURACAO_POR_DIA = dados.duracao_por_dia;
    const USUARIO_ID_AGENDA = dados.profissional_ativo_id;

    const _focusId = new URLSearchParams(location.search).get('focus');
    let _focused = false;

    function _aplicarFoco() {
        if (_focused || !_focusId) return;
        const el = document.getElementById(_focusId);
        if (!el) return;
        _focused = true;
        el.scrollIntoView({ behavior: 'smooth', block: 'center' });
        el.classList.add('ag-highlight');
        el.addEventListener('animationend', () => el.classList.remove('ag-highlight'), { once: true });
        const url = new URL(location.href);
        url.searchParams.delete('focus');
        history.replaceState(null, '', url.toString());
    }

    let miniCal;
    let viewStart = null, viewEnd = null;

    function mostrarToast(msg, tipo) {
        const t = document.getElementById('toast-dnd');
        t.textContent = msg;
        t.className = `toast-dnd toast-dnd-${tipo}`;
        t.style.display = 'block';
        setTimeout(() => t.style.display = 'none', 2000);
    }

    // Mobile: tocar um dia no mini-cal navega o calendário principal e rola a
    // página até ele (scroll-margin-top em #fc-container compensa a top bar
    // fixa + o cabeçalho sticky da agenda — ver calendar.css).
    function _rolarAteCalendario() {
        if (!IS_MOBILE) return;
        const reduzido = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        document.getElementById('fc-container').scrollIntoView({ block: 'start', behavior: reduzido ? 'auto' : 'smooth' });
    }

    const cal = new FullCalendar.Calendar(document.getElementById('fc-container'), {
        locale: 'pt-br',
        initialView: viewInicial,
        initialDate: DATA_INICIAL,
        customButtons: {
            hoje: {
                text: 'Hoje',
                click: function () {
                    cal.today();
                    miniCal.today();
                },
            },
        },
        headerToolbar: IS_MOBILE ? {
            left:   'prev,next hoje',
            center: 'title',
            right:  '',
        } : {
            left:   'prev,next hoje',
            center: 'title',
            right:  'timeGridDay,timeGridWeek,dayGridMonth',
        },
        buttonText: { day: 'Dia', week: 'Semana', month: 'Mês' },
        slotMinTime: '07:00:00',
        slotMaxTime: '19:00:00',
        slotDuration: '00:15:00',
        slotLabelInterval: '01:00:00',
        allDaySlot: false,
        height: IS_MOBILE ? 'auto' : undefined,
        nowIndicator: true,
        editable: !IS_TOUCH,
        eventStartEditable: !IS_TOUCH,
        eventDurationEditable: !IS_TOUCH,
        displayEventEnd: false,

        // Fonte 1 — agendamentos (eventos normais com cores por status)
        eventSources: [
            {
                events: function (info, successCallback, failureCallback) {
                    fetch('/atendimento/eventos?start=' + info.startStr + '&end=' + info.endStr + '&usuario_id_agenda=' + USUARIO_ID_AGENDA)
                        .then(async r => {
                            if (!r.ok) {
                                QiON.UI.showToast(await QiON.UI.mensagemErro(r, 'Não foi possível carregar os agendamentos.'), 'error');
                                throw new Error(r.status);
                            }
                            return r.json();
                        })
                        .then(successCallback)
                        .catch(failureCallback);
                },
            },
            // Fonte 2 — fundo: expediente (verde) e feriados (vermelho)
            {
                events: function (info, successCallback, failureCallback) {
                    fetch('/atendimento/fundo-eventos?start=' + info.startStr + '&end=' + info.endStr + '&usuario_id_agenda=' + USUARIO_ID_AGENDA)
                        .then(async r => {
                            if (!r.ok) {
                                QiON.UI.showToast(await QiON.UI.mensagemErro(r, 'Não foi possível carregar o expediente e os feriados.'), 'error');
                                throw new Error(r.status);
                            }
                            return r.json();
                        })
                        .then(successCallback)
                        .catch(failureCallback);
                },
            },
        ],

        // Oculta eventos da faixa anterior enquanto a nova faixa é buscada (evita flicker na navegação)
        loading: function (isLoading) {
            document.getElementById('fc-container').classList.toggle('is-loading', isLoading);
        },

        // Clique ou toque em slot vazio → abre formulário de novo agendamento pré-preenchido
        dateClick: function (info) {
            const inicio = info.dateStr.replace('Z', '').slice(0, 16);
            const [d, t] = inicio.split('T');
            const [h, m] = t.split(':').map(Number);
            // info.date já está em horário local — evita o UTC-midnight off-by-one de new Date("YYYY-MM-DD")
            const diaSemana = info.date.getDay() + 1;
            const duracao = DURACAO_POR_DIA[diaSemana] || 30;
            const fimMin = h * 60 + m + duracao;
            const fimStr = d + 'T' + String(Math.floor(fimMin / 60)).padStart(2, '0') + ':' + String(fimMin % 60).padStart(2, '0');
            window.location = '/atendimento/novo?usuario_id_responsavel=' + USUARIO_ID_AGENDA + '&inicio=' + inicio + '&fim=' + fimStr;
        },

        // Clique em evento → vai para página de detalhes
        eventClick: function (info) {
            info.jsEvent.preventDefault();
            const url = info.event.extendedProps.url;
            if (url) window.location = url;
        },

        // Drag-and-drop
        eventDrop: function (info) {
            const id     = info.event.id;
            const novoIni = info.event.startStr.replace('Z', '').slice(0, 16);
            const novoFim = info.event.endStr.replace('Z', '').slice(0, 16);

            fetch(QiON.constants.URL_ATENDIMENTO + '/' + id + '/mover', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ novo_inicio: novoIni, novo_fim: novoFim }),
            })
            .then(async r => {
                if (!r.ok || r.redirected) {
                    info.revert();
                    mostrarToast(await QiON.UI.mensagemErro(r, 'Não foi possível mover o agendamento.'), 'erro');
                    return;
                }
                mostrarToast('Agendamento movido com sucesso.', 'sucesso');
            })
            .catch(() => {
                info.revert();
                mostrarToast('Erro de comunicação. Tente novamente.', 'erro');
            });
        },

        // Resize (altera data_hora_fim)
        eventResize: function (info) {
            const id     = info.event.id;
            const novoIni = info.event.startStr.replace('Z', '').slice(0, 16);
            const novoFim = info.event.endStr.replace('Z', '').slice(0, 16);

            fetch(QiON.constants.URL_ATENDIMENTO + '/' + id + '/mover', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ novo_inicio: novoIni, novo_fim: novoFim }),
            })
            .then(async r => {
                if (!r.ok || r.redirected) {
                    info.revert();
                    mostrarToast(await QiON.UI.mensagemErro(r, 'Não foi possível mudar a duração do agendamento.'), 'erro');
                }
            })
            .catch(() => {
                info.revert();
                mostrarToast('Erro de comunicação. Tente novamente.', 'erro');
            });
        },

        // Sincroniza mini calendário com o período visível
        datesSet: function (info) {
            viewStart = info.start;
            viewEnd   = info.end;
            if (miniCal) miniCal.gotoDate(info.start);
        },

        // Injeta id estável em cada card para permitir foco pós-redirect
        eventDidMount: function (info) {
            info.el.id = 'ag-' + info.event.id;
        },

        // Dispara após todos os eventos serem renderizados — momento seguro para o scroll
        eventsSet: function () {
            _aplicarFoco();
        },
    });

    miniCal = new FullCalendar.Calendar(document.getElementById('mini-cal'), {
        locale: 'pt-br',
        initialView: 'dayGridMonth',
        initialDate: DATA_INICIAL,
        headerToolbar: { left: 'prev', center: 'title', right: 'next' },
        height: 'auto',
        fixedWeekCount: false,
        showNonCurrentDates: false,
        events: [],
        dayCellClassNames: function (arg) {
            if (viewStart && viewEnd && arg.date >= viewStart && arg.date < viewEnd) {
                return ['mini-cal-in-view'];
            }
            return [];
        },
        dateClick: function (info) {
            cal.gotoDate(info.date);
            _rolarAteCalendario();
        },
    });

    cal.render();
    miniCal.render();
})();
