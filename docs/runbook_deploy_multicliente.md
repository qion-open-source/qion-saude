# QiON — Deploy Multi-Cliente: Runbook de Provisionamento

**Cloudflare for SaaS (Custom Hostnames) + DigitalOcean (Droplet dedicada por cliente, conta própria por cliente no provedor)**

> **Ferramenta da operação gerenciada da QiON.** Este runbook usa as contas, os domínios e as chaves da QiON (por
> exemplo, a zona `qion.site` na Cloudflare) e só alcança os servidores que a QiON administra; não dá acesso a
> instalações de terceiros. Quem instala o QiON por conta própria adapta os passos à própria infraestrutura (veja
> `deploy/README.md`).

> **Fora da oferta a cliente novo:** a QiON implanta cliente novo só na Vultr
> (`docs/contrato_prestacao_servicos.md` §3.4; runbook `docs/runbook_deploy_multicliente_vultr.md`). Este runbook e
> `deploy/provisionar_cliente.py` seguem mantidos como suporte técnico, para quem implanta o QiON por conta própria, e
> como referência das seções que o runbook da Vultr cita como idênticas.

> Objetivo: abrir uma instância QiON isolada (VPS própria + banco SQLite próprio) para um cliente novo, em domínio próprio do cliente (ex. `app.exemplo.com.br`, `app.outro-exemplo.com.br`), sem repetir manualmente o runbook de `docs/runbook_deploy_producao_beta.md` a cada cliente.
> Pré-requisito: `docs/runbook_deploy_producao_beta.md` já executado ao menos uma vez (conta Cloudflare com a zona `qion.site`, chave SSH `qion_deploy`) — este runbook reaproveita essa base e não a substitui.
> Cada cliente tem a **própria conta na DigitalOcean** (decisão de Augusto, 28/09/2026, item 19.16); um mesmo cliente pode ter várias Droplets na mesma conta. Ver `docs/runbook_gestao_segredos.md` § Cofre de operação. A prova automatizada de provisionamento (`deploy/prova_provisionamento_vultr.py`) é só Vultr por enquanto — para DigitalOcean, seguir a Fase 3.5 (confirmação manual de acesso).
> Tempo estimado: Fase 0 (por conta de cliente nova) — 10-15 minutos. Fase 1 (Cloudflare for SaaS, uma vez) — já feita. Fase 3 (abrir um cliente novo) — 10-15 minutos por cliente depois disso.

---

## Visão geral da arquitetura

Cada cliente recebe uma **Droplet dedicada** (VPS própria, banco SQLite próprio, backup próprio) — isolamento total de processo e de disco, sem multi-tenant em banco compartilhado. O roteamento por domínio próprio do cliente é feito via **Cloudflare for SaaS** (recurso "Custom Hostnames" da zona `qion.site`, já existente): o cliente cria **um único registro CNAME** no DNS que já usa (sem delegar nameservers), a Cloudflare emite e renova o certificado TLS automaticamente para esse hostname, e cada Custom Hostname aponta (via `custom_origin_server`) diretamente para o IP da Droplet daquele cliente — sem proxy reverso adicional inspecionando `Host`.

A base do sistema (Python 3.12, GTK/Pango/Cairo do WeasyPrint, nginx, usuário `qion`, diretórios `/var/qion/*`) é instalada pelo próprio `cloud-init` (`deploy/preparar-base-cliente.sh`) num Ubuntu 22.04 limpo — não depende mais de um snapshot montado antes. Abrir um cliente novo vira: criar uma Droplet nova (a partir de um Ubuntu limpo, ou de um snapshot da conta, se a conta tiver um — ver Fase 2, opcional) + `cloud-init` que instala a base (se necessário) e cuida da parte específica do cliente (usuário, diretórios, código da versão do QiON, `.env`, migrations, start do serviço) + uma chamada à API da Cloudflare para cadastrar o Custom Hostname. O script `deploy/provisionar_cliente.py` (Fase 3) automatiza essa sequência.

Isso é ortogonal ao modelo de papéis (`docs/especificacao_identity_multiusuario.md`): cada cliente aqui é uma instância própria, e **dentro** dela o modelo de administrador/profissional/colaborador se aplica normalmente — inclusive o WhatsApp Business exclusivo do administrador é configurado pelo próprio cliente, dentro do próprio sistema, sem relação com este runbook.

> **Vultr:** o fluxo é equivalente na Vultr, o provedor de cliente novo da QiON — apenas a CLI de
> provisionamento muda. Vide [`docs/runbook_deploy_multicliente_vultr.md`](./runbook_deploy_multicliente_vultr.md).

---

## Fase 0 — Pré-requisitos (repetível a cada conta de cliente nova)

Cada cliente novo — ou o primeiro cliente de um grupo que terá várias Droplets na mesma conta —
exige uma conta DigitalOcean própria. Esta fase roda **uma vez por conta**, não uma vez só para
todo o sistema. `doctl` fica instalado uma vez na máquina do dev, mas **sem** `doctl auth init`
fixando um contexto global — o token de cada conta vai só no `env` do subprocesso, por chamada
(`deploy/provisionar_cliente.py:_rodar_doctl`), nunca na linha de comando nem em log.

