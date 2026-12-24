# Baseline de Performance (pré-otimização) — Fase 0

> Gerado conforme `docs/runbook_perf_fase0_baseline.md`. Ambiente: beta (`app.qion.site`,
> droplet `qion-app`, IP do Droplet (painel da DigitalOcean ou `deploy/listar_clientes_provedores.py`)). Coleta inicial em 2026-07-23/24 (ver ressalva abaixo).

## Achado que condiciona esta coleta

O banco de produção/beta (`/var/qion/data/qion.db`) está **essencially vazio**:
`agendamentos=0`, `documentos=0`, `mensagem_fila=0`, `log_auditoria=3`. O ambiente ainda não
teve uso real — o pré-requisito do runbook ("após ≥ 1 dia útil de uso beta") não está
satisfeito. As linhas abaixo marcadas **pendente** dependem de tráfego real e devem ser
recoletadas assim que houver uso; as demais (TTFB, recursos em repouso, integridade do banco)
são válidas como fotografia do estado idle/pré-lançamento.

## 1. Pré-requisito (log_format) — feito

`log_format qion_timing` com `rt=$request_time urt=$upstream_response_time` aplicado em
`/etc/nginx/nginx.conf` no VPS (backup do arquivo original preservado em
`/etc/nginx/nginx.conf.bak.*`), `nginx -t` ok, `systemctl reload nginx` ok. Confirmado com
requisição de teste (`rt=0.000` presente no access.log). A partir de agora o log acumula os
dados que faltam abaixo.

## 2. Tabela

| Métrica | Valor | Data/condição |
|---|---|---|
| p50 / p95 / p99 — `/atendimento` | **pendente** | log_format só entrou em vigor agora; sem histórico e sem tráfego real ainda |
| p50 / p95 / p99 — `/atendimento/eventos` | **pendente** | idem |
| p50 / p95 / p99 — top-10 demais rotas | **pendente** | idem |
| TTFB BR via Cloudflare (mediana de 3) | dns=0.023s tls=0.334s **ttfb=0.495s** total=0.495s | 2026-07-23, de máquina no Brasil; 1ª amostra (2.6s) descartada por cold TLS/DNS, mediana das 2 seguintes |
| TTFB BR direto no origin (mediana de 3, `--resolve`) | dns=0.000s tls=0.324s **ttfb=0.469s** total=0.469s | mesma origem/horário |
| Tempo de geração de PDF (1º / subsequentes) | **pendente** | nenhuma impressão registrada em `journalctl -u qion` hoje — ninguém gerou PDF ainda no beta |
| RSS uvicorn (repouso) | 112 MB (RSS) / 78 MB (systemd Memory) | processo com 10h+ de uptime, 1 worker, ~0% CPU — sem carga |
| RSS uvicorn (após 3 PDFs) | **pendente** | requer gerar PDFs de teste ou uso real |
| CPU % média / pico semanal | **pendente** | sem histórico de uso (droplet sem carga real ainda); painel DO Graphs a revisitar após uso |
| Tamanho qion.db + WAL; integrity_check | 548 KB; `PRAGMA integrity_check` → **ok** | 2026-07-23; sem arquivo `-wal`/`-shm` presente no momento da checagem (checkpoint limpo) |
| Cache HIT ratio Cloudflare | **pendente** | painel Caching → Overview, revisitar após tráfego (também depende da Fase 4) |

## 3. Notas para as fases seguintes

- **Fase 1** cita este arquivo como pré-requisito formal — as linhas de PRAGMA/query plan não
  dependem de tráfego real (usam dados sintéticos), então podem prosseguir; mas a
  re-medição de "página" do critério de aceite da Fase 1 deve esperar tráfego real ou usar
  os números idle acima como referência de piso.
- **Fase 2** (§6, cenário "2 PDFs + 5 navegando") não depende deste baseline de tráfego —
  é um teste sintético — mas precisa que o baseline de PDF (hoje pendente) seja preenchido
  com pelo menos uma medição manual antes/depois para comparação.
- Recomendado: gerar tráfego sintético mínimo no beta (alguns logins, navegação na agenda,
  1-2 impressões de documento) para popular linhas pendentes antes de fechar a Fase 0
  definitivamente, ou aceitar formalmente que o baseline "de produção" só fecha após o
  lançamento real.

## 4. Fase 1 — Banco de Dados (concluída em 2026-07-23)

