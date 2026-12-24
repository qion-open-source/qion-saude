# QiON — Deploy Multi-Cliente: Runbook de Provisionamento (Vultr)

**Cloudflare for SaaS (Custom Hostnames) + Vultr (instância dedicada por cliente, conta própria por cliente no provedor)**

> **Ferramenta da operação gerenciada da QiON.** Este runbook usa as contas, os domínios e as chaves da QiON (por
> exemplo, a zona `qion.site` na Cloudflare) e só alcança os servidores que a QiON administra; não dá acesso a
> instalações de terceiros. Quem instala o QiON por conta própria adapta os passos à própria infraestrutura (veja
> `deploy/README.md`).

> Runbook de cliente novo da QiON: a Vultr é o único provedor de VPS oferecido
> (`docs/contrato_prestacao_servicos.md` §3.4), na região escolhida pelo cliente (Anexo I.2 do contrato). Mesma
> arquitetura de `docs/runbook_deploy_multicliente.md` (DigitalOcean, mantido como suporte técnico), trocando apenas a
> CLI/API de provisionamento de VPS; as seções idênticas ficam lá e são citadas abaixo.
> Objetivo: abrir uma instância QiON isolada (VPS própria + banco SQLite próprio) para um cliente novo, em domínio próprio do cliente (ex. `app.exemplo.com.br`, `app.outro-exemplo.com.br`), sem repetir manualmente o runbook de `docs/runbook_deploy_producao_beta.md` a cada cliente.
> Pré-requisito: `docs/runbook_deploy_producao_beta.md` já executado ao menos uma vez (conta Cloudflare com a zona `qion.site`, chave SSH `qion_deploy`) — este runbook reaproveita essa base e não a substitui.
> Cada cliente tem a **própria conta na Vultr** (decisão de Augusto, 28/09/2026, item 19.16); um mesmo cliente pode ter várias instâncias na mesma conta (ex.: grupo com várias clínicas isoladas). Ver `docs/runbook_gestao_segredos.md` § Cofre de operação.
> Tempo estimado: Fase 0 (por conta de cliente nova) — 15-20 minutos. Fase 1 (Cloudflare for SaaS, uma vez) — já feita. Fase 3 (abrir um cliente novo) — 10-15 minutos por cliente depois disso.

---

## Visão geral da arquitetura

Cada cliente recebe uma **instância dedicada** (VPS própria, banco SQLite próprio, backup próprio) — isolamento total de processo e de disco, sem multi-tenant em banco compartilhado. O roteamento por domínio próprio do cliente é feito via **Cloudflare for SaaS** (recurso "Custom Hostnames" da zona `qion.site`, já existente) — esta camada é **idêntica** à do runbook DigitalOcean, mesma API, não muda entre provedores: o cliente cria **um único registro CNAME** no DNS que já usa (sem delegar nameservers), a Cloudflare emite e renova o certificado TLS automaticamente para esse hostname, e cada Custom Hostname aponta (via `custom_origin_server`) diretamente para o IP da instância daquele cliente — sem proxy reverso adicional inspecionando `Host`.

A base do sistema (Python 3.12, GTK/Pango/Cairo do WeasyPrint, nginx, usuário `qion`, diretórios `/var/qion/*`) é instalada pelo próprio `cloud-init` (`deploy/preparar-base-cliente.sh`) num Ubuntu 22.04 limpo — não depende mais de um snapshot montado antes. Abrir um cliente novo vira: criar uma instância nova (a partir de um Ubuntu limpo, ou de um snapshot da conta, se a conta tiver um — ver Fase 2) + `cloud-init` que instala a base (se necessário) e cuida da parte específica do cliente (usuário, diretórios, código da versão do QiON, `.env`, migrations, start do serviço) + uma chamada à API da Cloudflare para cadastrar o Custom Hostname. O script `deploy/provisionar_cliente_vultr.py` (Fase 3) automatiza essa sequência.

Isso é ortogonal ao modelo de papéis (`docs/especificacao_identity_multiusuario.md`): cada cliente aqui é uma instância própria, e **dentro** dela o modelo de administrador/profissional/colaborador se aplica normalmente — inclusive o WhatsApp Business exclusivo do administrador é configurado pelo próprio cliente, dentro do próprio sistema, sem relação com este runbook.

---

## Fase 0 — Pré-requisitos (repetível a cada conta de cliente nova)

Cada cliente novo — ou o primeiro cliente de um grupo que terá várias instâncias na mesma conta —
exige uma conta Vultr própria. Esta fase roda **uma vez por conta**, não uma vez só para todo o
sistema.