| Item | Status |
|---|---|
| `docs/runbook_deploy_producao_beta.md` executado (conta Cloudflare com zona `qion.site`, chave SSH `qion_deploy`) | ✓ (uma vez, ver Fase 1) |
| `doctl` instalado na máquina do dev (sem `doctl auth init` global) | ver 0.1 |
| Conta DigitalOcean do cliente, com meio de pagamento e saldo | ver 0.2 |
| Personal Access Token dessa conta | ver 0.2 |
| Chave SSH `qion-deploy` cadastrada nessa conta (mesma chave pública de todas as contas) | ver 0.3 |
| `contas/.env.<conta>.enc` gravado no cofre de operação (`qion-operacao`) | ver 0.4 |
| Repositório `ACAMODESTO/qion` (configurável por `QION_REPO_GIT`), com deploy key somente-leitura criada por instância pelo provisionador; exige `gh` autenticado na máquina de quem provisiona | `deploy/deploy_key_github.py` |
| `httpx` disponível no Python da máquina do dev (já é dependência do projeto, `requirements.txt:6`) | ✓ |

### 0.1 Instalar o `doctl`

```powershell
winget install DigitalOcean.doctl
```

### 0.2 Abrir a conta e gerar o Personal Access Token

Criar (ou usar) a conta DigitalOcean própria desse cliente, com meio de pagamento cadastrado e
saldo suficiente (ver "Resumo de custos"). Em
https://cloud.digitalocean.com/account/api/tokens, gerar um **Personal Access Token** com escopo de
leitura/escrita em Droplets e SSH Keys — esta é a chave que vai para `DIGITALOCEAN_TOKEN` no cofre
de operação (passo 0.4). Nunca reaproveitar a conta de outro cliente.

### 0.3 Cadastrar a chave SSH `qion-deploy` na conta

Diferente da Vultr (chave por ID), o `doctl` referencia a chave pelo **nome**
(`_SSH_KEY_PADRAO = "qion-deploy"` em `deploy/provisionar_cliente.py`) — cadastrar a mesma chave
pública `qion_deploy.pub` em **Settings → Security → SSH Keys** dessa conta, com o nome exato
`qion-deploy`. Ao contrário da Vultr, o `doctl` não cadastra essa chave automaticamente.

### 0.4 Gravar a conta no cofre de operação

Seguir `docs/runbook_gestao_segredos.md` § Cofre de operação para gravar
`contas/.env.<conta>.enc` no repositório privado `qion-operacao`, com:

```
PROVEDOR=digitalocean
DIGITALOCEAN_TOKEN=<token do passo 0.2>
```

`<conta>` é o nome curto usado em `--conta` pelos scripts (`^[a-z0-9][a-z0-9-]{1,40}$`).

### 0.5 Gerar o token de API da Cloudflare (uma vez, conta da própria QiON)

1. Acesse https://dash.cloudflare.com/profile/api-tokens → **Create Token**.
2. Template **Custom Token** → permissões **Zone → SSL and Certificates → Edit** (Custom Hostnames faz parte deste escopo) e **Zone → DNS → Edit** (registro A da origem de cada cliente, item 19.36), restritas à zona `qion.site`.
3. Gravar em `plataforma/.env.cloudflare.enc` no cofre de operação (`CF_API_TOKEN`, `CF_ZONE_ID`) — a mesma conta Cloudflare da QiON para todos os clientes, independente da conta DigitalOcean/Vultr de cada um. Ver `docs/runbook_gestao_segredos.md` § Cofre de operação.

---

## Fase 1 — Cloudflare for SaaS: habilitar na zona `qion.site` (uma vez)

### 1.1 Habilitar o recurso

No painel Cloudflare, na zona `qion.site`: **SSL/TLS** → **Custom Hostnames** → **Enable Cloudflare for SaaS** (primeiros 100 hostnames são gratuitos; acima disso, US$0,10/mês cada — irrelevante para o número de clientes esperado).

### 1.2 Criar o "fallback origin"

O fallback origin é o hostname que **todo cliente** vai apontar via CNAME — é fixo, criado uma única vez:

1. **DNS** → **Records** → **Add record**: tipo `A`, nome `gateway`, valor um IP qualquer válido (ex. o IP do Droplet principal `app.qion.site` já existente) — este registro só existe para servir de alvo do fallback origin; na prática, todo tráfego que chega com um Custom Hostname válido é roteado pelo `custom_origin_server` daquele hostname específico (Fase 3), não por este A record.
2. Em **SSL/TLS → Custom Hostnames → Settings**, defina o **Fallback origin** como `gateway.qion.site`.
3. Informe este valor (`gateway.qion.site`) a cada cliente novo como o destino do CNAME dele (Fase 3.3).

