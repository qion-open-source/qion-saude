import http from 'k6/http';
import { check, sleep } from 'k6';

// D5a #4 — rajada de 30 tentativas/min de um IP. Contra o edge (Cloudflare), valida o
// rate limit da Fase 4 (10º+ retorna 429 conforme docs/runbook_perf_fase4_cloudflare.md,
// ajustado ao limite real do plano — ver docs/baseline_performance.md §7). Rodado direto
// no origin (bypassando Cloudflare via --resolve), valida que bcrypt em threadpool não
// derruba a aplicação sob rajada.
const BASE_URL = __ENV.K6_BASE_URL;
if (!BASE_URL) {
  throw new Error('K6_BASE_URL obrigatória — nunca apontar para produção por padrão');
}

export const options = {
  scenarios: {
    login_burst: {
      executor: 'constant-arrival-rate',
      rate: 30,
      timeUnit: '1m',
      duration: '2m',
      preAllocatedVUs: 10,
      maxVUs: 30,
    },
  },
};

export default function () {
  const res = http.post(`${BASE_URL}/identity/login`, {
    email: 'usuario-inexistente@k6.local',
    senha: 'senha-errada-de-proposito',
  });
  check(res, {
    '401 (credenciais inválidas, origin) ou 429 (rate limit, via edge)': (r) =>
      [401, 429].includes(r.status),
  });
  sleep(1);
}
