# Runbook — Monitoramento Contínuo

> Fase 5 do `docs/archive/plano_auditoria_performance.md` (D5e). Aplica-se ao VPS de produção/beta
> (`app.qion.site`, na DigitalOcean) e a cada servidor de cliente; cliente novo fica na Vultr (§1.2).

## 1. Uso de CPU, RAM e disco

### 1.1 DigitalOcean (agente gratuito)

Droplets DigitalOcean já vêm com o agente de monitoramento disponível; confirmar que está
ativo:

```bash
systemctl status do-agent
# se ausente:
curl -sSL https://repos.insights.digitalocean.com/install.sh | sudo bash
```

Criar alertas no painel DigitalOcean (Monitoring → Alert Policies) ou via `doctl`:

```bash
doctl monitoring alert create \
  --type v1/insights/droplet/cpu --compare GreaterThan --value 80 --window 5m \
  --entities <droplet-id> --description "QiON — CPU > 80% por 5 min" \
  --emails seu-email@dominio.com

doctl monitoring alert create \
  --type v1/insights/droplet/memory_utilization_percent --compare GreaterThan --value 85 --window 5m \
  --entities <droplet-id> --description "QiON — RAM > 85%" \
  --emails seu-email@dominio.com

doctl monitoring alert create \
  --type v1/insights/droplet/disk_utilization_percent --compare GreaterThan --value 80 --window 5m \
  --entities <droplet-id> --description "QiON — Disco > 80%" \
  --emails seu-email@dominio.com
```

### 1.2 Vultr (servidor de cliente novo)

A Vultr não tem agente nem alerta de uso: o painel da instância (Products → Compute → instância → Usage Graphs) mostra
só gráficos de vCPU, operações de disco e rede, sem memória, sem uso do disco em porcentagem e sem aviso por limite
(docs.vultr.com/products/compute/instances/cloud-compute/management/monitor-instance, lida em 03/12/2026). Não instale
o `do-agent` da §1.1 num servidor da Vultr, e não acrescente outro serviço de monitoramento: os do cliente são os da
lista do contrato (`docs/contrato_prestacao_servicos.md` §3.1). O que cobre cada alerta da §1.1 num servidor da Vultr:

| Alerta da §1.1 | Na Vultr |
|---|---|
| Disco > 80% | Aviso do backup no Healthchecks: `/fail` com "disco N% ocupado" a partir de 80% do disco de `/var/qion/backups`, uma vez por dia, depois do backup (§8). Só com o aviso de backup ligado (`/etc/qion/backup-heartbeat.url`) |
| RAM > 85% | Sem aviso. O `MemoryMax=1500M` do `deploy/qion.service` reinicia o serviço (`Restart=on-failure`); o reinício fica no `journalctl -u qion` |
| CPU > 80% | Sem aviso. Se o site sair do ar, o Uptime (§2) avisa; a causa se procura nos gráficos de vCPU do painel da Vultr e na §4 |

A queda do site e o certificado vencendo são do Uptime (§2), igual nos dois provedores.

## 2. Uptime check externo (DigitalOcean Uptime)

Um check por domínio público, em `https://<domínio>/identity/login` — rota leve, sem autenticação, que responde 200.
Não use `/`: responde 307, e o Uptime só conta como no ar as respostas 2xx (200–299), então `/` daria queda
permanente.

**Conta:** as contas DigitalOcean e Vultr são sempre **do próprio cliente**, nunca da QiON (autonomia do cliente).
O check e os alertas de cada cliente ficam na conta DigitalOcean dele, mesmo quando o servidor está na Vultr. Na
conta da QiON fica só o check de `app.qion.site`. Num cliente da Vultr, a DigitalOcean entra só com o Uptime,
sem servidor nem dado pessoal (`docs/contrato_prestacao_servicos.md` §3.1, parágrafo final).

**Painel:** Data & Learning → Insights → Uptime → criar o check. Na página do check, "Create Alert Rule": cada regra
combina métrica, condição (limiar e período) e canal de notificação (e-mail da conta). Regras em uso:

| Regra | Métrica | Condição | Canal |
|---|---|---|---|
| Queda | Global Downtime | ≥ 1 por 5 min | e-mail |
| Certificado vencendo | SSL Certificate Expiry (days) | < 14 por 1 hora | e-mail |

O painel não envia e-mail de teste: confira a regra listada na página do check.

Não há regra de lentidão (decisão de 31/10/2026, item 19.84): as regiões que medem o site ficam fora do Brasil
e a da Ásia passa de 2 s em picos, o que daria alarme falso. A queda e o certificado bastam.