### 1.3 Certificado de origem por cliente

Decisão de Augusto (28/09/2026, item 19.32): isolamento total entre clientes — cada cliente recebe
o próprio certificado Origin CA, nunca mais um wildcard compartilhado (a chave privada de um
certificado wildcard ficaria acessível, em texto claro, no `user_data` de toda conta de cliente e no
disco de toda VPS — um vazamento em qualquer cliente comprometeria todos). O provisionador (Fase 3,
`deploy/origin_ca_cloudflare.py`) gera a chave privada (ECDSA P-256) e o CSR em memória, e emite o
certificado pela API da Cloudflare (`POST /certificates`, `request_type=origin-ecc`, hostname único
`<slug>.origins.qion.site`) usando o mesmo token `CF_API_TOKEN` da Fase 0.5 — escopo **Zone → SSL
and Certificates → Edit**, confirmado na documentação oficial da Cloudflare como suficiente para
autenticar o endpoint Origin CA (as Origin CA Keys legadas, `X-Auth-User-Service-Key`, são
descontinuadas em 30/09/2026; a API Token já é o caminho recomendado). A chave privada nunca toca
disco no dev: nasce em memória e vai direto para o `write_files` do `cloud-init` daquela instância —
nenhum arquivo local, nenhum `deploy/origin-ca/*.pem`. O `cloud-init` inteiro também fica em memória
(`deploy/provisionamento_comum.py`); como o `doctl` exige arquivo, o provisionador DigitalOcean grava
um temporário e o apaga logo depois do `droplet create`, com sucesso ou falha (item 19.33).

Cada Droplet de cliente responde por SNI a `<slug>.origins.qion.site`. Esse nome **precisa** de um
registro A com proxy na zona `qion.site` apontando para o IP da instância: a Cloudflare só aceita
hostname (registro A/AAAA/CNAME com proxy na conta do provedor SaaS) em `custom_origin_server`, nunca
IP. O provisionador cria o registro na Fase 3 e usa o mesmo nome em `custom_origin_server` (item
19.36). Não envia `custom_origin_sni`: o *SNI rewrite* só existe no plano Enterprise (a API responde
403, erro 1456) e, sem ele, a Cloudflare já usa o `custom_origin_server` como SNI, que é o nome do
certificado Origin CA da instância. O `cert_id` vigente fica no inventário versionado
(`inventario/certificados.json` no `qion-operacao`; `python deploy/inventario_certificados.py listar`), gravado
pelo provisionador. Revogar no offboarding (Fase 6):
`python deploy/origin_ca_cloudflare.py revogar --cert-id <id>`.

### 1.4 Conferir a Fase 1 e o token (só leitura, antes da 1ª instância de produção)

```powershell
python deploy/origin_ca_cloudflare.py verificar
```

Usa o `CF_API_TOKEN` e o `CF_ZONE_ID` do cofre de operação, só com `GET`, e nunca imprime o token.
Espera-se `OK` nas quatro linhas: `token_ativo` (`GET /user/tokens/verify` com status `active` — vale
para token de usuário, criado em My Profile → API Tokens), `fallback_origin` (`gateway.qion.site
(active)`), `permissao_dns` (leitura de `dns_records` na zona; a escrita só se prova ao criar o
registro) e `sem_wildcard_origem` (nenhum certificado de origem wildcard ativo na zona). Saída `0` só
com as quatro em `OK`; qualquer `FALHA` impede o provisionamento de produção até ser resolvida.

### 1.5 Rotação e reemissão do certificado de origem

Quando: chave privada comprometida ou exposta; certificado revogado por engano (sintoma: erro 526 na
Cloudflare); troca de hostname; vencimento (os certificados duram 5475 dias, por volta de 2041).

Como (planejamento, que só lê, e depois o mesmo comando com `--executar`, com aprovação de Augusto):

```powershell
python deploy/instalar_origin_ca.py --hostname <slug>.origins.qion.site --ip <ip-do-cliente> --revogar-anterior <cert_id antigo>
```

Sem `--aplicar-nginx`: o nginx do cliente já lê `/etc/ssl/qion-origin/`. O script emite o certificado novo,
troca os arquivos com backup, valida `nginx -t`, recarrega e confere o serial servido; só então revoga o
antigo. Falha em qualquer ponto restaura o backup e revoga o novo. O script atualiza sozinho o `cert_id`, o serial e o vencimento no inventário
(`inventario/certificados.json`): commitar o `qion-operacao` e conferir `https://<dominio>/`. Vale também para `app.qion.site` (com `--aplicar-nginx`
só na instalação inicial; ver `docs/runbook_deploy_producao_beta.md` §4.2).

---

## Fase 2 — Imagem-base (golden image, opcional): otimização para conta com várias Droplets

Montar um snapshot é **opcional** — sem ele, cada Droplet nova gasta alguns minutos a mais
instalando a base no primeiro boot (`deploy/preparar-base-cliente.sh`, rodado automaticamente pelo
`cloud-init`), o que já é suficiente na maioria dos casos. Só vale a pena para uma conta que vai
abrir várias Droplets (ex.: grupo com várias clínicas isoladas). Não há script — passos manuais.

