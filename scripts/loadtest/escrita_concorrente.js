import http from 'k6/http';
import { check, sleep } from 'k6';
import { BASE_URL, garantirLogin } from './common.js';

// D5a #2 — 10 VUs criando/remarcando agendamentos: valida busy_timeout/WAL da Fase 1.
// Meta: zero "database is locked". Conflito de horário (409/422) é resultado esperado
// sob concorrência real, não uma falha do teste — só "database is locked" é falha.
const PACIENTE_ID = __ENV.K6_PACIENTE_ID || '1';

export const options = {
  vus: 10,
  duration: '5m',
  thresholds: {
    http_req_duration: ['p(95)<600'],
    checks: ['rate==1.0'],
  },
};

export default function () {
  garantirLogin();

  const offsetHoras = Math.floor(Math.random() * 24 * 30); // espalha no próximo mês
  const inicio = new Date(Date.now() + offsetHoras * 3600 * 1000);
  const fim = new Date(inicio.getTime() + 30 * 60 * 1000);

  const res = http.post(
    `${BASE_URL}/atendimento/novo`,
    {
      tipo: 'atendimento',
      data_hora_inicio: inicio.toISOString().slice(0, 19),
      data_hora_fim: fim.toISOString().slice(0, 19),
      paciente_id: PACIENTE_ID,
      observacoes: `k6 escrita_concorrente VU=${__VU} iter=${__ITER}`,
    },
    { redirects: 0 }
  );

  check(res, {
    'sucesso (303) ou conflito esperado sob concorrência (409/422)': (r) =>
      [303, 409, 422].includes(r.status),
    'sem "database is locked"': (r) => !String(r.body).toLowerCase().includes('database is locked'),
  });

  sleep(1);
}