**Por `doctl`** (contexto autenticado com o token da conta certa, `doctl auth init --context <conta>`):

```bash
doctl --context <conta> monitoring uptime create qion-login \
  --type https --target https://<domínio>/identity/login \
  --regions us_east,us_west,eu_west,se_asia

# <id-do-check>: coluna ID de `doctl --context <conta> monitoring uptime list`
doctl --context <conta> monitoring uptime alert create <id-do-check> \
  --name "QiON — queda" --type down_global --period 5m \
  --emails <e-mail-da-conta>

doctl --context <conta> monitoring uptime alert create <id-do-check> \
  --name "QiON — certificado vencendo" --type ssl_expiry \
  --comparison less_than --threshold 14 --period 1h \
  --emails <e-mail-da-conta>
```

`--emails` só aceita endereços associados à conta DigitalOcean. Depois de criar, confira com
`doctl --context <conta> monitoring uptime alert list <id-do-check>` que as duas regras batem com a tabela acima. A
equivalência entre as regras do painel e os tipos do `doctl` (`down_global`, `ssl_expiry`) não foi testada numa conta
real; se divergir, vale a regra criada pelo painel. Pela documentação do `doctl`, o limiar de `ssl_expiry` é em dias,
e `--period 1h` é o "1 hour" do painel.

O Uptime só vê o site. O aviso de backup parado (envio ao B2 que falha ou backup que não roda) é do
Healthchecks, também na conta do cliente: `docs/runbook_deploy_producao_beta.md`, Fase 7.2.

## 3. Logrotate do nginx

**Já vem instalado pelo pacote `nginx` do Ubuntu** — confirmado em `/etc/logrotate.d/nginx`
no VPS de beta: rotação diária, retenção de 14 dias, `compress`. Nenhuma configuração
adicional necessária no `setup-vps.sh`. Verificar manualmente após o setup:

```bash
cat /etc/logrotate.d/nginx
logrotate -d /etc/logrotate.d/nginx   # dry-run, mostra o que faria sem executar
```

Os logs do backup e da manutenção do SQLite (`/var/log/qion-backup.log` e `/var/log/qion-manutencao.log`) giram
pela regra `deploy/logrotate-qion.conf`, instalada em `/etc/logrotate.d/qion` pelo cloud-init dos clientes e pelo
`setup-vps.sh`: toda semana, 8 cópias, compactadas a partir da segunda. Servidores que já existem: §8.3.

## 4. Tabela — alerta → o que olhar primeiro

| Alerta | Primeiro lugar a olhar | Comando |
|---|---|---|
| CPU > 80% | Geração de PDF/ICP concorrente (WeasyPrint é CPU-bound) | `journalctl -u qion --since "-10min" \| grep -i "impress\|assinatura"` |
| RAM > 85% | `MemoryMax=1500M` do `qion.service` deveria conter isso via restart — verificar se restartou | `systemctl status qion`; `journalctl -u qion --since today \| grep -i "oom\|memory"` |
| Disco > 80% | Backups acumulados (`/var/qion/backups`) ou WAL não fazendo checkpoint | `du -sh /var/qion/backups/*`; `sqlite3 /var/qion/data/qion.db "PRAGMA wal_checkpoint;"` |
| Uptime check falhou | Serviço down ou nginx down | `systemctl status qion nginx`; `journalctl -u qion -n 50` |
| Healthchecks: backup parado ou `/fail` | Fim do log do backup (`ERRO`/`AVISO`) | `tail -20 /var/log/qion-backup.log` |
| Healthchecks: `/fail` com "disco N% ocupado" | O que ocupa o disco (§8) | `df -h /`; `du -xh --max-depth=1 / 2>/dev/null \| sort -h \| tail`; `journalctl --disk-usage` |
| Healthchecks: `/fail` com "manutenção do SQLite" | Fim do log da manutenção (§8) | `tail -20 /var/log/qion-manutencao.log` |
| Healthchecks: `/fail` com "ICP-Brasil:" | Fim do log da atualização da cadeia ICP (§8) | `tail -20 /opt/qion/data/logs/icp_refresh.log` |
| p95 alto no access log (`rt=`) | Ver runbook da Fase 0 (`docs/runbook_perf_fase0_baseline.md` §2) para isolar a rota | `awk -F'rt=' ...` (comando no runbook da Fase 0) |
| `database is locked` nos logs | Regressão da Fase 1 (busy_timeout) — quase nunca deveria aparecer | `journalctl -u qion --since today \| grep -i "locked"` |
| Issue "Alerta de certificado TLS" no `qion-operacao` | Nível e host na issue (§6) | `.venv/Scripts/python.exe deploy/verificar_certificados.py` |
| "Too Many Requests" (429) ou "Muitas tentativas de acesso" no login | Limite das telas sem sessão (§10) | `grep -c "limiting requests" /var/log/nginx/error.log` |

