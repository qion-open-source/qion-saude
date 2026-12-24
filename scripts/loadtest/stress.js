import http from 'k6/http';
import { check } from 'k6';
import { BASE_URL, garantirLogin } from './common.js';

// D5c — ponto de saturação: ramping-vus 5->100. Só relatório (quantos VUs até p95>1s),
// sem threshold que falhe o run.
export const options = {
  scenarios: {
    stress: {
      executor: 'ramping-vus',
      startVUs: 5,
      stages: [
        { duration: '1m', target: 5 },
        { duration: '2m', target: 20 },
        { duration: '2m', target: 50 },
        { duration: '2m', target: 100 },
        { duration: '1m', target: 0 },
      ],
    },
  },
};

export default function () {
  garantirLogin();
  const res = http.get(`${BASE_URL}/atendimento/`);
  check(res, { '200': (r) => r.status === 200 });
}