PRAGMAs (`synchronous=NORMAL`, `busy_timeout=5000`, `temp_store=MEMORY`, `optimize` no
shutdown), auditoria `EXPLAIN QUERY PLAN` e manutenção via cron aplicados — ver
`docs/archive/relatorio_auditoria_queries_sqlite.md`. Como o beta segue sem tráfego real (§ acima),
a re-medição de p50/p95/p99 por rota continua **pendente** (mesma limitação da Fase 0); o
ganho da Fase 1 foi validado contra dados sintéticos, não contra o baseline de produção:

| Métrica | Valor | Condição |
|---|---|---|
| Query do relatório de atendimentos (`atendimento.listar_relatorio_paginado`) | `SCAN` (24ms/5k linhas sintéticas) → `SEARCH` via `idx_agendamentos_status_tipo_data` | Antes/depois medido com `EXPLAIN QUERY PLAN`, banco sintético (5k agendamentos) |
| N+1 nas listagens auditadas | Zero encontrado | agendamentos/atendimento/financeiro/mensageria/auditoria/documentos/pessoas |
| p50/p95/p99 por rota (ganho real dos PRAGMAs) | **pendente** | depende de tráfego real do beta (mesmo bloqueio da Fase 0) |

## 5. Fase 2 — Event loop (concluída em 2026-07-23, prioridade máxima do plano)

PDF (documentos + POPs), assinatura ICP/PKCS#11 e bcrypt (login/troca/geração de senha)
despachados fora do event loop via `run_in_threadpool`/`anyio.to_thread.run_sync`; regra
canônica D2b registrada em `docs/padroes_canonicos.md`; `Environment` Jinja2 reutilizado;
warm-up do WeasyPrint no startup (D2e). Sem droplet de staging disponível, a validação do
cenário-chave do §6 (5 navegando + 2 gerando PDF) foi feita **localmente via pytest**, não
contra ambiente real — mesma limitação de tráfego registrada na Fase 0/1:

| Métrica | Valor | Condição |
|---|---|---|
| Navegação durante PDF "em geração" (mock bloqueado por evento, sem threadpool) | **bloqueou**: 5.12s | Regressão confirmada propositalmente (fix revertido) — prova que o teste detecta o problema |
| Navegação durante PDF "em geração" (com `run_in_threadpool`) | **não bloqueou**: < 2s | `tests/routers/test_documentos.py::test_imprimir_nao_bloqueia_navegacao_concorrente` |
| p95 de navegação com 5 usuários + 2 PDFs em loop (cenário real de staging) | **pendente** | sem droplet de staging; depende da Fase 5 (k6) rodar contra ambiente dedicado |

Nota de escopo: as correções equivalentes em `app/routers/pops.py`/`app/services/pops_pdf.py`
(run_in_threadpool + Environment reutilizado) estão aplicadas e cobertas pela suíte, mas esses
arquivos pertencem a uma feature de POPs ainda não commitada por outra sessão — ficam apenas no
working tree até essa feature ser commitada por quem a possui.

## 6. Fase 3 — Servidor e nginx (concluída em 2026-07-23)

Estáticos servidos do disco (`alias`) com `Cache-Control: immutable`, `log_format`/gzip
versionados em `deploy/nginx-http.conf` (conf.d), `LimitNOFILE`/`MemoryMax` no `qion.service`,
swap de 2 GB idempotente no `setup-vps.sh`, backup off-site (Backblaze B2) com
`integrity_check` e runbook de restore. Mudanças propagadas ao fluxo multicliente
(`docs/runbook_deploy_multicliente.md`, `deploy/cloud-init-cliente.yaml.tmpl`). Sem alteração em
`app/` — nada a re-medir no cenário de tráfego real (mesma limitação da Fase 0):

| Métrica | Valor | Condição |
|---|---|---|
| Sintaxe dos scripts alterados (`bash -n`) | OK — `backup.sh`, `manutencao-sqlite.sh`, `setup-vps.sh` | Validado localmente |
| Backup local + integrity_check + fallback sem rclone | Funcional (testado localmente com banco/arquivos fictícios) | `deploy/backup.sh` |
| HIT de cache Cloudflare em `/static/*` | ✅ confirmado (ver Fase 4 abaixo) | 2ª requisição já retorna `cf-cache-status: HIT` |
| gzip origin→edge | **pendente** | Nginx do VPS ainda roda a config antiga (`deploy/nginx-http.conf` da Fase 3 não foi implantado no VPS ainda) |
| Restore testado em droplet real | **pendente** | `docs/runbook_restore_backup.md` criado; execução real é passo operacional futuro |