## 5. Fora de escopo (D5f)

APM pago (Datadog, New Relic) e Netdata são **overkill** para 1 clínica/instância — DO
Monitoring (grátis, só na DigitalOcean) + Uptime + aviso do backup (Healthchecks) + logs estruturados via
`journalctl` bastam. Registrado aqui
como opcional futuro, não como pendência: revisitar apenas se o volume de clientes no
fluxo multicliente crescer a ponto de justificar observabilidade centralizada entre
servidores.

## 6. Verificador de certificados TLS (GitHub Actions do qion-operacao)

Workflow `.github/workflows/verificar-certificados.yml` do repositório privado `qion-operacao`, diário às 06:17
(Brasília). Ele baixa o `qion` da `main` (deploy key só leitura enquanto o `qion` for privado), roda
`deploy/verificar_certificados.py` com o `--inventario` e o `--hosts-arquivo` (`monitoramento/hosts_borda.txt`) do
próprio `qion-operacao`, e abre as issues de alerta lá. Motivo: o incidente 526 de 04/10/2026 veio de cerca de um mês de
falhas de renovação do certificado anterior da origem sem aviso; a origem agora usa Cloudflare Origin CA e só aceita as
faixas da Cloudflare, então o certificado da origem não é legível de fora e a conferência é pela API.

**O que confere:**

- Vencimento de cada Origin CA ativo da zona `qion.site`, lido do PEM devolvido pela API.
- Status e SSL dos Custom Hostnames (`active`/`active`).
- TLS de borda dos domínios passados por `--host` (repetível) ou `--hosts-arquivo` (um por linha, `#` comenta) e de
  cada Custom Hostname; o código não tem domínio fixo e, sem `--host`/`--hosts-arquivo`, a borda cobre só os Custom
  Hostnames. Arquivo de hosts ilegível = CRITICO `configuracao`, e as demais checagens rodam.

**Com `--inventario CAMINHO`** (arquivo `inventario/certificados.json` do `qion-operacao`), cruza a API
com o que deveria existir: Origin CA do inventário ausente ou revogado na Cloudflare, Custom Hostname do
inventário ausente ou com `custom_origin_server` diferente de `origem` = **CRITICO** (certificado em uso
revogado volta a dar 526); Origin CA ou Custom Hostname ativo na Cloudflare e fora do inventário = **ALERTA**
(órfão ou registro faltando); inventário ilegível ou consulta que falha = CRITICO. Também confere, em nível
**CRITICO**, que o Origin CA ativo cobre o hostname do inventário (`hostnames` da API) e que o registro DNS de
origem desse hostname (`A`, `AAAA` ou `CNAME`) existe na zona com proxy da Cloudflare; sem ele, ou com o proxy
desligado, o Custom Hostname deixa de chegar à origem. O IP do registro nunca é impresso.

**O que não confere:** o servidor. Se um Origin CA for rotacionado na Cloudflare sem ser instalado na
origem, ou se o `ufw` de um servidor divergir de `deploy/nginx-http.conf`, o verificador não vê; isso é do
detector por SSH da §7, que roda no protocolo de release.

**Limiares (dias restantes):**

| Alvo | AVISO | ALERTA | CRITICO |
|---|---|---|---|
| Origem (Origin CA) | ≤ 30 | ≤ 14 | ≤ 7 |
| Borda | não há | ≤ 14 | ≤ 7 |

A borda não tem aviso aos 30 dias porque a Cloudflare renova os certificados universais (90 dias) a
partir de 30 dias antes do vencimento (developers.cloudflare.com/ssl/reference/certificate-validity-periods,
lida em 06/10/2026): um aviso aí dispararia em todo ciclo normal. Erro de API, de TLS ou de credencial
é sempre CRITICO, e lista vazia de resultados também.

**Códigos de saída:** 0 = tudo OK; 1 = AVISO ou ALERTA; 2 = algum CRITICO, nada verificado ou erro inesperado (o
traceback sai no relatório, com o token do ambiente mascarado). O workflow grava `stdout` e `stderr` em
`resultado.txt` e trata como 2 a saída sem a linha `Resumo:` (erro antes do `main`, como dependência ausente).