| Item | Status |
|---|---|
| `docs/runbook_deploy_producao_beta.md` executado (conta Cloudflare com zona `qion.site`, chave SSH `qion_deploy`) | ✓ (uma vez, ver Fase 1) |
| Conta Vultr do cliente, com meio de pagamento e saldo | ver 0.1 |
| Service User de automação nessa conta, com API key de escopo mínimo | ver 0.2 |
| `contas/.env.<conta>.enc` gravado no cofre de operação (`qion-operacao`) | ver 0.3 |
| Permissões conferidas com `deploy/prova_provisionamento_vultr.py` (sem `--executar`) | ver 0.4 |
| Repositório `ACAMODESTO/qion` (configurável por `QION_REPO_GIT`), com deploy key somente-leitura criada por instância pelo provisionador; exige `gh` autenticado na máquina de quem provisiona | `deploy/deploy_key_github.py` |
| `httpx` disponível no Python da máquina do dev (já é dependência do projeto, `requirements.txt:6`) | ✓ |

### 0.1 Abrir a conta Vultr do cliente

Criar (ou usar) a conta Vultr própria desse cliente, com meio de pagamento cadastrado e saldo
suficiente para a instância (ver "Resumo de custos"). Nunca reaproveitar a conta de outro cliente —
cada cliente/grupo tem a própria (regra de negócio confirmada por Augusto em 28/09/2026).

### 0.2 Criar o Service User de automação e a API key

1. Na conta do cliente, em **Account → Service Users** (não **Users** — Service User é o tipo
   correto para automação, sem login interativo), criar um usuário novo com as **policies
   mínimas**: gerenciar instâncias (`Instances`) e chaves SSH (`SSH Keys`). Sem acesso a billing,
   Users, Kubernetes, Object Storage, Load Balancer, Container Registry, firewall ou tickets.
2. Gerar a **API key** desse Service User (`Account → API` dentro do contexto do Service User, ou
   `my.vultr.com/settings/#settingsapi` autenticado como ele) — esta é a chave que vai para
   `VULTR_API_KEY` no cofre de operação.
3. Em **Access Control**, deixar o filtro por IP **desligado** (colaboradores com IP dinâmico) —
   regra registrada em `CLAUDE.md` § Chamadas à API de provedor de nuvem; compensada pelo escopo
   mínimo da policy e pelo isolamento por conta de cliente.
4. Não é necessário instalar `vultr-cli`: os scripts de provisionamento (Fase 3) e de prova (Fase 2)
   falam diretamente com a API REST v2 via `httpx` (`deploy/vultr_api.py`).

### 0.3 Gravar a conta no cofre de operação

Seguir `docs/runbook_gestao_segredos.md` § Cofre de operação para gravar
`contas/.env.<conta>.enc` no repositório privado `qion-operacao`, com:

```
PROVEDOR=vultr
VULTR_API_KEY=<chave do Service User, passo 0.2>
```

`<conta>` é o nome curto usado em `--conta` pelos scripts (`^[a-z0-9][a-z0-9-]{1,40}$`) — listar os
arquivos `contas/.env.*.enc` é listar as contas (`deploy/contas_provedor.listar_contas()`). Não é
mais preciso anotar o ID da chave SSH na Vultr à mão: a chave `qion_deploy` é resolvida (e
cadastrada, se ainda não existir na conta) automaticamente pelos scripts
(`deploy/vultr_api.resolver_chave_ssh`).

### 0.4 Conferir as permissões

```powershell
python deploy/prova_provisionamento_vultr.py --conta <conta> --release-tag <tag-de-referencia>
```

Sem `--executar`, o comando só lê: mostra o status HTTP de cada endpoint testado
(`/instances`, `/ssh-keys`, `/plans`, `/snapshots`) e o custo estimado contra o teto padrão. Esperado:
`200` em todos os endpoints, saída `0`. Ver Fase 2 para a execução completa (cria e destrói uma
instância descartável).

---

## Fase 1 — Cloudflare for SaaS: habilitar na zona `qion.site` (uma vez, conta da própria QiON)

Idêntico ao runbook DigitalOcean (`docs/runbook_deploy_multicliente.md` Fase 1) — habilitar o
recurso Cloudflare for SaaS e o fallback origin (`gateway.qion.site`) não dependem do provedor de
VPS, nem da conta do cliente: é sempre a mesma conta Cloudflare da própria QiON, para todos os
clientes. Se a Fase 1 já foi executada para o runbook DigitalOcean, **não repetir** — é a mesma
zona e o mesmo fallback origin. Credenciais em `plataforma/.env.cloudflare.enc` no cofre de operação
(`CF_API_TOKEN`, `CF_ZONE_ID`) — ver `docs/runbook_gestao_segredos.md` § Cofre de operação. O
certificado Origin CA **não** é mais um wildcard configurado aqui uma vez: cada cliente recebe o
próprio, emitido automaticamente pelo provisionador na Fase 3 (`docs/runbook_deploy_multicliente.md`
§1.3, item 19.32 — isolamento total entre clientes) — este mesmo `CF_API_TOKEN` autentica também
essa emissão. Antes da 1ª instância de produção, conferir a Fase 1 e o token só com leitura:
`python deploy/origin_ca_cloudflare.py verificar` (`docs/runbook_deploy_multicliente.md` §1.4). A rotação e a
reemissão do certificado de um cliente são idênticas, independem do provedor (`docs/runbook_deploy_multicliente.md` §1.5).

