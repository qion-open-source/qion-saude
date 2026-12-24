# Runbook — Fase 0: Baseline de Performance (pré-otimização)

> Fase 0 do `docs/archive/plano_auditoria_performance.md`. **Operacional — sem mudanças de código.**
> Executar contra o ambiente beta (`app.qion.site`) ANTES de qualquer fase de otimização.
> Resultado: preencher `docs/baseline_performance.md` (criar a partir do modelo da §5).

## 1. Pré-requisito único (edição manual no VPS)

O access log do nginx precisa registrar o tempo de resposta. No VPS, editar
`/etc/nginx/nginx.conf` (bloco `http`):

```nginx
log_format qion_timing '$remote_addr [$time_local] "$request" $status '
                       '$body_bytes_sent rt=$request_time urt=$upstream_response_time';
access_log /var/log/nginx/qion_timing.log qion_timing;
```

`nginx -t && systemctl reload nginx`. (A Fase 3 versiona isso em `deploy/nginx-http.conf`.)

## 2. Latência por rota (após ≥ 1 dia útil de uso beta)

```bash
# Top 10 rotas por volume, com p50/p95/p99 de $request_time
awk -F'rt=' '{split($2,a," "); print a[1], $0}' /var/log/nginx/qion_timing.log | \
  grep -oP '"(GET|POST) [^ ?]+' | sort | uniq -c | sort -rn | head -10
# p95 por rota (exemplo para /atendimento):
grep '"GET /atendimento' /var/log/nginx/qion_timing.log | grep -oP ' rt=\K[0-9.]+' | \
  sort -n | awk '{a[NR]=$1} END {print "p50="a[int(NR*.5)], "p95="a[int(NR*.95)], "p99="a[int(NR*.99)]}'
```

Registrar as 10 rotas mais usadas + login + agenda (`/atendimento`, `/atendimento/eventos`).

## 3. TTFB Brasil → NYC1 (com e sem Cloudflare)

De uma máquina no Brasil:

```bash
# Via Cloudflare (produção normal)
curl -o /dev/null -s -w "dns=%{time_namelookup} tls=%{time_appconnect} ttfb=%{time_starttransfer} total=%{time_total}\n" https://app.qion.site/identity/login
# Direto no origin (adicionar entrada em /etc/hosts apontando app.qion.site → IP do droplet)
# Repetir 5× cada e anotar mediana.
```

## 4. Operações pesadas e recursos

```bash
# Tempo de geração de PDF (usuário real: imprimir um documento 3× e anotar; ou no VPS:)
journalctl -u qion --since today | grep "Impressão gerada"
# RSS/CPU do processo em uso normal (anotar 3 medições em horários distintos)
systemctl status qion | grep Memory; ps -o rss=,pcpu= -p $(pgrep -f "uvicorn app.main")
# Banco: tamanho, integridade, contagens
ls -lh /var/qion/data/qion.db*
sqlite3 /var/qion/data/qion.db "PRAGMA integrity_check; SELECT 'agendamentos', COUNT(*) FROM agendamentos UNION ALL SELECT 'documentos', COUNT(*) FROM documentos UNION ALL SELECT 'mensagem_fila', COUNT(*) FROM mensagem_fila UNION ALL SELECT 'log_auditoria', COUNT(*) FROM log_auditoria;"
```

Gráficos DigitalOcean (Droplet → Graphs): anotar CPU %, RAM %, disco IOPS na última semana.

## 5. Modelo de `docs/baseline_performance.md`

| Métrica | Valor | Data/condição |
|---|---|---|
| p50 / p95 / p99 — `/atendimento` | | |
| p50 / p95 / p99 — `/atendimento/eventos` | | |
| p50 / p95 / p99 — top-10 demais rotas | | |
| TTFB BR via Cloudflare / direto origin (mediana) | | |
| Tempo de geração de PDF (1º da sessão / subsequentes) | | |
| RSS uvicorn (repouso / após 3 PDFs) | | |
| CPU % média / pico semanal | | |
| Tamanho qion.db + WAL; integrity_check | | |
| Cache HIT ratio Cloudflare (painel → Caching) | | |

**Critério de saída:** tabela preenchida e commitada. Toda fase seguinte re-mede as linhas
que afeta e registra o delta na mesma tabela (coluna nova por fase).
