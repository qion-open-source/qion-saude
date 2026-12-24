# Runbook — Validação Operacional de Performance (multicliente, reexecutável)

> Consolida os 6 itens de `docs/archive/gate_release_performance.md` §2, nunca validados contra
> infraestrutura real desde a implementação das Fases 0–5 do plano de performance (v1.34.0,
> 2026-07-23/24). Reexecutável a qualquer momento, contra qualquer instância QiON — não é um
> plano de implementação (isso já terminou), é uma checklist de validação operacional.

## 1. Escolher o alvo e o nível de risco aceitável

| Alvo | Itens seguros (leitura/medição) | Itens destrutivos/de carga |
|---|---|---|
| `app.qion.site` (teste em produção permanente, resetável, sem dado real) | 1, 2, 3, 5 | 4, 6 — liberados, é o ambiente feito para isso |
| Droplet de cliente **ainda não lançado** (pré-go-live) | 1, 2, 3, 5 | 4, 6 — liberados só nesta janela |
| Droplet de cliente **já ativo** (servindo pacientes reais) | 1, 2, 3, 5 — rotina segura | 4, 6 — **só** em janela de manutenção agendada e comunicada; nunca sem aviso |

Definir `$ALVO` (domínio ou IP) antes de começar. Todos os comandos abaixo assumem acesso SSH já
configurado (`~/.ssh/qion_deploy`, ver `docs/runbook_deploy_producao_beta.md`/`docs/runbook_deploy_multicliente.md`).

**Nota (achado real, 1ª execução em 2026-08-12):** se `$ALVO` for um domínio proxied pelo
Cloudflare (só 80/443 expostos, caso de `app.qion.site`), a conexão SSH dos itens 1 e 2 (§2/§3)
não alcança a porta 22 — usar `$IP_ORIGEM`, o IP do droplet de origem (ver
`docs/baseline_performance.md`), só nos comandos SSH. Os comandos `curl` (itens 3 e 5) continuam
usando `$ALVO` normalmente — testam o comportamento via edge/Cloudflare de propósito.
Nos servidores de cliente, o `$ALVO` dos itens 3 e 5 é o domínio público do cliente, nunca
`<slug>.origins.qion.site`: esse nome não responde pela borda da Cloudflare (achado da validação
da v1.76.3, 2026-11-29).

## 2. Item 1 — Latência real por rota (p50/p95/p99)

Metodologia completa: `docs/runbook_perf_fase0_baseline.md` §2 (extração do access log do nginx
com `$request_time`). Resumo:

```bash
ssh -i ~/.ssh/qion_deploy root@$IP_ORIGEM \
  "grep -oP ' rt=\K[0-9.]+' /var/log/nginx/qion_timing.log | sort -n | awk '
    {a[NR]=\$1} END {print \"N:\", NR, \"p50:\", a[int(NR*0.5)], \"p95:\", a[int(NR*0.95)], \"p99:\", a[int(NR*0.99)]}'"
```

