# Runbook — Execução de Testes de Carga (k6)

> Fase 5 do `docs/archive/plano_auditoria_performance.md` (D5d). Pré-requisito: Fases 1-3 aplicadas
> no ambiente de staging. **Nunca rodar contra produção** — ver guardrails em
> `scripts/loadtest/README.md`.

## 1. Provisionar o staging

Reusar `deploy/provisionar_cliente.py` para criar uma Droplet dedicada a testes, idêntica
ao perfil de produção (mesma imagem-base/golden image de `docs/runbook_deploy_multicliente.md`):

```bash
python deploy/provisionar_cliente.py \
    --slug loadtest \
    --dominio staging.qion.site \
    --release-tag <tag atual> \
    --snapshot-id <snapshot da golden image>
```

Se Cloudflare for SaaS não estiver disponível para Custom Hostname (ver
`docs/baseline_performance.md` §7 — achado de cota), apontar `staging.qion.site` via A
record direto para o IP da Droplet, sem passar pelo Cloudflare (o cenário de carga testa o
origin, não o edge — exceto `login_burst.js`, que pode rodar tanto direto no origin quanto
via Cloudflare para comparar).

## 2. Semear dados sintéticos

Criar via `/identity/setup` um usuário administrador de staging (credenciais para
`K6_USER`/`K6_PASS`), com o código de primeiro acesso que o `deploy/provisionar_cliente.py`
mostra só no resumo final (linha `Código de primeiro acesso`; sem ele, o `/identity/setup`
responde 403), e, por esse usuário, ao menos:
- 1 paciente ativo (anotar o `id` para `K6_PACIENTE_ID`).
- 1 documento finalizado ou assinado (anotar o `id` para `K6_DOCUMENTO_ID` — necessário
  para `pdf_concorrente.js`).
- Alguns agendamentos existentes, para a listagem de `navegacao.js` não rodar vazia.

## 3. Ordem de execução recomendada

1. `navegacao.js` — estabelece o baseline de leitura isolado.
2. `escrita_concorrente.js` — valida zero `database is locked`.
3. `pdf_concorrente.js` — usa o p95 do passo 1 para ajustar o threshold (`http_req_duration{scenario:navegacao}`) antes de rodar; documentar o ajuste feito.
4. `login_burst.js` — rodar 1x direto no origin (via `--resolve` ou DNS interno) e 1x via Cloudflare, para comparar bcrypt-em-threadpool vs. rate limit do edge.
5. `stress.js` — por último (gera carga alta); só relatório, sem threshold.

```bash
export K6_BASE_URL=https://staging.qion.site
export K6_USER=... K6_PASS=...

mkdir -p docs/loadtest/resultados
k6 run --summary-export docs/loadtest/resultados/navegacao.json scripts/loadtest/navegacao.js
k6 run --summary-export docs/loadtest/resultados/escrita_concorrente.json scripts/loadtest/escrita_concorrente.js
k6 run --env K6_DOCUMENTO_ID=<id> --summary-export docs/loadtest/resultados/pdf_concorrente.json scripts/loadtest/pdf_concorrente.js
k6 run --summary-export docs/loadtest/resultados/login_burst.json scripts/loadtest/login_burst.js
k6 run --summary-export docs/loadtest/resultados/stress.json scripts/loadtest/stress.js
```

## 4. Atualizar o baseline

Copiar os números relevantes (p95 por cenário, taxa de `checks`, VUs no ponto de
saturação) para `docs/baseline_performance.md`, numa seção "Fase 5 — Testes de carga",
seguindo o mesmo formato das fases anteriores (métrica / valor / condição).

## 5. Critério de saída

- [ ] 5 cenários executados contra staging, resultados em `docs/loadtest/resultados/`.
- [ ] Threshold de `pdf_concorrente.js` ajustado ao baseline real (não ao chute de `<480ms`).
- [ ] Zero `database is locked` em `escrita_concorrente.js`.
- [ ] Ponto de saturação de `stress.js` documentado no baseline.
- [ ] Descomissionar a Droplet de staging ao final (`doctl compute droplet delete <id>`), a
      menos que vá ser reaproveitada para o próximo ciclo de testes.