### 2.1 Provisionar uma Droplet temporária "builder"

```powershell
doctl compute droplet create qion-builder `
  --region nyc1 --image ubuntu-22-04-x64 --size s-1vcpu-2gb `
  --ssh-keys qion-deploy --wait
```

### 2.2 Instalar dependências de sistema (sem domínio, sem certificado, sem código do QiON)

Conectar via SSH e rodar uma versão enxuta do `deploy/setup-vps.sh` — apenas os passos 1-5
(atualização, Python 3.12, nginx, usuário `qion`, diretórios `/var/qion/*`, swap de 2 GB);
**pular** os passos de domínio, certificado e systemd (isso é feito por cliente, na Fase 3, via
`cloud-init`).
Instalar também as dependências de sistema do WeasyPrint (`docs/runbook_deploy_producao_beta.md`
Fase 3.4 — `libpango-1.0-0`, `libpangocairo-1.0-0`, `libcairo2`, `libgdk-pixbuf-2.0-0`,
`libffi-dev`, `libxml2`, `libxslt1.1`, `fonts-liberation`, `fonts-dejavu`).

Copiar também `deploy/nginx-http.conf` para `/etc/nginx/conf.d/qion.conf` (log_format
`qion_timing` + gzip — compartilhado por todos os clientes servidos a partir desta imagem;
o `nginx.conf` do sistema já inclui `/etc/nginx/conf.d/*.conf`, não precisa ser editado).

Criar o `venv` e instalar `requirements.txt` **sem** clonar o repositório da aplicação (`python3.12 -m venv /opt/qion/venv && /opt/qion/venv/bin/pip install -r requirements.txt` a partir de um `requirements.txt` copiado avulso) — o código-fonte em si é buscado por cliente na Fase 3, para permitir escolher a tag/release por cliente sem precisar de um snapshot por versão.

### 2.3 Certificado Origin CA — não entra no snapshot

Diferente de antes (wildcard compartilhado), o certificado Origin CA **não** faz parte da
imagem-base: cada cliente tem o próprio (Fase 1.3), emitido pelo provisionador no momento em que a
instância é criada — inclusive quando criada a partir deste snapshot. Não há nada a instalar aqui.

Não é necessário pré-instalar um template de nginx separado na imagem-base: o `cloud-init` por cliente (Fase 3) já grava o `server{}` completo em `/etc/nginx/sites-available/qion` via `write_files`, com `server_name` = `<slug>.origins.qion.site` e o certificado daquele cliente, gravado em `/etc/ssl/qion-origin/` pelo próprio `cloud-init`.

### 2.4 Tirar o snapshot

```powershell
doctl compute droplet-action snapshot <droplet-id> --snapshot-name qion-base-1.24.5 --wait
doctl compute snapshot list --format ID,Name
```

Anotar o **snapshot ID** — usado opcionalmente pelo script de provisionamento (Fase 3, `--snapshot-id`) para pular a instalação da base.

### 2.5 Destruir a Droplet builder

```powershell
doctl compute droplet delete qion-builder --force
```

Repetir a Fase 2 (novo snapshot) sempre que houver mudança de dependência de sistema (nova versão do Python, nova lib do WeasyPrint) — **não** é necessário repetir a cada release de código do QiON (isso é Fase 3/5).

---

## Fase 3 — Script de provisionamento por cliente

### 3.1 Arquivos deste runbook

- `deploy/provisionar_cliente.py` — script principal (Python, mesmo padrão de CLI de `scripts/icp_bundle.py`/`icp_schedule.py`: `argparse`, `logging`, saída via `sys.exit`).
- `deploy/cloud-init-cliente.yaml.tmpl` — template de `cloud-init` consumido pelo script (placeholders `__SLUG__`, `__DOMINIO_INTERNO__`, `__DOMINIO_PUBLICO__`, `__RELEASE_TAG__`, `__ADMIN_SECRET__`, `__CONTACT_EMAIL__`); inclui, via `write_files`, tanto o `.env` do cliente quanto o `server{}` completo do nginx (usando o certificado Origin CA emitido para o cliente (Fase 1.3) — não há template de nginx separado). `__DOMINIO_INTERNO__` (`<slug>.origins.qion.site`) é usado apenas no `server_name` do nginx; `__DOMINIO_PUBLICO__` é o valor de `--dominio` (domínio público do cliente, ex.: `app.exemplo.com.br`) e alimenta `QUION_PUBLIC_BASE_URL=https://__DOMINIO_PUBLICO__` no `.env` gerado — usado no QR Code/link de verificação de documentos assinados impresso no PDF e também no link de pagamento e no botão do template de WhatsApp ao emitir uma cobrança (`emitir_cobranca()`, `app/services/pagamentos_cobranca.py`) — o provisionamento já cobre essa dependência automaticamente, nenhuma ação manual adicional é necessária para habilitar cobranças num cliente novo. Se essa variável for editada manualmente após o provisionamento (ex.: troca de domínio do cliente), é necessário conferir o segredo de sessão e reiniciar o processo (`sudo -u qion /opt/qion/venv/bin/python /opt/qion/deploy/conferir_segredo_de_sessao.py /opt/qion/.env && systemctl restart qion`) — o QiON não recarrega configuração em tempo de execução.