## 7. Fase 4 — Cloudflare (concluída em 2026-07-24, via API — zona `qion.site`)

Aplicado via API com token escopado (Cache Rules, WAF, Zone Settings, e — após reautorização
do token pelo usuário em 2026-07-24 — SSL and Certificates e Bot Management) diretamente na
zona de produção.

| Item | Estado antes | Ação | Estado depois |
|---|---|---|---|
| WAF Managed Free Ruleset | já ativo | nenhuma | ativo |
| Security Level | `medium` | nenhuma | `medium` |
| Challenge Passage | 1800s (30 min) | nenhuma | 1800s |
| SSL/TLS | `strict` | nenhuma | `strict` |
| Always Use HTTPS | `off` | ligado via API | `on` |
| Cache Rule estáticos (`/static/*`, Edge TTL 1 ano, Browser TTL respect origin) | inexistente | criada (`qion-static`) | ativa — `cf-cache-status: HIT` confirmado na 2ª requisição |
| Cache Rule bypass (`/sw.js`, `/identity/*`, `/whatsapp/webhook`) | inexistente | criada (`qion-bypass`), ordem acima da anterior | ativa — `sw.js` retorna `DYNAMIC` |
| Rate limit login | inexistente | criada (`qion-login-bruteforce`) | ativa — 3ª requisição em sequência já retornou `429` |
| Bot Fight Mode | `off` (`fight_mode: false`) | ligado via API (`fight_mode: true` + `enable_js: true`, exigido pela API) | ativo |

