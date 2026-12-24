import http from 'k6/http';
import { check, sleep } from 'k6';
import { BASE_URL, garantirLogin, hojeISO } from './common.js';

// D5a #1 — 15 VUs, 10 min: login 1x, depois loop agenda + listagens (leitura).
export const options = {
  vus: 15,
  duration: '10m',
  thresholds: {
    http_req_duration: ['p(95)<400'],
    checks: ['rate>0.99'],
  },
};

export default function () {
  garantirLogin();

  const hoje = hojeISO();
  const eventos = http.get(`${BASE_URL}/atendimento/eventos?start=${hoje}T00:00:00&end=${hoje}T23:59:59`);
  check(eventos, { 'eventos 200': (r) => r.status === 200 });
  sleep(1);

  const agenda = http.get(`${BASE_URL}/atendimento/`);
  check(agenda, { 'agenda 200': (r) => r.status === 200 });
  sleep(1);

  const lista = http.get(`${BASE_URL}/agendamentos/`);
  check(lista, { 'listagem de agendamentos 200': (r) => r.status === 200 });
  sleep(2);
}
