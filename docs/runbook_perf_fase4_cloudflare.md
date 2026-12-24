# Runbook — Fase 4: Cloudflare (cache de borda, WAF e rate limiting)

> Fase 4 do `docs/archive/plano_auditoria_performance.md` (D6 confirmada). **Operacional — painel
> Cloudflare, sem código.** Pré-requisito: Fase 3 aplicada (gzip + immutable no origin).
> Plano Free cobre tudo abaixo, salvo indicação.

## 1. Cache de estáticos (Cache Rules)

**Caching → Cache Rules → Create rule** — `qion-static`:

* If: Hostname equals `app.qion.site` AND URI Path starts with `/static/`.
* Then: **Eligible for cache**; Edge TTL: **1 year** (respeitar o origin `immutable` da
  Fase 3); Browser TTL: Respect origin.
* A query string `?v=` participa da cache key por padrão (Standard) — é o comportamento
  desejado com o cache-busting do app. Não customizar a cache key.

**Regra 2 — `qion-bypass`** (acima da anterior na ordem):

* If: URI Path equals `/sw.js` OR URI Path starts with `/identity/` OR `/whatsapp/webhook`.
* Then: **Bypass cache**.

> HTML/rotas dinâmicas não são cacheadas por padrão (sem extensão cacheável) — não criar
> regra de cache para elas. Minificação de borda: **não existe mais** (Auto Minify removido
> em 05/08/2024) — nada a configurar.

## 2. WAF e proteção

1. **Security → WAF → Managed rules:** confirmar **Cloudflare Managed Ruleset** e
   **OWASP Core** ativos (free: Free Managed Ruleset ativo por padrão — manter).
2. **Security → Bots:** ativar **Bot Fight Mode**.
3. **Security → Settings:** Security Level *Medium*; Challenge Passage 30 min.
4. **Rate limiting** (Security → WAF → Rate limiting rules — 1 regra no Free):
   * `qion-login-bruteforce`: If URI Path equals `/identity/login` AND Method POST →
     **2 requisições / 10 s por IP** → Block por 10 s (o plano Free só aceita
     `period=10s` com `mitigation_timeout` igual ao `period` — ver
     `docs/baseline_performance.md`).
   * Webhook WhatsApp: já protegido por HMAC na aplicação (v1.32.2). Se houver flood
     observado nos logs, mover a regra única do Free para o webhook exige upgrade — decidir
     com telemetria (D6: escopo inicial é só login).
5. **SSL/TLS:** confirmar **Full (strict)** (já configurado no deploy beta) e
   **Always Use HTTPS** ativo.

## 3. Validação (registrar em `docs/baseline_performance.md`)

```bash
# HIT de cache (repetir 2×; 2ª deve retornar cf-cache-status: HIT)
curl -sI https://app.qion.site/static/css/tokens.css?v=teste | grep -i "cf-cache-status\|cache-control"
# sw.js nunca HIT
curl -sI https://app.qion.site/sw.js | grep -i cf-cache-status   # esperado: BYPASS/DYNAMIC
# Rate limit: 3 POSTs de login em 10 s → 3º responde 429
# Painel Caching → Overview após 24-48h: HIT ratio alvo > 90% em /static/*
```

## 4. Latência dinâmica (decisão pós-medição)

Comparar TTFB dinâmico via Cloudflare vs direto (baseline Fase 0). Argo Smart Routing
(pago) **só** se o p95 dinâmico BR for inaceitável após as Fases 2–3 — anotar números e
decidir explicitamente; não ativar por precaução.

**Critério de saída:** HIT ratio > 90% em estáticos; 429 comprovado no login; checklist WAF
aplicado; números registrados no baseline.