---

## Fase 2 — Prova do provisionamento (por conta, antes do 1º cliente real da conta)

Depois da Fase 0 (conta e credenciais prontas), antes de abrir o primeiro cliente real naquela
conta, rodar a prova automatizada — cria e destrói sozinha uma instância descartável, confirmando
que o `cloud-init` termina, a release sobe e o serviço responde, sem deixar recurso órfão:

```powershell
python deploy/prova_provisionamento_vultr.py --conta <conta> --release-tag <tag-conhecida-boa> --executar
```

**Aprovação obrigatória antes de rodar com `--executar`** (`CLAUDE.md` § Chamadas à API de provedor
de nuvem): rodar primeiro sem `--executar` (planejamento — não cria nada), mostrar a Augusto o plano
impresso (conta, região, plano, custo estimado, teto) e só então rodar com `--executar` depois da
aprovação explícita dele para aquela execução.

O que o script faz: gera um slug de prova (`prova<AAAAMMDDhhmm>`), cria uma instância
`<slug>-prova` (nome que nunca termina em `-qion`, para não ser confundida com cliente real pelo
Passo 13.1 de `docs/prompt_governanca_versao.md` nem por `deploy/listar_clientes_provedores.py`), a
partir de um Ubuntu 22.04 limpo (ou do snapshot da conta, com `--snapshot-id` — ver subseção
abaixo); conecta por SSH e confere `cloud-init status --wait`, o clone do código, a tag correta
(`sudo -u qion git describe --tags`), `systemctl is-active qion`, `nginx -t`, resposta HTTP em `127.0.0.1:8000`,
`ufw status` ativo com a 443 só para faixas específicas (nunca `Anywhere`) e ausência de `QION:` no log do
cloud-init; espera o marcador `/var/lib/qion/provisionamento-concluido`,
gravado no último passo do `runcmd`, e falha se o log do cloud-init tiver `config-scripts-user: FAIL`
(`runcmd` interrompido); grava um relatório JSON em
`deploy/_gerado_prova-<slug>.json` (sem IP, sem chave, sem segredo). Quando alguma verificação falha,
o relatório passa a trazer também `diagnostico` (status/versão do cloud-init, usuário `qion`, árvore
de `/opt`, cauda do log e do log de erros) e `user_data` (tamanho e hash SHA-256 do cloud-init
enviado) — nunca IP nem segredo, sempre redigidos. E **sempre**, mesmo em falha ou Ctrl+C, destrói a
instância, remove a deploy key temporária e apaga o `known_hosts` temporário (o `cloud-init` só existe em
memória). Saída `0` = tudo certo; `1` =
alguma verificação falhou mas a limpeza funcionou; `2` = a limpeza falhou — `RECURSO ÓRFÃO` impresso
com o id do recurso para remoção manual imediata.

O script de base (`deploy/preparar-base-cliente.sh`) usa `NEEDRESTART_MODE=l` — no modo `a`, o needrestart
reiniciava o `cloud-final.service` no meio do `runcmd` (prova de 01/10/2026, 11:18) — e grava
`/etc/apt/apt.conf.d/90qion-lock-timeout` (`DPkg::Lock::Timeout "600"`), para o `apt-get` esperar o lock do
dpkg que o `unattended-upgrades` do primeiro boot segura (prova de 01/10/2026, 12:36); o `apt-get update` tenta
de novo por até 10 min, e o `apt-get upgrade`, os `apt-get install` e o `add-apt-repository`, por até 5 min (um
503 do Launchpad em 04/11/2026 deixou uma instância sem base).

Teto de custo por execução: `--teto-usd` (padrão US$ 0,05, que pode ser aumentado por execução conforme o porte do cliente) e `--duracao-max-min` (padrão 45 min) —
o comando recusa rodar se o custo estimado (preço por hora do plano × horas) passar do teto.

### Snapshot opcional (conta com várias instâncias)

Para uma conta que vai abrir várias instâncias (ex.: grupo com várias clínicas isoladas), montar um
snapshot da imagem-base é uma otimização opcional — sem ele, cada instância nova gasta alguns
minutos a mais instalando a base no primeiro boot (`deploy/preparar-base-cliente.sh`), o que já é
suficiente na maioria dos casos. Para montar o snapshot (não há script — passos manuais, mesma
API REST v2 da Vultr):