**Secrets do `qion-operacao`:** `QION_DEPLOY_KEY_LEITURA` (deploy key só leitura do `qion`), `CF_API_TOKEN_CERTIFICADOS` (token API da Cloudflare com
`Zone → SSL and Certificates → Read`, mais `Zone → DNS → Read` para a checagem do registro de origem, só na zona
`qion.site`, separado do token de deploy) e
`CF_ZONE_ID`. Se a consulta de Origin CA responder 403 com esse token, o verificador acusa
CRITICO com `HTTP 403`; a documentação da API não detalha o escopo dessa listagem, então amplie a
permissão do token só o suficiente para a consulta passar e registre o escopo aqui. Sem `DNS → Read`, o verificador acusa CRITICO com `HTTP 403` na linha do registro de
origem (só com `--inventario`).

**Uso local** (credenciais do cofre `qion-operacao`):

```powershell
.venv/Scripts/python.exe deploy/verificar_certificados.py --host app.qion.site --host qion.site --host www.qion.site
.venv/Scripts/python.exe deploy/verificar_certificados.py --host outro.example --simular-dias 20
.venv/Scripts/python.exe deploy/verificar_certificados.py --host app.qion.site --host qion.site --host www.qion.site --inventario ..\qion-operacao\inventario\certificados.json
```

**Teste de disparo** (prova que o alerta chega; é de Augusto, depois do merge):

```powershell
gh workflow run verificar-certificados.yml -R ACAMODESTO/qion-operacao -f simular_dias=20000
gh workflow run verificar-certificados.yml -R ACAMODESTO/qion-operacao -f simular_dias=0
```

A 1ª execução falha e abre (ou comenta) a issue "Alerta de certificado TLS" no `qion-operacao`, com a marca TESTE DE
DISPARO. O aviso que se confere é o e-mail "Run failed" do GitHub Actions; a issue aberta pelo workflow pode não gerar
e-mail. A 2ª execução, só depois de a 1ª terminar, é a conferência final: sai verde e o próprio workflow fecha a issue
com um comentário. Não feche a issue à mão: se ela seguir aberta depois da 2ª execução, o passo de fechamento falhou, e
é isso que se investiga.

**Resposta a um alerta real:** abrir a issue, ver nível, tipo e host; para Origin CA, reemitir e
instalar com `deploy/instalar_origin_ca.py`; para Custom Hostname pendente, ver o status no painel da
Cloudflare; para a borda, conferir se a renovação automática está em curso. Depois de resolvido,
rodar o workflow (`gh workflow run verificar-certificados.yml -R ACAMODESTO/qion-operacao -f simular_dias=0`): sem
alerta, ele fecha a issue com um comentário. Não feche a issue à mão; se ela seguir aberta, o alerta não foi resolvido
ou o passo de fechamento falhou.

**Limites do GitHub:** workflow agendado só roda na branch padrão. O workflow vive no `qion-operacao`
(privado). Num repositório público, como a cópia limpa do código em `qion-open-source/qion-saude`, os logs e as
issues ficariam públicos (a saída lista hostnames e datas) e o GitHub desativa workflow agendado após 60 dias sem
atividade (item 4.7).

## 7. Detector de firewall e certificado nos servidores (SSH, protocolo de release)

`deploy/verificar_firewall_servidores.py`, rodado na máquina de operação no Passo 8.2 de
`docs/prompt_governanca_versao.md` (não no GitHub Actions: exigiria a chave SSH de root lá). Lê os servidores de
`inventario/certificados.json` do `qion-operacao` (um por instância; cada Origin CA do inventário é conferido no
servidor dele), resolve o IP pela API do provedor com a credencial da conta no cofre (`contas/.env.<conta>.enc`) e
entra como `root` com `~/.ssh/qion_deploy` (`--ssh-key` troca). Só lê: `ufw status verbose`, `ufw show added` e o
certificado servido em `127.0.0.1:443`.

| Nível | Achado | O que fazer |
|---|---|---|
| CRITICO | `ufw` inativo, entrada não negada por padrão ou faixa de `deploy/nginx-http.conf` sem regra na 443 | Rodar de novo `deploy/configurar-firewall-cliente.sh` no servidor (`docs/runbook_deploy_producao_beta.md`, "Referência: comandos de operação diária") |
| CRITICO | Serial servido diferente do inventário, ou certificado servido ilegível | Rotação incompleta: `docs/runbook_deploy_multicliente.md` §1.5 |
| CRITICO | IP não resolvido ou SSH que falha | Nada foi conferido nesse servidor: corrigir o cofre da conta, a `instancia` do inventário ou a chave e repetir |
| ALERTA | Faixa fora de `nginx-http.conf` ainda liberada na 443, ou outra regra na 80/443 sem comentário `cloudflare` | Faixa retirada: reexecutar o script (ele apaga as faixas retiradas). Regra manual: entender por que existe antes de apagar com `ufw delete` |