### 3.2 Credenciais (cofre de operação, nunca em arquivo versionado)

Nenhuma variável de ambiente manual — o script lê direto do cofre de operação
(`docs/runbook_gestao_segredos.md` § Cofre de operação):

- `--conta <conta>` → `contas/.env.<conta>.enc` (Fase 0.4) → `DIGITALOCEAN_TOKEN` daquela conta,
  passado ao `doctl` só no `env` do subprocesso (nunca na linha de comando nem em log).
- `plataforma/.env.cloudflare.enc` (Fase 0.5) → `CF_API_TOKEN`, `CF_ZONE_ID` — a mesma conta
  Cloudflare da QiON para todos os clientes.

### 3.3 Rodar o provisionamento

```powershell
python deploy/provisionar_cliente.py `
  --conta exemplo `
  --slug exemplo `
  --dominio app.exemplo.com.br `
  --contato-email contato@exemplo.com.br `
  --release-tag v1.53.0
  # --snapshot-id <snapshot-id-da-fase-2>   (opcional — só se a conta tiver montado um)
```

Sem `--executar` o script só planeja (Cloudflare, nomes livres, região/tamanho/imagem) e não cria nada.
Mostrar o plano a Augusto e, com a aprovação explícita dele, repetir o comando com `--executar`
(`CLAUDE.md` § Chamadas à API de provedor de nuvem).

O script (detalhado no arquivo, comentado passo a passo):

1. Gera um `QUION_ADMIN_SECRET` aleatório e monta o `cloud-init` a partir do template (Fase 3.1), preenchendo `__SLUG__`, `__RELEASE_TAG__`, o script de base e o certificado Origin CA. O segredo só vai para o `.env` da instância; o script não o exibe.
2. `doctl compute droplet create <slug>-qion --image <snapshot-id ou ubuntu-22-04-x64> --region nyc1 --size s-1vcpu-2gb --ssh-keys qion-deploy --user-data-file <cloud-init gerado> --wait` (token da conta só no `env`) — cria a Droplet; o `cloud-init` roda no primeiro boot: instala a base se necessário, clona a tag do repositório `qion` com a deploy key da instância, grava `.env`, ativa o template nginx com o `__SLUG__` certo, roda as migrations, inicia o `systemd`. Antes de ativar o nginx, `deploy/configurar-firewall-cliente.sh` configura o `ufw`: entrada negada por padrão, SSH (22) aberto e 443 só das faixas da Cloudflare (as `set_real_ip_from` de `deploy/nginx-http.conf`); a 80 fica fechada. Sem isso, numa instância Vultr (que já vem com o `ufw` ativo e só a 22 liberada) a Cloudflare responde 522 (item 19.38). Depois do firewall, o `sshd -t` confere a configuração e o `sshd` é recarregado com `/etc/ssh/sshd_config.d/01-qion-sem-senha.conf` (gravado pelo `write_files`, junto com `ssh_pwauth: false`): SSH só por chave, sem senha, inclusive para o root (item 24.130).
3. Cria o registro A com proxy `<slug>.origins.qion.site` → IP da droplet (`POST /zones/{zone_id}/dns_records`) e chama a API da Cloudflare (`POST /zones/{zone_id}/custom_hostnames`) com `hostname=<dominio>`, `ssl.method=http`, `ssl.type=dv` e `custom_origin_server=<slug>.origins.qion.site` (sem `custom_origin_sni`, recurso Enterprise). Se esse passo falhar, o script remove o registro, a deploy key e o certificado, e aponta a Droplet como `RECURSO ÓRFÃO` (remoção manual).
4. Faz *poll* do status (`GET /zones/{zone_id}/custom_hostnames/{id}`) até `ssl.status == "active"` (tipicamente minutos, depende do cliente criar o CNAME — ver 3.4). Com `ssl.status == "active"`, confere `https://<dominio>/` de fora (até 40 tentativas a cada 15 s, sem seguir redirect): aceita 200, 301, 302, 303, 307 ou 308. Se não responder, imprime o aviso, mantém os recursos e sai com 1 (ver checklist de go-live).
5. Imprime o resumo: IP da Droplet, hostname interno (`<slug>.origins.qion.site`) e o resultado do acesso externo; só quando o certificado ainda não está `active`, o **CNAME exato que o cliente deve criar** (`<dominio> CNAME gateway.qion.site`).