1. Criar uma instância temporária "builder" (`POST /v2/instances`, `os_id=1743` = Ubuntu 22.04 x64,
   sem `label`/`hostname` de cliente).
2. Rodar `deploy/preparar-base-cliente.sh` nela via SSH (o mesmo script que o `cloud-init` roda
   automaticamente). O certificado Origin CA **não** entra no snapshot — cada cliente recebe o
   próprio, emitido pelo provisionador a cada instância nova (Fase 1), inclusive quando criada a
   partir deste snapshot.
3. Tirar o snapshot (`POST /v2/snapshots` com o `instance_id`), aguardar `status == "complete"`
   (`GET /v2/snapshots`), anotar o **snapshot ID**.
4. Destruir a instância builder (`DELETE /v2/instances/{id}`).
5. Usar esse snapshot ID em `--snapshot-id` na Fase 3 (e na Fase 2, para a prova refletir o que os
   clientes reais vão usar).

Repetir só quando houver mudança de dependência de sistema (nova versão do Python, nova lib do
WeasyPrint) — não a cada release de código do QiON (isso é Fase 3/5).

---

## Fase 3 — Script de provisionamento por cliente

### 3.1 Arquivos deste runbook

- `deploy/provisionar_cliente_vultr.py` — script principal, mesma assinatura de CLI de `deploy/provisionar_cliente.py` (`--conta`, `--slug`, `--dominio`, `--contato-email`, `--release-tag`, `--snapshot-id` opcional, `--apenas-poll`), trocando internamente a chamada de provedor para a API REST v2 da Vultr via `deploy/vultr_api.py`.
- `deploy/cloud-init-cliente.yaml.tmpl` — **mesmo template**, reaproveitado sem modificação (não depende de provedor); instala a base via `deploy/preparar-base-cliente.sh` quando a instância não vem de snapshot.
- Não há template de nginx separado: o `server{}` vai dentro do `cloud-init` (`write_files`), como no runbook DigitalOcean (`docs/runbook_deploy_multicliente.md` §3.1).

### 3.2 Credenciais (cofre de operação, nunca em arquivo versionado)

Nenhuma variável de ambiente manual — o script lê direto do cofre de operação
(`docs/runbook_gestao_segredos.md` § Cofre de operação):

- `--conta <conta>` → `contas/.env.<conta>.enc` (Fase 0.3) → `VULTR_API_KEY` daquela conta.
- `plataforma/.env.cloudflare.enc` (Fase 1) → `CF_API_TOKEN`, `CF_ZONE_ID` — a mesma conta Cloudflare
  da QiON para todos os clientes, independente da conta Vultr de cada um.

### 3.3 Rodar o provisionamento

```powershell
python deploy/provisionar_cliente_vultr.py `
  --conta exemplo `
  --slug exemplo `
  --dominio app.exemplo.com.br `
  --contato-email contato@exemplo.com.br `
  --release-tag v1.53.0
  # --snapshot-id <snapshot-id-da-fase-2>   (opcional — só se a conta tiver montado um)