**Códigos de saída:** 0 = tudo OK; 1 = ALERTA; 2 = algum CRITICO, nenhum servidor ou erro inesperado (sem traceback,
porque a mensagem pode conter o IP). O IP nunca é impresso; a origem de uma regra manual sai como `<origem>`.

## 8. Disco e manutenção do banco no aviso do backup (Healthchecks)

Itens 24.100 e 19.68 do Backlog QiON. O aviso do backup (o check do Healthchecks cuja URL fica em
`/etc/qion/backup-heartbeat.url`) também avisa dois problemas, com o texto no corpo do ping; o texto aparece
no evento do Healthchecks e na notificação.

- **Disco quase cheio:** o `deploy/backup.sh` confere o uso do disco de `/var/qion/backups` depois do backup
  local. A partir de 80% (`LIMITE_DISCO_PCT`, no começo do script), grava `AVISO: disco N% ocupado em ...` no
  log e manda `/fail` com esse texto no lugar do ping de sucesso. O aviso se repete todo dia até o uso baixar.
- **Manutenção do banco que falhou:** o `deploy/manutencao-sqlite.sh` (semanal e mensal) manda `/fail` com
  `manutenção do SQLite (<modo>) falhou na linha N` quando um passo falha. O backup do dia seguinte devolve o
  aviso a "em dia": o e-mail da falha é o registro, e o detalhe fica em `/var/log/qion-manutencao.log`.
- **Atualização mensal da cadeia ICP-Brasil** (item 19.46): o `scripts/icp_bundle.py deploy` da tarefa do dia 1,
  às 05:00, manda `/fail` com `ICP-Brasil: ...` quando descarta uma raiz fora da lista ou uma AC sem cadeia, ou
  quando falha (o bundle instalado continua valendo). Raiz nova do ITI: `docs/manual_configuracao.md`, "Raízes
  aceitas no bundle". O detalhe fica em `/opt/qion/data/logs/icp_refresh.log`.
- Servidor sem `/etc/qion/backup-heartbeat.url` (como o `app.qion.site`): os avisos ficam só nos logs.

### 8.1 Limite do journal e limpeza única (servidores que já existem)

Servidor novo já recebe o limite de 500 MB do journal (`deploy/journald-qion.conf`, instalado pelo
cloud-init dos clientes e pelo `setup-vps.sh`); sem ele, o journald guarda até 10% do disco, no máximo 4 GB.
Nos servidores que já existem, depois de instalada a versão com o item 24.100, como root:

```bash
df -h /
install -D -m 0644 /opt/qion/deploy/journald-qion.conf /etc/systemd/journald.conf.d/qion.conf
systemctl restart systemd-journald
journalctl --vacuum-size=500M
journalctl --disk-usage
```

O `--vacuum-size` não apaga o arquivo do journal que está em uso: logo depois, o `--disk-usage` pode mostrar um
pouco mais de 500 MB, o que é esperado. O excesso sai quando o journald trocar de arquivo.

Limpeza única, à mão, uma vez por servidor:

```bash
apt-get clean
apt-get -s autoremove --purge | grep '^Remv'
uname -r
```

Se a lista do `apt-get -s` tiver só kernels antigos e pacotes sem uso, e nenhum deles for o kernel de
`uname -r`, rodar `apt-get autoremove --purge -y`. Qualquer outro pacote na lista: parar e não remover.
Anotar o `df -h /` do começo e o do fim.

### 8.2 Horário da tarefa mensal da cadeia ICP (servidores que já existem)

A tarefa mensal passou das 03:00 para as 05:00 do dia 1, depois do backup (03:00) e da manutenção mensal
(04:30), para o ping de sucesso do backup não apagar o aviso dela. Servidor novo já recebe o horário novo pelo
cloud-init. Nos servidores que já existem, depois de instalada a versão com o item 19.46, como root:

```bash
sudo -u qion /opt/qion/venv/bin/python /opt/qion/scripts/icp_schedule.py install
crontab -u qion -l | grep QiON_ICP_Refresh
```

Esperado: uma linha só, começando com `0 5 1 * *` (o `install` troca a linha antiga, sem duplicar).

### 8.3 Rotação dos logs do backup e da manutenção (servidores que já existem)