- O clone tem até 5 tentativas, 30 s entre elas (cada nova tentativa grava `QION: nova tentativa do clone`); se todas falharem, o `cloud-init` para no passo 1 e grava `QION: clone falhou` em `/var/log/cloud-init-output.log` da instância.
- O `pip install` das dependências tem até 3 tentativas, 30 s entre elas; se todas falharem, o `cloud-init` para no passo 2 e grava `QION: dependências falharam` no mesmo log.
- Se qualquer passo falhar depois da emissão do certificado Origin CA e antes de o Custom Hostname ficar cadastrado, o script desfaz o que já criou, na ordem inversa: remove o registro de origem (se já criado), aponta a Droplet como órfã (se já criada), remove a deploy key e revoga o certificado; o que não puder ser desfeito sai no log como `RECURSO ÓRFÃO`, com o id.
- A deploy key de um cliente desligado sai com `deploy/desprovisionar_cliente.py` (Fase 6).
- O clone continua com a deploy key depois da publicação AGPLv3: os servidores clonam o `ACAMODESTO/qion`, que segue
  privado; a cópia pública (`qion-open-source/qion-saude`) não entra no deploy (`docs/protocolo_governanca_github.md`, D5).

### 3.4 Enviar ao cliente o registro CNAME

O cliente cria, no provedor de DNS que já usa (não precisa mudar nameservers):

```
Tipo: CNAME
Nome: app (ou o subdomínio escolhido)
Valor: gateway.qion.site
```

A validação do certificado (`ssl.status`) só fica `active` depois que esse CNAME propagar — o script de provisionamento pode ser reexecutado com `--apenas-poll --slug <slug> --dominio <dominio>` para só checar o status e o acesso a `https://<dominio>/` (saída 0 só com os dois OK) sem recriar a Droplet.

### 3.5 Confirmar acesso

```bash
curl -s -o /dev/null -w "%{http_code}" https://<dominio>/
# Esperado: 200 ou um redirect (301, 302, 307 ou 308) para a tela de login/setup
```

---

## Fase 4 — Pós-provisionamento por cliente

- **Primeiro acesso:** `https://<dominio>/identity/setup` — o primeiro usuário cadastrado nasce `administrador` (conforme `docs/especificacao_identity_multiusuario.md`). O cadastro exige o **código de primeiro acesso** de uso único que o provisionador mostra só no resumo final (linha `Código de primeiro acesso`); o `.env` da instância guarda apenas o hash (`QUION_PRIMEIRO_ACESSO_HASH`) e, sem ele, o `/identity/setup` responde 403. Entregue o código ao administrador do cliente por canal direto; depois do primeiro cadastro ele não vale mais. Código perdido antes do primeiro cadastro: no servidor, `python3 /opt/qion/deploy/codigo_primeiro_acesso.py` mostra um código novo e a linha do hash; troque a linha `QUION_PRIMEIRO_ACESSO_HASH=` em `/opt/qion/.env` e rode `sudo -u qion /opt/qion/venv/bin/python /opt/qion/deploy/conferir_segredo_de_sessao.py /opt/qion/.env && systemctl restart qion` (confere antes o segredo de sessão).
- **Bundle ICP-Brasil:** o `cloud-init` gera o bundle no provisionamento com `scripts/icp_bundle.py deploy --url <QUION_ICP_CHAIN_URL> --out /var/qion/data/icp_brasil_bundle.pem` (a mesma URL do `.env`; a falha para o provisionamento, sem marcador de conclusão) e instala o refresh mensal com `scripts/icp_schedule.py install`. Conferir: `ls -l /var/qion/data/icp_brasil_bundle.pem`.
- **Backup e manutenção do SQLite:** o `cloud-init` cria `/var/log/qion-backup.log` e `/var/log/qion-manutencao.log` com dono `qion` e modo `0640` e agenda no crontab de `qion` o `deploy/backup.sh` (diário, 03:00) e o `deploy/manutencao-sqlite.sh` (semanal, domingo 04:00; mensal, dia 1 04:30; com `/bin/bash` na frente; horários no fuso do servidor, `America/Sao_Paulo`). Os dois logs giram toda semana, com 8 cópias, pela regra `deploy/logrotate-qion.conf`, instalada em `/etc/logrotate.d/qion` (`docs/runbook_monitoramento.md` §3). Nunca no crontab de `root`: os arquivos `-wal`/`-shm` do banco poderiam nascer com dono `root`. Conferir `crontab -l` como `qion` (4 linhas, com o refresh ICP) e, no dia seguinte, `tail /var/log/qion-backup.log`. O backup externo (Backblaze B2, conta do cliente) segue a Fase 7.1 de `docs/runbook_deploy_producao_beta.md` e, com ele, o aviso de backup parado (Healthchecks, conta do cliente) segue a Fase 7.2 do mesmo runbook; o `cloud-init` já cria `/etc/qion` (dono `qion`, `0700`) para o `rclone.conf`.
- **Fuso horário do servidor:** o QiON usa a hora do servidor nas regras de agenda, lembretes e fila do WhatsApp (`agora()` em `app/utils.py`), então o servidor fica em `America/Sao_Paulo`: o `cloud-init` define `timezone: America/Sao_Paulo` e reinicia o `cron` depois do crontab. Conferir: `timedatectl | grep "Time zone"` → `America/Sao_Paulo`. Servidor criado antes da v1.55.1 (em `Etc/UTC`), uma vez, como root: `timedatectl set-timezone America/Sao_Paulo`; `crontab -u qion -l | sed -e 's/^0 6 \* \* \* /0 3 * * * /' -e 's/^0 7 \* \* 0 /0 4 * * 0 /' -e 's/^30 7 1 \* \* /30 4 1 * * /' | crontab -u qion -`; `systemctl restart cron qion`. Conferir `crontab -u qion -l` (backup `0 3`, semanal `0 4`, mensal `30 4`; o refresh ICP `0 5 1 * *` não muda) e, com o aviso de backup da Fase 7.2 ligado, trocar no Healthchecks a agenda do check para `0 3 * * *` com fuso `America/Sao_Paulo` na mesma hora. O horário real do backup não muda (06:00 UTC = 03:00 em Brasília).
- **WhatsApp Business:** cada cliente configura o próprio número dentro do sistema (`identity/configuracoes/whatsapp`, exclusivo do papel administrador) — não há nada a fazer neste runbook de infraestrutura.
- **Cobrança por link de pagamento (Asaas):** nenhuma ação necessária no
  provisionamento — a cobrança nasce desligada. `QUION_PUBLIC_BASE_URL` já foi
  preenchida na Fase 3.1 e cobre também o link de pagamento;
  `QUION_PAGAMENTOS_FERNET_KEY` é gerada e gravada automaticamente no `.env`
  do cliente no primeiro uso (mesmo padrão de `QUION_WAPP_FERNET_KEY`, ver
  `get_fernet` em `app/services/pagamentos/crypto.py`). Quando o cliente tiver
  a conta no Asaas: acrescente `QUION_COBRANCA_HABILITADA=true` em
  `/opt/qion/.env`, rode `sudo -u qion /opt/qion/venv/bin/python /opt/qion/deploy/conferir_segredo_de_sessao.py /opt/qion/.env && systemctl restart qion`
  (confere antes o segredo de sessão), e o administrador cadastra
  a empresa de pagamento e a credencial em `identity/pagamentos/credenciais/`.
  A prova no ambiente de teste do Asaas segue
  `docs/runbook_homologacao_pagamentos_asaas_sandbox.md`.