```

Sem `--executar` o script só planeja e não cria nada: permissões da API key, região e plano, custo por
hora contra `--teto-usd` (padrão US$ 0,05), nenhuma instância `<slug>-qion` na conta, `verificar` da
Cloudflare e Custom Hostname e registro de origem ainda livres. Mostrar o plano a Augusto e, com a
aprovação explícita dele, repetir o comando com `--executar` e com `--regiao`/`--tamanho` fixados nos
valores do plano aprovado (`CLAUDE.md` § Chamadas à API de provedor de nuvem).

O script (detalhado no arquivo, comentado passo a passo):

1. Gera um `QUION_ADMIN_SECRET` aleatório e monta o `cloud-init` a partir do template (Fase 3.1), preenchendo `__SLUG__`, `__RELEASE_TAG__`, o script de base e o certificado Origin CA — idêntico ao script DigitalOcean. O segredo só vai para o `.env` da instância; o script não o exibe.
2. Resolve região e plano antes de emitir o certificado Origin CA (`deploy/vultr_api.resolver_regiao_plano`): sem `--regiao`/`--tamanho`, procura um plano de exatamente 2 GB em `sao`, depois `scl`, depois `mia` (o mais barato entre os de 2 GB); só se nenhuma das três tiver 2 GB, aceita o menor plano acima de 2 GB, de novo na ordem `sao` → `scl` → `mia` (ordem geográfica, não latência medida — ver nota abaixo); com `--regiao`/`--tamanho`, usa os valores informados (erro se o plano não estiver disponível na região). `POST https://api.vultr.com/v2/instances` com `region=<região resolvida>`, `plan=<plano resolvido>`, `snapshot_id=<snapshot>` (se `--snapshot-id`) ou `os_id=1743` (Ubuntu 22.04 x64, se não), `sshkey_id=[<id resolvido/criado por `deploy/vultr_api.resolver_chave_ssh`>]`, `user_data=<cloud-init em base64>` — cria a instância; o `cloud-init` roda no primeiro boot: instala a base se necessário, clona a tag do repositório `qion` com a deploy key da instância, grava `.env`, ativa o template nginx com o `__SLUG__` certo, roda as migrations, inicia o `systemd`. Antes de ativar o nginx, `deploy/configurar-firewall-cliente.sh` configura o `ufw`: entrada negada por padrão, SSH (22) aberto e 443 só das faixas da Cloudflare (as `set_real_ip_from` de `deploy/nginx-http.conf`); a 80 fica fechada. Sem isso, numa instância Vultr (que já vem com o `ufw` ativo e só a 22 liberada) a Cloudflare responde 522 (item 19.38). Depois do firewall, o `sshd -t` confere a configuração e o `sshd` é recarregado com `/etc/ssh/sshd_config.d/01-qion-sem-senha.conf` (gravado pelo `write_files`, junto com `ssh_pwauth: false`): SSH só por chave, sem senha, inclusive para o root (item 24.130).
3. Faz *poll* de `GET /v2/instances/{id}` até `status == "active"` e `power_status == "running"`, para obter o `main_ip` definitivo da instância.
4. Cria o registro A com proxy `<slug>.origins.qion.site` → IP da instância (`POST /zones/{zone_id}/dns_records`) e chama a API da Cloudflare (`POST /zones/{zone_id}/custom_hostnames`) com `hostname=<dominio>`, `ssl.method=http`, `ssl.type=dv` e `custom_origin_server=<slug>.origins.qion.site` (a Cloudflare não aceita IP como origem; sem `custom_origin_sni`, recurso Enterprise) — idêntico ao script DigitalOcean, mesma API Cloudflare.
5. Faz *poll* do status (`GET /zones/{zone_id}/custom_hostnames/{id}`) até `ssl.status == "active"` (tipicamente minutos, depende do cliente criar o CNAME — ver 3.4). Com `ssl.status == "active"`, confere `https://<dominio>/` de fora (até 40 tentativas a cada 15 s, sem seguir redirect): aceita 200, 301, 302, 303, 307 ou 308. Se não responder, imprime o aviso, mantém os recursos e sai com 1 (ver checklist de go-live).
6. Imprime o resumo: IP da instância, hostname interno (`<slug>.origins.qion.site`) e o resultado do acesso externo; só quando o certificado ainda não está `active`, o **CNAME exato que o cliente deve criar** (`<dominio> CNAME gateway.qion.site`).

- A ordem `sao` → `scl` → `mia` é geográfica (proximidade do Brasil), não latência medida; serve de base
  para o cliente comparar preço e latência entre as regiões da Vultr; a região é escolha do cliente (Anexo I.2
  do contrato).
- O clone tem até 5 tentativas, 30 s entre elas (cada nova tentativa grava `QION: nova tentativa do clone`); se todas falharem, o `cloud-init` para no passo 1 e grava `QION: clone falhou` em `/var/log/cloud-init-output.log` da instância.
- O `pip install` das dependências tem até 3 tentativas, 30 s entre elas; se todas falharem, o `cloud-init` para no passo 2 e grava `QION: dependências falharam` no mesmo log.
- Se qualquer passo falhar depois da emissão do certificado Origin CA e antes de o Custom Hostname ficar cadastrado, o script desfaz o que já criou, na ordem inversa: remove o registro de origem (se já criado), destrói a instância (se já criada), remove a deploy key e revoga o certificado; o que não puder ser desfeito sai no log como `RECURSO ÓRFÃO`, com o id. O `cloud-init` é enviado em base64 direto da memória, sem arquivo em `deploy/`.
- Chamadas `GET` à API da Vultr têm até 3 tentativas em erro de rede (esperas de 2 s e 4 s); `POST` e `DELETE` nunca são repetidos. Sem resposta no `POST /instances`, o script procura a instância pelo label antes de desistir, para não deixar uma instância criada sem limpeza.
- A deploy key de um cliente desligado sai com `deploy/desprovisionar_cliente.py` (Fase 6).
- O clone continua com a deploy key depois da publicação AGPLv3: os servidores clonam o `ACAMODESTO/qion`, que segue
  privado; a cópia pública (`qion-open-source/qion-saude`) não entra no deploy (`docs/protocolo_governanca_github.md`, D5).

### 3.4 Enviar ao cliente o registro CNAME

Idêntico ao runbook DigitalOcean (`docs/runbook_deploy_multicliente.md` Fase 3.4):

```
Tipo: CNAME
Nome: app (ou o subdomínio escolhido)
Valor: gateway.qion.site
```

