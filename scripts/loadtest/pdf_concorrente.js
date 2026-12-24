import http from 'k6/http';
import { check, sleep } from 'k6';
import { BASE_URL, garantirLogin } from './common.js';

// D5a #3 — 2 VUs imprimindo documentos em loop + 5 VUs navegando: valida a Fase 2
// (run_in_threadpool no gerar_pdf). Meta: p95 de navegação degrada <=20% vs navegacao.js
// isolado (ajustar o threshold abaixo com o número real medido em runbook_loadtest.md).
const DOCUMENTO_ID = __ENV.K6_DOCUMENTO_ID;

export const options = {
  scenarios: {
    pdf: {
      executor: 'constant-vus',
      vus: 2,
      duration: '3m',
      exec: 'imprimirPdf',
    },
    navegacao: {
      executor: 'constant-vus',
      vus: 5,
      duration: '3m',
      exec: 'navegar',
    },
  },
  thresholds: {
    // baseline de navegacao.js (p95<400) * 1.2 — ajustar ao número real medido
    'http_req_duration{scenario:navegacao}': ['p(95)<480'],
    checks: ['rate>0.99'],
  },
};

export function imprimirPdf() {
  garantirLogin();
  if (!DOCUMENTO_ID) {
    throw new Error('K6_DOCUMENTO_ID obrigatória — id de um documento finalizado/assinado em staging');
  }
  const res = http.get(`${BASE_URL}/documentos/${DOCUMENTO_ID}/imprimir`);
  check(res, { 'pdf 200': (r) => r.status === 200 });
  sleep(1);
}

export function navegar() {
  garantirLogin();
  const res = http.get(`${BASE_URL}/atendimento/`);
  check(res, { 'agenda 200 durante PDF concorrente': (r) => r.status === 200 });
  sleep(1);
}