---

## Fase 5 — Atualização de versão entre clientes (rolling update)

Como o código não fica no snapshot (Fase 2.2), atualizar a versão de um cliente é o mesmo procedimento de `docs/runbook_deploy_producao_beta.md` (seção "Referência: comandos de operação diária"), por Droplet:

> **Automatização (2026-08-30):** prefira `.github/workflows/deploy-multicliente.yml` — mesmo
> procedimento abaixo, acionado via `gh workflow run` a partir de um runner do GitHub Actions. Ver
> Passo 13.5-B de `docs/prompt_governanca_versao.md`. O comando `ssh` abaixo continua sendo a
> referência canônica e o caminho manual de fallback (seção 13.7 do protocolo de governança).

```bash
ssh -i ~/.ssh/qion_deploy root@<ip-do-cliente> "
  cd /opt/qion && sudo -u qion git fetch --tags &&
  sudo -u qion git show v1.25.0:deploy/conferir_segredo_de_sessao.py | sudo -u qion venv/bin/python -I - /opt/qion/.env &&
  sudo -u qion git checkout v1.25.0 &&
  sudo -u qion venv/bin/pip install -r requirements.txt &&
  systemctl restart qion
"
```

A 2ª linha confere o `QUION_ADMIN_SECRET` com o `deploy/conferir_segredo_de_sessao.py` da versão nova e para antes do
checkout se ele estiver ausente, de exemplo ou com menos de 32 caracteres, porque com ele o QiON não sobe (item
19.165). Tag que ainda não tem o conferidor mostra um erro do `git show` e segue sem a conferência.

Um script `deploy/atualizar_clientes.py` (mesmo padrão do provisionamento) pode iterar sobre a lista de clientes ativos e aplicar a mesma tag em lote, com relatório de sucesso/falha por cliente — **não incluído nesta primeira versão do runbook**, candidato a extensão futura se o número de clientes justificar.

Re-snapshotar (Fase 2) só é necessário para mudança de dependência de sistema, não para release de código.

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
- Certificado Origin CA **vigente** (Fase 1.3; se houve rotação pela §1.5, o `cert_id` é o último, lido de `python deploy/inventario_certificados.py listar`): `python deploy/origin_ca_cloudflare.py revogar --cert-id <id>`; depois, `python deploy/inventario_certificados.py remover --hostname <slug>.origins.qion.site` (leva junto o Custom Hostname dessa origem) e commitar o `qion-operacao`.
- Droplet: `doctl compute droplet delete <id> --force` (com `DIGITALOCEAN_ACCESS_TOKEN` da conta desse cliente, decifrado do cofre, no `env` do comando — nunca hardcode nem deixe em variável de ambiente permanente).
- Deploy key: `gh api repos/<repo>/keys` (localizar o título `<slug>-qion`) e `gh api -X DELETE repos/<repo>/keys/<id>`.