A validação do certificado (`ssl.status`) só fica `active` depois que esse CNAME propagar — o script de provisionamento pode ser reexecutado com `--apenas-poll --slug <slug> --dominio <dominio>` para só checar o status e o acesso a `https://<dominio>/` (saída 0 só com os dois OK) sem recriar a instância.

### 3.5 Confirmar acesso

```bash
curl -s -o /dev/null -w "%{http_code}" https://<dominio>/
# Esperado: 200 ou um redirect (301, 302, 307 ou 308) para a tela de login/setup
```

---

## Fase 4 — Pós-provisionamento por cliente

Idêntico ao runbook DigitalOcean (`docs/runbook_deploy_multicliente.md` Fase 4) — primeiro acesso via `/identity/setup` com o código de primeiro acesso do resumo do provisionador, bundle ICP-Brasil, backup, configuração de WhatsApp Business e cobrança por link de pagamento (Asaas) seguem exatamente o mesmo procedimento, nenhum passo depende do provedor de VPS. O backup externo no B2 e o aviso de backup parado seguem as Fases 7.1 e 7.2 de `docs/runbook_deploy_producao_beta.md`.

### 4.1 Nome e logomarca do cliente (opcional)

Para o sistema mostrar o nome e a logomarca do cliente no lugar de QiON (telas, e-mails e PDFs novos), a instância recebe 5 arquivos e 2 variáveis no `.env` (regras do nome em `app/marca.py` e em `docs/manual_configuracao.md`). Imagens e nomes de clientes nunca entram no repositório: os originais ficam fora dele, na máquina de operação.

1. Prepare `icone.png`, `logo.png`, `favicon.png` (32×32), `icon-192.png` (192×192) e `icon-512.png` (512×512), no formato dos arquivos de `app/static/img/marca/`, e anote o md5 de cada um.
2. Envie e instale no servidor:

```bash
# no computador de operação
ssh <alvo> "rm -rf /tmp/marca-qion"
scp -r <pasta-com-os-5-arquivos> <alvo>:/tmp/marca-qion
# no servidor
sudo install -d -o qion -g qion -m 755 /var/qion/marca
sudo install -o qion -g qion -m 644 /tmp/marca-qion/*.png /var/qion/marca/
md5sum /var/qion/marca/*.png   # Esperado: os 5 md5 do passo 1
rm -rf /tmp/marca-qion
```

3. Grave as variáveis e reinicie. O nome vai entre aspas duplas; nome com apóstrofo pede outra forma de aspas no `printf`.

```bash
sudo cp -p /opt/qion/.env /opt/qion/.env.antes-marca
sudo sed -i '/^QUION_MARCA_NOME=/d;/^QUION_MARCA_DIR=/d' /opt/qion/.env
printf '\n%s\n%s\n' 'QUION_MARCA_NOME="<nome>"' 'QUION_MARCA_DIR=/var/qion/marca' | sudo tee -a /opt/qion/.env >/dev/null
sudo stat -c '%U:%G %a' /opt/qion/.env   # Esperado: qion:qion 600
sudo -u qion /opt/qion/venv/bin/python /opt/qion/deploy/conferir_segredo_de_sessao.py /opt/qion/.env \
  && sudo systemctl restart qion && sleep 3 && systemctl is-active qion   # Esperado: active
sudo journalctl -u qion --since "-2 min" --no-pager | grep -i "marca\|inválido"   # Esperado: nada
```

4. Se o endereço passa pela Cloudflare, limpe o cache dos 5 endereços `https://<dominio>/static/img/marca/<arquivo>` (Caching › Purge Cache › Custom Purge). Depois confira pelo endereço público, que passa pelo nginx: o bloco `location ~ ^/static/img/marca/…` de `deploy/cloud-init-cliente.yaml.tmpl` manda os 5 arquivos ao app; sem ele, o nginx entrega os do QiON direto do disco.

```bash
for f in icone.png logo.png favicon.png icon-192.png icon-512.png; do
  printf '%s ' "$f"; curl -s "https://<dominio>/static/img/marca/$f" | md5sum
done
# Esperado: os 5 md5 do passo 1
```

Instância criada antes de o bloco existir no modelo: `grep -c 'static/img/marca' /etc/nginx/sites-available/qion` dá 0. Copie o bloco do modelo para o `server` da porta 443, antes de `location /static/`, e rode `sudo nginx -t && sudo systemctl reload nginx`. Desfazer: `sudo cp -p /opt/qion/.env.antes-marca /opt/qion/.env` e reiniciar com o comando do passo 3, que confere antes o segredo de sessão; apague a cópia depois de conferir. A pasta entra no backup diário (`marca/`, `deploy/backup.sh`) e volta pelo §4 de `docs/runbook_restore_backup.md`; o `.env` não entra, então um servidor recriado precisa do passo 3 de novo.

---

## Fase 5 — Atualização de versão entre clientes (rolling update)

