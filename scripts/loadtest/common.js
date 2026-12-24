import http from 'k6/http';
import { check } from 'k6';

// Nunca aponte para produção por padrão — K6_BASE_URL é obrigatória, sem fallback.
export const BASE_URL = __ENV.K6_BASE_URL;
if (!BASE_URL) {
  throw new Error(
    'K6_BASE_URL não definida. Ex.: K6_BASE_URL=https://staging.qion.site K6_USER=... K6_PASS=... k6 run navegacao.js'
  );
}

const EMAIL = __ENV.K6_USER;
const SENHA = __ENV.K6_PASS;

// Estado por VU — cada VU do k6 roda sua própria instância do módulo, então esta
// variável persiste entre iterações da mesma VU sem precisar de setup() por VU
// (k6 só expõe setup() global, não por VU).
let autenticado = false;

export function garantirLogin() {
  if (autenticado) return;
  if (!EMAIL || !SENHA) {
    throw new Error('K6_USER e K6_PASS são obrigatórias para autenticar — ver docs/runbook_loadtest.md');
  }
  const res = http.post(`${BASE_URL}/identity/login`, {
    email: EMAIL,
    senha: SENHA,
    lembrar_de_mim: '1',
  });
  const ok = check(res, {
    'login retornou 200 (pós-redirect para /atendimento)': (r) => r.status === 200,
  });
  if (!ok) {
    throw new Error(`Login falhou (status ${res.status}) — confirme K6_USER/K6_PASS no ambiente de staging`);
  }
  autenticado = true;
}

export function hojeISO() {
  return new Date().toISOString().slice(0, 10);
}