---

## Regra DP2 — scripts com permissão de execução no Git

Todo `*.sh` rastreado e todo arquivo de `.githooks/` ficam com modo `100755` no Git. No Windows
(`core.fileMode=false`) o Git grava arquivo novo como `100644` sem avisar; no Linux e no macOS o
Git ignora hook sem permissão de execução, e o script só roda com `bash` na frente. Para corrigir,
`git update-index --chmod=+x <arquivo>` (nunca `chmod` no disco, que no Windows não chega ao Git).
Verificador: `scripts/check_deploy_conformance.py` (regra DP2, lê `git ls-files -s`).

---

## Referência: comandos de operação diária (por cliente)

Faixas de IP da Cloudflare mudaram: rodar de novo `configurar-firewall-cliente.sh` em cada servidor (o script apaga sozinho as faixas retiradas) (`docs/runbook_deploy_producao_beta.md`, "Referência: comandos de operação diária").

```bash
# Status do serviço de um cliente
ssh -i ~/.ssh/qion_deploy root@<ip-do-cliente> "systemctl status qion"

# Logs em tempo real
ssh -i ~/.ssh/qion_deploy root@<ip-do-cliente> "journalctl -u qion -f"

# Listar todas as droplets/instâncias de clientes, por conta (DigitalOcean e Vultr)
python deploy/listar_clientes_provedores.py

# Listar todos os Custom Hostnames cadastrados
curl -s -H "Authorization: Bearer $CF_API_TOKEN" \
  "https://api.cloudflare.com/client/v4/zones/$CF_ZONE_ID/custom_hostnames" | jq '.result[] | {hostname, ssl_status: .ssl.status}'
```

---

## Resumo de custos (por cliente, além do já existente para `app.qion.site`)

| Item | Plano | Custo mensal |
|---|---|---|
| DigitalOcean Droplet dedicada (2GB/1vCPU/50GB — NYC1) | Basic | ~US$12 |
| Cloudflare Custom Hostname (a partir do 101º cliente) | Pay-as-you-go | US$0,10 |
| Certificado Origin CA por cliente | Gratuito | R$0 |
| **Total por cliente** | | **~US$12-12,10/mês** |

---

## Checklist de go-live por cliente

- [ ] Droplet criada (Ubuntu 22.04 limpo ou snapshot da conta)
- [ ] Certificado Origin CA emitido para o cliente e entrada no inventário commitada no `qion-operacao` (offboarding usa o `cert_id` de lá)
- [ ] `cloud-init` concluído sem erro (`cloud-init status --wait` na Droplet)
- [ ] Firewall ativo com 22 aberta e 443 só da Cloudflare (`ufw status` na Droplet)
- [ ] SSH só por chave: `sshd -T | grep -E '^(passwordauthentication|kbdinteractiveauthentication|permitrootlogin) '` como root na Droplet → `no`, `no` e `without-password`
- [ ] Registro A com proxy `<slug>.origins.qion.site` → IP da instância na zona `qion.site`
- [ ] Custom Hostname cadastrado na Cloudflare com `custom_origin_server` = `<slug>.origins.qion.site` (sem `custom_origin_sni`)
- [ ] Cliente criou o CNAME (`<dominio> → gateway.qion.site`)
- [ ] `ssl.status == active` no Custom Hostname
- [ ] `https://<dominio>/` acessível (200 ou redirect 301, 302, 307, 308)
- [ ] Bundle ICP-Brasil instalado (`/var/qion/data/icp_brasil_bundle.pem`) e cron de refresh mensal configurado
- [ ] Backup diário e manutenção semanal e mensal do SQLite no crontab de `qion` (`crontab -l` como `qion`), com os logs `/var/log/qion-*.log` de dono `qion`
- [ ] Se o cliente usa B2: backup externo (Fase 7.1 de `docs/runbook_deploy_producao_beta.md`: `/etc/qion/b2-destino` com `qion-backup-<conta>/<slug>` e "Upload B2 OK" no log) e aviso de backup parado no Healthchecks (Fase 7.2, um check por instância)
- [ ] Uptime do domínio do cliente na conta DigitalOcean do cliente, com as 2 regras (`docs/runbook_monitoramento.md` §2)
- [ ] Agente de monitoramento ativo na Droplet (`systemctl status do-agent`) e os 3 alertas de CPU, RAM e disco criados (`docs/runbook_monitoramento.md` §1.1)
- [ ] Primeiro usuário (`administrador`) cadastrado pelo cliente via `/identity/setup`, com o código de primeiro acesso do resumo do provisionador
- [ ] Cliente orientado a configurar o próprio WhatsApp Business, se aplicável