Como o código não fica na base (instalada pelo `cloud-init` ou, opcionalmente, num snapshot da conta — Fase 2), atualizar a versão de um cliente é o mesmo procedimento de `docs/runbook_deploy_producao_beta.md` (seção "Referência: comandos de operação diária"), por instância:

```bash
ssh -i ~/.ssh/qion_deploy root@<ip-do-cliente> "
  cd /opt/qion && sudo -u qion git fetch --tags &&
  sudo -u qion git show v1.25.0:deploy/conferir_segredo_de_sessao.py | sudo -u qion venv/bin/python -I - /opt/qion/.env &&
  sudo -u qion git checkout v1.25.0 &&
  sudo -u qion venv/bin/pip install -r requirements.txt &&
  systemctl restart qion &&
  bash /opt/qion/deploy/atualizar-nginx-conf.sh
"
```

A 2ª linha confere o `QUION_ADMIN_SECRET` com o `deploy/conferir_segredo_de_sessao.py` da versão nova e para antes do
checkout se ele estiver ausente, de exemplo ou com menos de 32 caracteres, porque com ele o QiON não sobe (item
19.165). Tag que ainda não tem o conferidor mostra um erro do `git show` e segue sem a conferência.

`deploy/atualizar_clientes_vultr.py` itera sobre uma lista de clientes ativos (`--clientes-json`) e aplica a mesma tag em lote, por SSH, com relatório de sucesso/falha por cliente e sem rollback automático — ver o próprio script para o formato do JSON de entrada.

Re-snapshotar (subseção "Snapshot opcional" da Fase 2), quando a conta usa snapshot, só é necessário para mudança de dependência de sistema, não para release de código.

---

## Fase 6 — Encerramento de um cliente (offboarding) ou de uma instância temporária de teste

`deploy/desprovisionar_cliente.py` remove, nesta ordem, o que o provisionador criou: o Custom Hostname do
domínio, o registro A com proxy `<slug>.origins.qion.site`, a instância `<slug>-qion` na conta do cliente,
a deploy key `<slug>-qion` no GitHub e os certificados Origin CA ainda válidos de `<slug>.origins.qion.site`;
por último, tira o cliente do inventário de certificados. Cada remoção é conferida por uma nova leitura na
API. Serve aos dois provedores: o `PROVEDOR` da conta no cofre decide entre a API da Vultr e o `doctl` da
DigitalOcean. Credenciais: as do provisionador (Fase 3.2) e o `gh` autenticado com administração do
repositório.

1. Backup final, só para cliente real: `cd / && sudo -u qion /opt/qion/deploy/backup.sh` (ou copiar `/var/qion/backups/` inteiro para fora antes de destruir). Instância temporária de teste (`docs/runbook_importacao_legado.md`, seção 4): dispensado.
2. Planejamento (não remove nada):

   ```powershell
   python deploy/desprovisionar_cliente.py --conta exemplo --slug exemplo --dominio app.exemplo.com.br
   ```

   Mostra cada recurso a remover, com o id, e as conferências: o Custom Hostname aponta para
   `<slug>.origins.qion.site`; há no máximo uma instância `<slug>-qion` na conta; no inventário, a conta, o
   provedor, a instância e o domínio batem com os informados. Uma conferência em `FALHA` impede a
   execução. Mostrar o plano a Augusto.
3. Com a aprovação explícita de Augusto (`CLAUDE.md`), repetir o comando com
   `--executar --confirmar <slug> --backup-final feito` (cliente real) ou `--backup-final dispensado`
   (instância de teste). Um passo que falha não interrompe os demais: o script sai com 1, lista o que
   ficou e mantém o inventário; rodar de novo remove só o que sobrou. O que continuar pendente sai à mão
   (abaixo).
4. Com saída 0, commitar o `inventario/certificados.json` no `qion-operacao`.
5. Orientar o cliente a remover o registro CNAME do próprio DNS (opcional, não é responsabilidade da
   operação). Numa instância temporária, o endereço de teste pode ficar no DNS do cliente para a próxima
   rodada: o provisionador só exige livres o Custom Hostname, o registro de origem e o nome da instância.

Remoção à mão, por Augusto, só para o que o script deixou pendente (o `CLAUDE.md` só deixa o Claude Code
remover instância pelos scripts de `deploy/`):

- Custom Hostname: `DELETE /zones/{zone_id}/custom_hostnames/{id}`; registro de origem:
  `DELETE /zones/{zone_id}/dns_records/{id}` (credenciais em `plataforma/.env.cloudflare.enc`).