O `qion_timing` grava num arquivo próprio, `/var/log/nginx/qion_timing.log` (`deploy/nginx-http.conf`).
O `grep` pega só o número depois de ` rt=`; o espaço antes evita o `urt=`. Em servidor que ainda não
recebeu a configuração nova (`docs/runbook_deploy_producao_beta.md`, "Referência: comandos de operação
diária"), troque o arquivo por `/var/log/nginx/access.log`: o mesmo `grep` ignora as linhas do formato
padrão, que não têm `rt=`.

## 3. Item 2 — Tempo de geração de PDF em produção

```bash
ssh -i ~/.ssh/qion_deploy root@$IP_ORIGEM \
  "journalctl -u qion --no-pager | grep -cE 'Impressão gerada|Assinatura ICP concluída'; \
   journalctl -u qion --no-pager | grep -E 'Impressão gerada|Assinatura ICP concluída'"
```

A 1ª linha da saída é o total; as demais são todas as linhas, sem corte. Registre o total e a faixa de
`duration_ms`. Não use `tail`: em 2026-11-23 o `tail -50` escondeu 5 das 55 linhas de um servidor.

Comparar contra o baseline sintético de `docs/baseline_performance.md` §5 (Fase 2).

## 4. Item 3 — gzip origin→edge comprovado ao vivo

```bash
curl -sI -H "Accept-Encoding: gzip" "https://$ALVO/static/css/tokens.css" | grep -i "content-encoding\|content-length"
```

Esperado: `content-encoding: gzip`. Se ausente, a config de `deploy/nginx-http.conf` não está
implantada nesse droplet — reaplicar via `docs/runbook_deploy_producao_beta.md`/`docs/runbook_deploy_multicliente.md`.

## 5. Item 4 — Restore de backup testado (destrutivo/de carga — ver tabela §1)

Procedimento completo: `docs/runbook_restore_backup.md`. Rodar contra `$ALVO` só quando `$ALVO`
estiver na coluna "liberado" da tabela §1.

## 6. Item 5 — HIT ratio de cache Cloudflare

```bash
for i in $(seq 1 10); do
  curl -sI "https://$ALVO/static/css/tokens.css?v=validacao" \
    | grep -iE "^cf-ray|^cf-cache-status|^age:"
  echo "---"
  sleep 1
done
```

A Cloudflare roteia requisições por anycast: chamadas `curl` sequenciais do mesmo cliente podem ser
atendidas por PoPs (Points of Presence) diferentes, cada um com cache independente. O sufixo do
`cf-ray` (após o hífen — código IATA do aeroporto mais próximo do PoP, ex.: `-GRU`, `-GIG`)
identifica qual PoP atendeu cada chamada. Por isso uma sequência `MISS`→`MISS` isolada **não**
indica falha de cache — pode ser apenas duas chamadas em PoPs distintos, cada um ainda sem o
recurso aquecido.

**Critério de aprovação:** entre as chamadas realizadas, encontrar duas com o **mesmo sufixo de PoP
no `cf-ray`** em que a mais recente das duas retorna `cf-cache-status: HIT` com `Age > 0`. Se todas
as chamadas caírem em PoPs diferentes, repetir o laço com mais iterações (ex.: `for i in $(seq 1
20)`) antes de marcar o item como inconclusivo — nunca como **falhou** só por não ter observado um
`HIT`. A pausa de 1 s entre as chamadas existe porque o `Age` conta segundos inteiros: um `HIT` logo
depois do `MISS` vem com `Age: 0` (em 2026-11-23, 3 de 5 servidores só passaram assim).

Ratio agregado > 90%: painel Cloudflare (Analytics → Caching), após 24-48h de tráfego real — não
medível por uma chamada isolada.

## 7. Item 6 — Execução real da suíte k6 (destrutivo/de carga — ver tabela §1)

Procedimento completo: `docs/runbook_loadtest.md`. Rodar contra `$ALVO` só quando `$ALVO`
estiver na coluna "liberado" da tabela §1 — o próprio runbook já assume isso por padrão para
clientes (`--slug loadtest`, droplet descartável); contra `app.qion.site`, pode apontar
`K6_BASE_URL` diretamente para `https://app.qion.site`, sem provisionar droplet nova.

## 8. Histórico de execuções

Registrar cada rodada (mesmo parcial) nesta tabela, mais recente no topo:

| Data | Alvo | Itens executados | Resultado resumido | Executor |
|---|---|---|---|---|
| 2026-11-29 (pós-deploy v1.76.3) | `app.qion.site`, `rph`/`rpv`/`stz` (cliente 1, 3 instâncias) e `cliente-2` (instância única) | 1, 2, 3, 5 | Item 1 **passou** nos 5 (agregado, mesma ressalva de rota; comando do §2 sobre `qion_timing.log`, de 29/11 00:00 até logo depois do restart da v1.76.3 às 14:45, quase tudo ainda com a v1.76.2; N, p50/p95/p99 em s: `qion-app` 4433, 0.004/0.018/0.036; `rph` 3616, 0.003/0.004/0.009; `rpv` 3567, 0.003/0.004/0.005; `stz` 3658, 0.003/0.005/0.011; `cliente-2` 4060, 0.003/0.004/0.011); Item 2 **consultivo** (sem baseline numérico em `docs/baseline_performance.md` §5), nenhuma geração depois da instalação da v1.76.3 nos 5; journal inteiro: `qion-app` 31 impressões (`duration_ms` 0 a 2) e 28 assinaturas ICP (1127 a 14409 ms, a última em 24/11); `rph` 17 impressões (0 a 1) e 25 ICP (654 a 1429 ms); `rpv` 2 impressões (0 a 1) e 21 ICP (663 a 1647 ms); `stz` 12 impressões (0 a 2) e 25 ICP (699 a 1998 ms); `cliente-2` 4 impressões (0) e 9 ICP (401 a 1060 ms); Item 3 **passou** nos 5 (`content-encoding: gzip`); Item 5 **passou** nos 5 (10 chamadas, 1 s entre elas: MISS e depois HIT com `Age` de 1 a 13 no mesmo PoP GIG; no `stz` o 1º MISS foi no GRU, que deu HIT com `Age: 4` na 4ª chamada). Os itens 3 e 5 dos servidores de cliente usam o domínio público de cada um; o nome `*.origins.qion.site` não responde pela borda | Claude Code |
| 2026-11-23 (pós-deploy v1.71.0) | `app.qion.site`, `rph`/`rpv`/`stz` (cliente 1, 3 instâncias) e `cliente-2` (instância única) | 1, 2, 3, 5 | Item 1 **passou** nos 5 (agregado, mesma ressalva de rota; só as linhas com `rt=`, ver nota abaixo; log de 23/11 00:00 até a manhã de 23/11, todo posterior ao restart da v1.71.0 em 22/11; N, p50/p95/p99 em s: `qion-app` 2172, 0.004/0.006/0.016; `rph` 2101, 0.003/0.004/0.005; `rpv` 2130, 0.003/0.004/0.006; `stz` 2558, 0.003/0.019/0.053; `cliente-2` 2160, 0.003/0.003/0.008); Item 2 **consultivo** (sem baseline numérico em `docs/baseline_performance.md` §5), nenhuma "Impressão gerada" nem "Assinatura ICP concluída" depois da instalação da v1.71.0 nos 5: `qion-app` com 28 impressões (`duration_ms` 0 a 2) e 27 assinaturas ICP (1127 a 14281 ms, o maior em 2026-11-12; a última geração em 2026-11-19), mesma faixa da rodada de 2026-10-31 (ICP 1953 a 13549 ms); `cliente-2` com a mesma única ICP de 1060 ms e nenhuma impressão; `rph`/`rpv`/`stz` sem PDF/ICP desde o início do journal; Item 3 **passou** nos 5 (`content-encoding: gzip`); Item 5 **passou** nos 5 (HIT com `Age > 0` no mesmo PoP: `qion-app` GIG, `Age: 1`, e `stz` GIG, `Age: 1`, nas 5 primeiras chamadas; `rph`, `rpv` e `cliente-2` só tiveram `Age: 0` nelas e passaram na repetição com 10 chamadas, 1 s entre elas: `Age` de 17 a 29, 29 a 42 e 39 a 51, todas HIT, nos PoPs GRU e GIG) | Claude Code |
| 2026-10-31 (pós-deploy v1.59.0) | `app.qion.site`, `rph`/`rpv`/`stz` (cliente 1, 3 instâncias) e `cliente-2` (instância única) | 1, 2, 3, 5 | Item 1 **passou** nos 5 (agregado, mesma ressalva de rota; N, p50/p95/p99 em s: `qion-app` 3961, 0.004/0.006/0.010; `rph` 1963, 0.003/0.004/0.006; `rpv` 1893, 0.003/0.004/0.005; `stz` 1898, 0.003/0.004/0.006; `cliente-2` 4871, 0.003/0.007/0.008); Item 2 **consultivo** (sem baseline numérico em `docs/baseline_performance.md` §5): `qion-app` com 5 "Impressão gerada" (`duration_ms` 0 a 2) e 5 "Assinatura ICP concluída" (1953, 2361, 2945, 5260 e 13549 ms, o maior em 2026-10-19); `cliente-2` com 1 ICP de 1060 ms e nenhuma impressão; `rph`/`rpv`/`stz` sem PDF/ICP desde o início do journal; Item 3 **passou** nos 5 (`content-encoding: gzip`); Item 5 **passou** nos 5 (HIT com `Age > 0` no mesmo PoP; no `rph` só na 2ª rodada, com 1 s entre chamadas, pois a 1ª teve apenas `Age: 0`) | Claude Code |
| 2026-09-03 (pós-deploy v1.52.2) | `app.qion.site` | 1, 2, 3, 5 | Item 1 **passou** (N=9038, agregado — p50≈0.000s, p95=0.094s, p99=0.196s; mesma ressalva de agregação por rota das execuções anteriores); Item 2 **passou/consultivo** (metodologia corrigida da v1.48.0 funcionando — linhas "Impressão gerada" `duration_ms=0-1` e "Assinatura ICP concluída" `duration_ms=1953` presentes no journal; nenhuma geração desde o restart da v1.52.2, sem amostra pós-deploy ainda — a mudança de caminho de PDF da v1.52.2 não altera o custo de geração, só o diretório de escrita); Item 3 **passou** (`content-encoding: gzip` confirmado); Item 5 **passou** (MISS→HIT confirmado no mesmo PoP GRU, `Age: 7`; o MISS→MISS inicial foi roteamento entre PoPs distintos GRU/GIG, cada um com cache independente — origin envia `Cache-Control: public, max-age=31536000, immutable`) | Claude Code |
| 2026-08-13 (pós-deploy v1.49.0) | `app.qion.site` | 1, 2, 3, 5 | Item 1 **passou** (p50<0.001s p95=0.015s p99=0.291s, N=3306, agregado — mesma ressalva de agregação das execuções anteriores); Item 2 **inconclusivo** (nenhum PDF/ICP gerado em produção desde o restart do deploy, sem linha de log ainda para medir — mesma situação da execução anterior); Item 3 **passou** (`content-encoding: gzip` confirmado); Item 5 **passou** (MISS→HIT confirmado na 2ª chamada) | Claude Code |
| 2026-08-13 | `app.qion.site` | 1, 2, 3, 5 | Item 1 **passou** (p50<0.001s p95=0.012s p99=0.078s, N=2594, agregado — mesma ressalva de agregação da execução anterior); Item 2 **inconclusivo** (fix de logging da v1.48.0 já implantado — `duration_ms` presente em `app/routers/documentos.py` — mas nenhum PDF/ICP foi gerado em produção desde o restart, sem linha de log ainda para medir); Item 3 **passou** (`content-encoding: gzip` confirmado); Item 5 **passou** (MISS→HIT confirmado na 2ª chamada) | Claude Code |
| 2026-08-12 | `app.qion.site` | 1, 2, 3, 5 | Item 1 **passou** (p50=0.000s p95=0.010s p99=0.445s, N=8462, agregado — ver ressalva abaixo); Item 2 **falhou/inconclusivo** (metodologia do runbook não bate com a instrumentação real — ver nota); Item 3 **passou** (`content-encoding: gzip` confirmado); Item 5 **passou** (MISS→HIT confirmado na 2ª chamada) | Claude Code |

**Nota — Item 1 (2026-11-23):** o `access.log` dos 5 servidores tem dois formatos de linha em partes
iguais: a do `qion_timing` (com `rt=`) e a do formato padrão do `nginx.conf` (sem `rt=`). O awk literal do §2
conta as duas e devolve `p50` vazio, porque as linhas sem `rt=` ordenam primeiro. Os números da linha de
2026-11-23 usam só as linhas com `rt=` (`grep -o ' rt=[0-9.]*'`, com o espaço antes para não pegar `urt=`).
Correção do comando do §2 fica para um lote à parte.

**Nota — Item 1 (2026-08-12):** o comando SSH do §2 assume `$ALVO` acessível na porta 22, mas `app.qion.site`
é proxied pelo Cloudflare (só 80/443 expostos) — foi necessário usar o IP do droplet de origem
(IP do Droplet — painel da DigitalOcean ou `deploy/listar_clientes_provedores.py`; ver `docs/baseline_performance.md`) diretamente para a conexão SSH. Além disso, o awk
do §2 agrega `$request_time` de **todas** as rotas do access log, não quebra por rota individual como as
linhas "pendente" de `docs/baseline_performance.md` (`/atendimento`, `/atendimento/eventos`, top-10)
esperavam — quebra por rota exigiria filtrar o access log por `$request` antes do sort/awk. Os números
agregados foram registrados em `docs/baseline_performance.md` Fase 6 com essa ressalva.

**Nota — Item 2 (2026-08-12):** `/var/log/qion/*.log` não existe no droplet — a aplicação não tem
`FileHandler`/log de arquivo dedicado, só o log padrão do uvicorn capturado pelo `journalctl -u qion`
(formato `INFO: <ip> - "METHOD path HTTP/x.x" status`). `gerar_pdf` e `assinar_icp` existem no código só
como **nomes de função** (`app/services/documentos_pdf.py`, `app/services/documentos_icp.py`) — nunca são
emitidos como texto de log em lugar nenhum, nem no journal nem em arquivo. O comando do §3, tanto na
forma literal quanto na variante `journalctl -u qion | grep` tentada como fallback, não pode encontrar
nada em nenhum ambiente até que essas funções ganhem log estruturado com essas palavras — não é uma
questão de "ainda não gerou PDF em produção", é a metodologia do runbook estar desalinhada com a
instrumentação real da aplicação. Divergência a corrigir em `docs/runbook_validacao_operacional_performance.md`
§3 (fora do escopo desta execução).

**Nota — Item 2, correção de metodologia (2026-08-12):** causa raiz dupla — (1) o comando buscava
os nomes de função (`gerar_pdf`/`assinar_icp`) como texto, quando as linhas reais de log dizem
"Impressão gerada"/"Assinatura ICP concluída"; (2) mais fundamental, o app não tinha handler de
log configurado em produção — todo `_log.info(...)` era descartado (17 ocorrências no repositório
afetadas, não só estas duas). Ambas corrigidas em código (`app/main.py` +
`app/routers/documentos.py`, decisão registrada em `docs/padroes_canonicos.md` §8). O comando
acima (§3) já reflete o texto novo de log e o campo `duration_ms`. **Pendente:** este fix precisa
ser implantado no droplet de origem antes que uma nova execução do item 2 produza dado real —
reexecução é decisão separada, fora do escopo deste lote.

## 9. Quando executar

Ver `docs/prompt_governanca_versao.md` Passo 13.6 (gatilho pós-deploy por cliente) e o
Passo 8.4-style de sinalização recorrente — este runbook não tem script de frescor dedicado
(os itens dependem de acesso SSH/infra real, não são checáveis por um script local do
repositório); a decisão de quando rodar continua manual, apoiada pela tabela §1.