Servidor novo já recebe a regra de rotação (`deploy/logrotate-qion.conf`, instalada em `/etc/logrotate.d/qion`
pelo cloud-init dos clientes e pelo `setup-vps.sh`); sem ela, `/var/log/qion-backup.log` e
`/var/log/qion-manutencao.log` só crescem. Nos servidores que já existem, depois de instalada a versão com o item
24.110, como root:

```bash
install -D -m 0644 /opt/qion/deploy/logrotate-qion.conf /etc/logrotate.d/qion
logrotate -d /etc/logrotate.d/qion 2>&1 | grep -i error
ls -l /etc/logrotate.d/qion /var/log/qion-backup.log /var/log/qion-manutencao.log
```

Esperado: o `grep` sem nenhuma linha; a regra com dono `root` e modo `-rw-r--r--`; os dois logs com dono `qion` e
modo `-rw-r-----`. A rotação roda na tarefa diária do `logrotate` do Ubuntu; a primeira troca de arquivo acontece
cerca de uma semana depois da instalação. O cron continua gravando no mesmo caminho, e o arquivo novo nasce com o
mesmo dono e modo.

## 9. Avisos da política de segurança das telas (CSP)

Desde a 2ª etapa do item 24.120, toda tela do sistema sai com o cabeçalho `Content-Security-Policy` (política em
`app/csp.py`): o navegador **bloqueia** o que a política não permite (código no próprio HTML, como `onclick=` e
`<script>` sem `src` e sem o nonce, endereço de fora da lista) e avisa o servidor. Antes, desde o item 24.10, o
cabeçalho era só de relatório (`Content-Security-Policy-Report-Only`): o navegador não bloqueava nada e só avisava. O
`/static/` servido pelo nginx segue só de relatório (§9.1). O aviso chega em `POST /csp-relatorio` e vira uma linha no
journal, sem dado da tela: modo, diretiva, origem do que foi (ou seria) bloqueado, caminho da página e do arquivo com
os números trocados por `:n` e a linha. Cada combinação de modo, diretiva, origem e página entra uma vez por processo,
até o serviço reiniciar: as contagens abaixo somam as repetições depois de cada reinício, não os acessos. Um aviso
`modo=report` de uma aba antiga não esconde o bloqueio igual (`modo=enforce`) que chegue depois.

O `modo=` diz o que o navegador fez: `enforce` (a política valia e **bloqueou**), `report` (só relatório: o `/static/`
ou uma aba aberta antes da instalação) ou vazio (o navegador não informa; o Firefox, por exemplo). As linhas gravadas
antes da versão com a política valendo têm o formato antigo, `CSP (só relatório): diretiva=…`, sem `modo=`; os
comandos abaixo pegam os dois formatos.

Para ver o que apareceu (como root), com o início do período no `--since` (ex.: `--since "2026-12-21 22:00"`):

Resumo por modo, diretiva e origem, sem a página nem o arquivo:

```bash
journalctl -u qion --since "-7days" | grep -E "CSP \((aviso|só relatório)\)" \
  | sed -E -e 's/.*CSP \([^)]*\): //' -e 's/ pagina=.*//' \
  | sort | uniq -c | sort -rn
```

Detalhe por página, para olhar um caso:

```bash
journalctl -u qion --since "-7days" | grep -E "CSP \((aviso|só relatório)\)" \
  | sed -E 's/.*CSP \([^)]*\): //' | sort | uniq -c | sort -rn
```

Cada aviso com a hora (primeira coluna), para separar o que veio antes e depois de uma instalação:

```bash
journalctl -u qion --since "-7days" -o short-iso | grep -E "CSP \((aviso|só relatório)\)" \
  | sed -E 's/^([^ ]+) .*CSP \([^)]*\): /\1 /'
```

Reinícios do serviço no mesmo período (instalação de versão ou reinício manual), sem cortar a linha:

```bash
journalctl -u qion --since "-7days" -o short-iso | grep -E "systemd\[1\]: (Started|Stopped) "
```

**O que pede ação.** Aviso com `modo=enforce` (ou vazio) de uma página servida pela versão instalada, depois da hora
da instalação, que não se encaixe em nenhum dos casos abaixo: alguma coisa da tela foi bloqueada. Abra a tela, veja
se algum botão ou campo deixou de funcionar e registre no backlog, com a linha do aviso (sem endereço IP). Os
outros avisos não pedem correção no sistema.