**Achado — limites do plano Free para Rate Limiting Rules:** a API rejeitou o valor original
do runbook (10 req/**1 min**, bloqueio de 10 min): no Free, `period` só aceita **10 s** e
`mitigation_timeout` deve ser **igual a `period`**. Ajustado (com confirmação do usuário) para
**2 requisições / 10 s por IP** (`characteristics: [cf.colo.id, ip.src]` — `cf.colo.id` é
obrigatório fora do Enterprise), bloqueio de 10 s. Aproxima a intenção original (~12/min no
pior caso) dentro do que o plano permite; validado ao vivo — 3ª tentativa consecutiva de
login já retornou 429.

**Pendente (mesma limitação de tráfego real da Fase 0):** HIT ratio > 90% em `/static/*`
(painel Caching → Overview após 24-48h de uso real) e decisão sobre Argo Smart Routing
(deliberadamente não avaliada — depende de TTFB dinâmico real, que só existe após lançamento).

**Achado fora do escopo da Fase 4, relevante para o fluxo multicliente:** `/zones/{id}/custom_hostnames`
(Cloudflare for SaaS, usado por `deploy/provisionar_cliente.py`) retorna `"No quota has been
allocated for this zone or for this account"` — não é falta de permissão do token, é recurso
pago não habilitado na zona `qion.site` (plano Free). O fluxo de provisionamento automático de
clientes novos via Custom Hostname **não funciona** até essa zona ter Cloudflare for SaaS
contratado/habilitado — decisão de negócio, fora do escopo deste plano de performance.

### Reverificação independente (2026-08-09)

Nova consulta via API (token separado, escopo `Zone Settings:Read` + `Page Rules:Read` +
`Cache Rules:Read`, revogado após esta verificação), motivada por uma investigação de cache
aparentemente desatualizado em `app.qion.site` que levantou dúvida se as regras acima
realmente estavam ativas na zona real — ver `docs/archive/prompt_cache_cloudflare_purga_automatica.md`.

| Item | Resultado |
|---|---|
| Page Rules (`GET /zones/{id}/pagerules`) | `[]` — nenhuma Page Rule ativa |
| Cache Rules (`GET /zones/{id}/rulesets`, ruleset `http_request_cache_settings`) | 2 regras ativas, idênticas ao registrado acima: `qion-bypass` (`cache:false` para `/sw.js`, `/identity/*`, `/whatsapp/webhook`) e `qion-static` (`cache:true`, `edge_ttl` 1 ano, `override_origin`, para `/static/*`), nesta ordem |
| Alguma regra cacheando HTML/rotas dinâmicas? | **Não** — nenhuma regra do tipo "Cache Everything" sem restrição de path; confirmado que só `/static/*` é cacheado na borda |
| `cache_level` (zone setting) | `aggressive` |

**Conclusão:** nenhuma divergência — a configuração de 2026-07-24 permanece ativa e correta.
O cache aparentemente desatualizado relatado na investigação anterior teve outra causa (teste
direto de uma URL estática sem o parâmetro `?v=` de cache-busting do app, que bate num `HIT`
antigo de uma chave de cache sem versão — não representa o caminho real de navegação, que
sempre busca o HTML primeiro e referencia `?v={{ _sv }}`); ver
`docs/archive/prompt_cache_cloudflare_purga_automatica.md` para o diagnóstico completo.

## 8. Fase 5 — Testes de carga e observabilidade (concluída em 2026-07-24)

Suíte k6 versionada (`scripts/loadtest/`, 5 cenários) e runbooks de execução/monitoramento
criados. Nenhuma alteração em `app/`. k6 não está instalado neste ambiente de
desenvolvimento — os scripts foram validados por revisão estática (balanceamento de
chaves/parênteses + leitura completa), não por execução real:

| Métrica | Valor | Condição |
|---|---|---|
| Sintaxe dos 6 arquivos `.js` (chaves/parênteses balanceados) | OK | Verificado programaticamente; sem `k6 inspect` (k6 ausente) |
| Logrotate do nginx | ✅ já instalado pelo pacote Ubuntu | Confirmado via SSH no VPS de beta (`/etc/logrotate.d/nginx`) — sem mudança necessária |
| Execução real dos 5 cenários contra staging | **pendente** | Depende de droplet de staging dedicada (ver `docs/runbook_loadtest.md`) — mesma limitação de "sem ambiente para gerar tráfego real" das fases anteriores |
| Ponto de saturação (`stress.js`) | **pendente** | Idem — requer execução real |

**Nota metodológica:** este plano de performance (Fases 0-5) foi executado inteiramente
sem um ambiente de staging ou tráfego real de produção disponível — cada fase documentou
esse limite e ofereceu a melhor validação possível no lugar (dados sintéticos para
EXPLAIN QUERY PLAN, teste de concorrência local para o event loop, verificação ao vivo via
API para Cloudflare, revisão estática para k6). A Fase 6 (gate de release) deve tratar a
execução real da suíte k6 contra staging como pré-requisito antes do lançamento, não como
opcional.

## 9. Fase 6 — Validação real (app.qion.site)

Executada via `docs/runbook_validacao_operacional_performance.md` itens 1, 2, 3, 5
(2026-08-12), primeira vez com tráfego real acumulado desde a coleta idle da Fase 0
(banco não mais vazio — access log com 8462 requisições).

| Métrica | Valor | Condição |
|---|---|---|
| p50 / p95 / p99 — agregado, todas as rotas | p50=0.000s p95=0.010s p99=0.445s (N=8462) | `$request_time` do access log do nginx, ordenado; **agregado**, não quebrado por rota — o comando do runbook §2 não filtra por `$request`, então as linhas por rota (`/atendimento`, `/atendimento/eventos`, top-10) da tabela §2 acima continuam **pendente** nesse nível de granularidade |
| gzip origin→edge (`/static/css/tokens.css`) | `content-encoding: gzip` confirmado | Substitui o **pendente** da Fase 3 (§6 acima) — config de `deploy/nginx-http.conf` está implantada e ativa no VPS |
| Cache HIT ratio Cloudflare (amostra pontual) | 1ª chamada MISS, 2ª chamada HIT | Confirma o comportamento esperado; ratio agregado > 90% ainda depende do painel Cloudflare (Analytics → Caching) após 24-48h, não medível por chamada isolada — continua **pendente** nesse sentido |

**Item 2 (tempo de geração de PDF) não incluído nesta fase — inconclusivo, não falta de dado.**
O comando do runbook (`grep 'gerar_pdf\|assinar_icp' /var/log/qion/*.log`) não encontra nada
porque `/var/log/qion/*.log` não existe (a aplicação não tem log de arquivo dedicado, só
uvicorn→journald) e porque `gerar_pdf`/`assinar_icp` são nomes de função no código, nunca
strings emitidas em log. Ver nota do item 2 em
`docs/runbook_validacao_operacional_performance.md` §8 (2026-08-12) — a linha "Tempo de geração
de PDF" da tabela da Fase 0 (§2 acima) permanece **pendente**, e seguirá assim até o runbook
ganhar instrumentação real (log estruturado ou métrica) para esse evento.