- Certificado Origin CA (`cert_id` de `python deploy/inventario_certificados.py listar`): `python deploy/origin_ca_cloudflare.py revogar --cert-id <id>`; depois, `python deploy/inventario_certificados.py remover --hostname <slug>.origins.qion.site` e commitar o `qion-operacao`.
- Instância: `curl -X DELETE "https://api.vultr.com/v2/instances/<instance-id>" -H "Authorization: Bearer $VULTR_API_KEY"` (a chave é a `VULTR_API_KEY` da conta desse cliente, decifrada do cofre — `docs/runbook_gestao_segredos.md`; nunca hardcode nem deixe em variável de ambiente permanente).
- Deploy key: `gh api repos/<repo>/keys` (localizar o título `<slug>-qion`) e `gh api -X DELETE repos/<repo>/keys/<id>`.

---

## Referência: comandos de operação diária (por cliente)

Faixas de IP da Cloudflare mudaram: rodar de novo `configurar-firewall-cliente.sh` em cada servidor (o script apaga sozinho as faixas retiradas) (`docs/runbook_deploy_producao_beta.md`, "Referência: comandos de operação diária").

```bash
# Status do serviço de um cliente
ssh -i ~/.ssh/qion_deploy root@<ip-do-cliente> "systemctl status qion"

# Logs em tempo real
ssh -i ~/.ssh/qion_deploy root@<ip-do-cliente> "journalctl -u qion -f"

# Listar todas as instâncias de clientes, por conta (Vultr e DigitalOcean)
python deploy/listar_clientes_provedores.py

# Listar todos os Custom Hostnames cadastrados
curl -s -H "Authorization: Bearer $CF_API_TOKEN" \
  "https://api.cloudflare.com/client/v4/zones/$CF_ZONE_ID/custom_hostnames" | jq '.result[] | {hostname, ssl_status: .ssl.status}'
```

---

## Resumo de custos (por cliente, além do já existente para `app.qion.site`)

| Item | Plano | Custo mensal |
|---|---|---|
| Vultr instância dedicada (>= 2 GB, região escolhida automaticamente pelo script — `sao`/`scl`/`mia`) | Cloud Compute | custo do plano impresso pelo planejamento |
| Cloudflare Custom Hostname (a partir do 101º cliente) | Pay-as-you-go | US$0,10 |
| Certificado Origin CA por cliente | Gratuito | R$0 |
| Snapshot (imagem-base, opcional) | Gratuito (uso limitado) | R$0 |
| **Total por cliente** | | **~US$10-10,10/mês** |

---

## Checklist de go-live por cliente

- [ ] Instância criada (Ubuntu 22.04 limpo ou snapshot da conta)
- [ ] Certificado Origin CA emitido para o cliente e entrada no inventário commitada no `qion-operacao` (offboarding usa o `cert_id` de lá)
- [ ] `cloud-init` concluído sem erro (`cloud-init status --wait` na instância)
- [ ] Firewall ativo com 22 aberta e 443 só da Cloudflare (`ufw status` na instância)
- [ ] SSH só por chave: `sshd -T | grep -E '^(passwordauthentication|kbdinteractiveauthentication|permitrootlogin) '` como root na instância → `no`, `no` e `without-password`
- [ ] Registro A com proxy `<slug>.origins.qion.site` → IP da instância na zona `qion.site`
- [ ] Custom Hostname cadastrado na Cloudflare com `custom_origin_server` = `<slug>.origins.qion.site` (sem `custom_origin_sni`)
- [ ] Cliente criou o CNAME (`<dominio> → gateway.qion.site`)
- [ ] `ssl.status == active` no Custom Hostname
- [ ] `https://<dominio>/` acessível (200 ou redirect 301, 302, 307, 308)
- [ ] Bundle ICP-Brasil instalado e cron de refresh mensal configurado
- [ ] Backup diário confirmado (`crontab -l` como `qion`)
- [ ] Se o cliente usa B2: backup externo (Fase 7.1 de `docs/runbook_deploy_producao_beta.md`, "Upload B2 OK" no log) e aviso de backup parado no Healthchecks (Fase 7.2)
- [ ] Uptime do domínio do cliente na conta DigitalOcean do cliente, com as 2 regras (`docs/runbook_monitoramento.md` §2); na Vultr não há alerta de CPU, RAM ou disco (§1.2 do mesmo runbook)
- [ ] Primeiro usuário (`administrador`) cadastrado pelo cliente via `/identity/setup`, com o código de primeiro acesso do resumo do provisionador
- [ ] Cliente orientado a configurar o próprio WhatsApp Business, se aplicável
- [ ] Cópia do código (Cláusula 9.4 do contrato): repositório GitHub criado pelo cliente, com o QiON convidado com acesso de escrita; clone em `C:\Dev\copias-codigo\<conta>`; primeira cópia da versão instalada pelo Passo 15 de `docs/prompt_governanca_versao.md` (Gate E). Se o contrato não tem a Cláusula 9.4: registro na seção "Cópia do código (Cláusula 9.4)" de `docs/clientes/<cliente>/operacao_sistema.md`, e o Passo 15 pula a conta