**Aba aberta antes da instalação.** Uma aba carregada antes da troca de versão segue com a política e o HTML da página
que já tinha, até ser recarregada: depois da instalação da versão com a política valendo, ela ainda manda avisos só de
relatório (`modo=report`, ou sem `modo=` no formato antigo). Desde a 1ª etapa do item 24.120 (v1.81.2), estilo em
`style=`/`<style>` e fonte `data:` não geram aviso (a política os libera) e as telas não têm mais código no HTML
(`onclick=`, `<script>` sem `src`, `hx-on`, filtro no `hx-trigger`): aviso de estilo, de fonte `data:`, de atributo
(`script-src-attr`) ou de `eval` vem de uma aba assim. Para confirmar pelo log do nginx (como root, no servidor), ache
o envio do aviso e veja se o mesmo endereço pediu a página pouco antes; sem o pedido da página desde a instalação, a
aba é antiga:

```bash
grep -F "POST /csp-relatorio" /var/log/nginx/qion_timing.log | tail -n 20
grep -F "<endereço do envio>" /var/log/nginx/qion_timing.log | grep -E '"(GET|POST) ' | tail -n 40
```

O endereço do envio fica no servidor: não copie para o backlog nem para relatório.

**Script injetado pela Cloudflare.** Com a proteção contra robôs da Cloudflare (JavaScript Detections), toda página
HTML recebe, no fim do corpo, um `<script>` sem `src` que cria um quadro `about:blank` e escreve nele outro script,
que carrega `/cdn-cgi/challenge-platform/`. Na leitura de 12/12/2026 (5 servidores, desde 10/12) eram esses quase
todos os avisos de telas internas e do login (`script-src-elem` `inline` com `arquivo=` igual à página e a última
linha dela, e `pagina=about`). Desde o item 24.120, o cabeçalho das telas leva um `nonce` novo a cada página
(`script-src 'self' 'nonce-…'`; as telas do QiON não usam o nonce): pela documentação oficial da Cloudflare
("JavaScript detections", consultada em 12/12/2026), ela lê o nonce do cabeçalho e o põe nos scripts que injeta; as
leituras de 15/12 e 18/12/2026 confirmaram que os avisos desse script pararam. Se voltar a aparecer aviso desse tipo
numa página atual, a Cloudflare deixou de pôr o nonce e, com a política valendo, o script dela é bloqueado: a tela
continua funcionando, mas a detecção de robôs da Cloudflare não roda naquela página; registre no backlog. Conferência
na hora (de qualquer máquina, com o domínio do servidor): o valor do nonce do cabeçalho tem de aparecer também no
`<script>` da Cloudflare.

```bash
curl -s -D /tmp/cab.txt -o /tmp/login.html https://<dominio>/identity/login
grep -io "'nonce-[^']*'" /tmp/cab.txt
grep -o 'nonce="[^"]*"' /tmp/login.html
```

Sem nenhum `nonce="…"` na página, a Cloudflare não pôs o nonce. A página `/static/offline.html`, que o nginx serve
com a política só de relatório e sem nonce (§9.1), pode ter esse aviso, com `modo=report`: não pede correção.

**Outros avisos que não pedem correção.**

- `script-src-elem` com `arquivo=` vazio: código injetado pelo navegador (extensão, navegador embutido do WhatsApp ou
  do Instagram). Até a versão com o item 19.171, vinha também do quadro da Cloudflare quando a página de login entrava
  dentro de um trecho da tela (sessão encerrada durante um pedido do htmx); depois dela, esse caso não deve aparecer.
- Endereço de fora (`bloqueado=` com outro domínio, como `connect.facebook.net`) numa página que não o pede: também
  código do navegador embutido de outro aplicativo.
- Diretiva com o texto inteiro da política (`diretiva=script-src 'self' 'nonce-…'`) e `bloqueado=` vazio: navegador
  antigo, que não informa a diretiva efetiva (na leitura de 18/12/2026, um Chrome 99 que só pedia páginas, sem tentar
  entrar).

### 9.1 Cabeçalhos do `/static/` nos servidores que já existem

O nginx serve `/static/` direto do disco, sem passar pelo app, e o `add_header` desse `location` anula os do
bloco `server`. Desde a 1ª etapa do item 24.120, `deploy/nginx.conf` e o cloud-init dos clientes repetem ali os
cabeçalhos de segurança do app (`app/main.py`) e a política CSP (`app/csp.py`), só de relatório
(`Content-Security-Policy-Report-Only`) e sem o nonce; isso cobre também `/static/offline.html`. A 2ª etapa do item
24.120 põe a política valendo só nas telas, pelo app: o `/static/` (arquivos do próprio sistema e a página sem
conexão) continua só de relatório, e a instalação dessa versão não pede nada no nginx. Servidor novo já recebe as
linhas pelo cloud-init. A atualização de versão não recopia o bloco `server` (só o `deploy/nginx-http.conf`), então,
como nas seções 8.1 a 8.3, nos servidores que ainda não tiverem as linhas (instalação anterior à v1.81.2), como root:

1. Achar o arquivo do bloco `server` (nos servidores criados pelo cloud-init, `/etc/nginx/sites-available/qion`):

   ```bash
   grep -rl "location /static/" /etc/nginx/
   ```

2. Guardar uma cópia e, no `location /static/` desse arquivo, logo depois da linha do
   `Strict-Transport-Security`, colar as 6 linhas do mesmo `location` de `/opt/qion/deploy/nginx.conf` (do
   comentário do item 24.120 até a linha do `Content-Security-Policy-Report-Only`), com o recuo do arquivo:

   ```bash
   cp -a /etc/nginx/sites-available/qion /root/qion-nginx-antes-24-120
   grep -n -A7 "location /static/" /opt/qion/deploy/nginx.conf
   ```

3. Conferir e aplicar (se o `nginx -t` falhar, voltar a cópia e não recarregar):

   ```bash
   nginx -t && systemctl reload nginx
   curl -sI https://<dominio>/static/offline.html | grep -i -E "x-frame-options|content-security-policy"
   ```

Esperado: `X-Frame-Options: SAMEORIGIN` e `Content-Security-Policy-Report-Only` com a política das telas sem o nonce
(as telas recebem um nonce novo a cada página; o `/static/` não). O `reload` troca os processos do nginx aos poucos:
se o `curl` logo depois dele vier sem os cabeçalhos, espere alguns segundos e repita o `curl` antes de concluir que
falhou (na instalação da v1.81.2, num dos servidores, a 1ª conferência veio sem os cabeçalhos e a repetição, segundos
depois, veio certa).

## 10. Limite das telas sem sessão (item 25.5)

Três barreiras, desde a versão que levou o item 25.5 do painel Backlog QiON:

- **nginx** (`deploy/nginx-http.conf`, recopiado na atualização de versão): os `POST` de `/identity/login`,
  `/identity/recuperar-senha` e `/identity/recuperar-senha/confirmar` têm um limite por endereço de 10 por minuto, com
  folga de 10. Acima disso, o nginx responde 429 ("Too Many Requests") sem chegar ao app. As outras rotas não contam.
- **Login** (`app/services/identity.py`, tabela `tentativas_login`): 5 senhas erradas seguidas para o mesmo e-mail,
  vindas do mesmo endereço, fecham esse e-mail **só para esse endereço** por 15 minutos ("Muitas tentativas de
  acesso"). Outro endereço entra. A mensagem de falha é a mesma para e-mail sem conta, usuário inativo e senha errada.
  Trocar a senha não desfaz o bloqueio: quem se bloqueou e recuperou a senha espera o fim dos 15 minutos naquele
  endereço ou entra de outra rede.
- **Recuperação de senha:** no máximo 3 pedidos de código por usuário por hora (o 4º não cria código nem mensagem e a
  tela responde igual); cada código novo invalida os anteriores; códigos com mais de um dia são apagados.

O endereço do login, e o que fica gravado no consentimento do WhatsApp, vem do cabeçalho `X-Real-IP` que o
`location /` do nginx grava
(`proxy_set_header X-Real-IP $remote_addr;`, em `deploy/nginx.conf` e no modelo dos servidores de cliente; o teste
`tests/deploy/test_nginx_x_real_ip.py` exige a linha). O app confia nesse cabeçalho quando o pedido chega de
`127.0.0.1`. **Sem a linha, o nginx repassa o `X-Real-IP` que o próprio visitante mandar:** quem troca o valor a cada
tentativa nunca é bloqueado pelo app, e sobra só o limite do nginx. Servidor sem a linha pede correção na mesma janela
da versão: como root, acrescente a linha no `location /` do QiON em `/etc/nginx/sites-enabled/`, rode `nginx -t` e
`systemctl reload nginx`, e registre o servidor no relatório da versão. Conferência, como root, em cada servidor:

```bash
# -R maiúsculo: o arquivo de sites-enabled é um link simbólico, e o -r não o segue
grep -Rn "X-Real-IP" /etc/nginx/sites-enabled/
grep -c "limiting requests" /var/log/nginx/error.log
grep -F '" 429 ' /var/log/nginx/qion_timing.log | tail -n 20
```

Esperado: uma linha `proxy_set_header X-Real-IP $remote_addr;` no `location /` do QiON. As duas contagens mostram
quantas vezes o limite do nginx agiu e de onde; endereço de clínica cliente entre eles pede conversa com a clínica
antes de mudar o número.
