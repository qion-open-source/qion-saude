# QiON — Deploy de Produção: Beta Teste
**Cloudflare (Edge) + DigitalOcean São Paulo (Compute)**

> **Ferramenta da operação gerenciada da QiON.** Este runbook usa as contas, os domínios e as chaves da QiON (por
> exemplo, a zona `qion.site` na Cloudflare) e só alcança os servidores que a QiON administra; não dá acesso a
> instalações de terceiros. Quem instala o QiON por conta própria adapta os passos à própria infraestrutura (veja
> `deploy/README.md`).

> Objetivo: QiON operacional em `https://app.qion.site` como ambiente de teste em produção
> permanente — testes de UI/UX, implantação de sistemas legados, controle e persistência de
> sessões, uso integral das funcionalidades do sistema, configuração de infraestrutura,
> avaliação de performance e segurança, e demais validações necessárias à qualidade de serviço
> dos clientes QiON. O banco pode ser resetado e semeado quantas vezes forem necessárias ao
> longo do ciclo de vida do sistema — nunca é (nem automaticamente "vira") a instância real de
> um cliente.
> Tempo estimado de execução: 2–3 horas (primeira vez).

---

## Pré-requisitos

| Item | Status |
|---|---|
| Domínio `qion.site` registrado no GoDaddy | ✓ |
| Código do QiON pronto para deploy (clone do repositório) | ✓ |
| Chave SSH gerada na máquina do dev | ver Fase 2 |

---

## Fase 1 — Cloudflare: conta e domínio

### 1.1 Criar conta

1. Acesse https://dash.cloudflare.com/sign-up
2. Crie conta com e-mail corporativo.
3. Selecione plano **Free** (US$0/mês).

### 1.2 Adicionar o domínio `qion.site`

1. No painel: **Add a Site** → digite `qion.site` → **Add site**.
2. Selecione plano **Free**.
3. A Cloudflare vai escanear os registros DNS existentes — importe-os (ou pule se não houver).
4. Anote os dois **nameservers da Cloudflare** exibidos na tela (ex: `aria.ns.cloudflare.com` e `bob.ns.cloudflare.com`).

### 1.3 Trocar nameservers no GoDaddy

1. Acesse https://dcc.godaddy.com → **Meus Domínios** → `qion.site` → **Gerenciar DNS**.
2. Clique em **Alterar Nameservers** → **Inserir meus próprios nameservers**.
3. Substitua pelos dois nameservers da Cloudflare anotados acima.
4. Salve. A propagação leva entre 10 minutos e 24 horas.
5. **Não continue a Fase 4** até a propagação ser confirmada (a Cloudflare notifica por e-mail).

### 1.4 Configurar SSL (modo inicial)

No painel Cloudflare: **SSL/TLS** → **Overview** → selecione **Full (strict)**.

> O certificado Origin CA é instalado na Fase 4 (4.2); a partir daí o modo **Full (strict)** já vale.

---

## Fase 2 — DigitalOcean: provisionar o Droplet

### 2.1 Criar conta

1. Acesse https://www.digitalocean.com → **Sign Up**.
2. Adicione método de pagamento (cartão de crédito).

### 2.2 Gerar chave SSH (se ainda não tiver)

Execute no PowerShell da máquina do dev:

```powershell
ssh-keygen -t ed25519 -C "qion-deploy" -f "$env:USERPROFILE\.ssh\qion_deploy"
```

Isso gera:
- `~/.ssh/qion_deploy` — chave privada (nunca compartilhe)
- `~/.ssh/qion_deploy.pub` — chave pública (vai para o DigitalOcean)

### 2.3 Adicionar a chave SSH ao DigitalOcean

1. No painel DO: **Settings** → **Security** → **Add SSH Key**.
2. Cole o conteúdo de `~/.ssh/qion_deploy.pub`.
3. Nomeie como `qion-deploy` e salve.

### 2.4 Criar o Droplet

1. **Create** → **Droplets**.
2. Configurações:

| Campo | Valor |
|---|---|
| Região | **New York (NYC1)** — DigitalOcean não possui datacenter no Brasil; NYC1 é a região mais próxima disponível |
| SO | **Ubuntu 22.04 LTS x64** |
| Plano | Basic → **Regular** → **2 GB RAM / 1 vCPU / 50 GB SSD** — US$12/mês |
| Autenticação | SSH Key → selecione `qion-deploy` |
| Hostname | `qion-app` |

3. Clique em **Create Droplet**.
4. Anote o **IP público** do Droplet (ex: `203.0.113.10`).

> Para beta inicial, o plano de 2 GB RAM é suficiente. Se o uso crescer, o DigitalOcean
> permite resize sem perda de dados.

---

## Fase 3 — Servidor: instalar e configurar o QiON

> Execute todos os comandos abaixo a partir da **máquina do dev** (Windows),
> via PowerShell ou Windows Terminal com SSH.

### 3.1 Conectar ao servidor

```powershell
ssh -i "$env:USERPROFILE\.ssh\qion_deploy" root@203.0.113.10
```

Substitua `203.0.113.10` pelo IP real do Droplet.

> **Ordem importante:** o código precisa estar em `/opt/qion` **antes** de rodar
> `setup-vps.sh`, pois o script copia `deploy/nginx-http.conf` e `deploy/qion.service` e
> agenda no cron `deploy/backup.sh` e `deploy/manutencao-sqlite.sh`, no lugar, de dentro do
> próprio repositório enviado. Por isso o envio do código (3.2) vem antes da execução do
> script de setup (3.3).

### 3.2 Enviar o código da aplicação

> **Automatização (2026-08-30):** em operação de rotina (atualizar um cliente já em produção, não
> este provisionamento inicial), prefira `.github/workflows/deploy-classico.yml` — aciona os
> mesmos comandos abaixo a partir de um runner do GitHub Actions, sem precisar de `rsync`/MSYS2 na
> máquina do dev nem de a chave SSH sair do cofre de secrets do GitHub. Ver Passo 13.5-A de
> `docs/prompt_governanca_versao.md`. Os comandos desta seção continuam sendo a referência canônica
> (é o que o workflow executa) e o caminho manual de fallback.

Na **máquina do dev** (PowerShell, na raiz do repositório):

```powershell
rsync -az --no-owner --no-group `
  --exclude='.env' `
  --exclude='*.pyc' `
  --exclude='__pycache__' `
  --exclude='.git' `
  --exclude='dist/' `
  --exclude='build/' `
  --exclude='data/' `
  --exclude='.venv/' `
  -e "ssh -i $env:USERPROFILE\.ssh\qion_deploy" `
  ./ `
  root@203.0.113.10:/opt/qion/
```

> `rsync` no Windows: instale via [winget](https://learn.microsoft.com/pt-br/windows/package-manager/)
> (`winget install msys2.msys2`) ou use Git Bash que inclui rsync.

> **Dono dos arquivos:** neste primeiro envio o usuário `qion` ainda não existe, então o código chega
> com dono `root` (`--no-owner --no-group`; no script, `deploy/enviar-codigo.ps1 -PrimeiroEnvio`) e o
> `setup-vps.sh` (3.3) faz o `chown -R qion:qion`. Nos envios seguintes, o workflow entra como `qion-ci` e
> o `rsync` do servidor roda como `qion` (`--rsync-path="sudo -n -u qion rsync"`), então o código já chega
> com dono `qion`. O `enviar-codigo.ps1` sem `-PrimeiroEnvio` (também na seção "Referência") entra como
> `root` e usa `--chown=qion:qion`: sem isso, o `-a` como `root` grava no servidor o dono da máquina de
> origem.

> **O que saiu do código:** nos envios seguintes (o workflow e o `enviar-codigo.ps1`), o `rsync` apaga em
> `/opt/qion` o que não existe mais na versão enviada (`--delete-after`) e mostra antes, no log, a lista do que
> vai apagar (ensaio com `-n`). Ficam protegidos do apagamento o `.env`, a `venv/`, a `data/` e tudo o que começa
> com ponto na raiz (`/opt/qion` também é a pasta pessoal do `qion`: `.cache/`, `.config/`). O workflow para
> antes do envio se achar em `/opt/qion` arquivo que não é do `qion`: como root, rode
> `chown -R qion:qion /opt/qion` e acione de novo.

### 3.3 Executar o script de setup

Envie o script do repositório local para o servidor:

```powershell
# Na máquina do dev (PowerShell, na raiz do repositório)
scp -i "$env:USERPROFILE\.ssh\qion_deploy" `
    deploy/setup-vps.sh `
    root@203.0.113.10:/tmp/setup-vps.sh
```

No servidor (como root), execute o setup:

```bash
# Substitua o domínio antes de rodar
sed -i 's/qion.seudominio.com.br/app.qion.site/g' /tmp/setup-vps.sh
bash /tmp/setup-vps.sh
```

O script `deploy/setup-vps.sh` executa automaticamente:
- Atualização do Ubuntu
- Instalação do Python 3.12, nginx, sqlite3
- Criação do usuário `qion` e diretórios (`/opt/qion`, `/var/qion/data`, `/var/qion/backups`) — inclui `chown -R` no código já enviado em 3.2
- Configuração do nginx (só HTTP e formato de log; o site HTTPS entra na Fase 4, com o certificado)
- Firewall: 22 aberta e 443 só da Cloudflare (`deploy/configurar-firewall-cliente.sh`)
- SSH só por chave, sem senha, inclusive para o root (`/etc/ssh/sshd_config.d/01-qion-sem-senha.conf`); entre por chave (3.1) antes de rodar o script
- Instalação do serviço systemd

### 3.4 Instalar dependências do sistema para WeasyPrint

O WeasyPrint precisa do GTK runtime (Pango/Cairo). Instale no servidor:

```bash
apt install -y \
  libpango-1.0-0 libpangocairo-1.0-0 libcairo2 \
  libgdk-pixbuf-2.0-0 libffi-dev libxml2 libxslt1.1 \
  fonts-liberation fonts-dejavu
```

### 3.5 Instalar dependências Python

No servidor:

```bash
cd /opt/qion
python3.12 -m venv venv
venv/bin/pip install --upgrade pip
venv/bin/pip install -r requirements.txt
chown -R qion:qion /opt/qion /var/qion
```

### 3.6 Configurar o `.env` de produção

```bash
cp /opt/qion/.env.exemplo /opt/qion/.env
nano /opt/qion/.env
```

Preencha os valores obrigatórios:

```dotenv
# ── Servidor ──────────────────────────────────────────────────────────────────
QUION_HOST=127.0.0.1
QUION_PORT=8000
# Domínio público da instância — usado no QR Code/link de verificação impresso
# no PDF assinado, e também no link de pagamento e no botão do template de
# WhatsApp ao emitir uma cobrança — sem esta variável,
# emitir_cobranca() (app/services/pagamentos_cobranca.py) falha
# com ValueError antes de chamar o gateway. Sem esta variável o QR também
# aponta para o bind interno (127.0.0.1:8000), inacessível de fora do servidor.
# Alterações nesta variável exigem reinício do processo da aplicação
# (comando com a conferência do segredo em "Referência: comandos de operação
# diária") — o QiON não recarrega configuração em tempo de
# execução; o processo já em memória continua com o valor antigo até reiniciar.
QUION_PUBLIC_BASE_URL=https://app.qion.site
QUION_SECURE_COOKIES=true
QUION_SESSION_TTL_HORAS=168

# ── Dados ─────────────────────────────────────────────────────────────────────
QUION_DATA_DIR=/var/qion/data

# ── Segurança — gere com: python3 -c "import secrets; print(secrets.token_hex(32))" ──
QUION_ADMIN_SECRET=<valor de secrets.token_hex(32)>

# ── Contato (Nominatim / geocodificação) ──────────────────────────────────────
QUION_CONTACT_EMAIL=augusto@intelligence.inf.br

# ── ICP-Brasil ────────────────────────────────────────────────────────────────
# Deixe vazio — gerado automaticamente na primeira execução
QUION_ICP_FERNET_KEY=
QUION_TSA_URL=http://timestamp.iti.gov.br/
QUION_ICP_TRUST_BUNDLE_PATH=/var/qion/data/icp_brasil_bundle.pem
# Necessária para o refresh mensal agendado (Fase 5) — icp_schedule.py lê esta
# variável do .env e a grava como --url na tarefa agendada, já que o cron
# não carregam o .env sozinhos
QUION_ICP_CHAIN_URL=https://acraiz.icpbrasil.gov.br/credenciadas/CertificadosAC-ICP-Brasil/ACcompactado.zip

# ── WhatsApp Business (Meta Cloud API) ────────────────────────────────────────
# Token, Phone ID, WABA ID, Verify Token e Webhook Secret ficam no banco desde a
# v1.25.0: cadastre pela tela /identity/configuracoes/whatsapp depois de subir o
# serviço (Fase 6). As variáveis QUION_WAPP_TOKEN e afins são legado.
# Deixe vazio — gerado e gravado automaticamente no primeiro uso
QUION_WAPP_FERNET_KEY=

# ── Pagamentos via WhatsApp (gateway de cobrança, ex.: Asaas) ─────────────────
# Deixe vazio — gerado e gravado automaticamente na primeira emissão de
# cobrança (mesmo padrão de QUION_ICP_FERNET_KEY/QUION_WAPP_FERNET_KEY acima).
QUION_PAGAMENTOS_FERNET_KEY=
```

Proteja o arquivo:

```bash
chmod 600 /opt/qion/.env
chown qion:qion /opt/qion/.env
```

### 3.7 Executar migrations e testar

```bash
# Testar a aplicação diretamente (sem systemd ainda)
sudo -u qion /opt/qion/venv/bin/python -c "
from app.database import get_connection
conn = get_connection()
print('DB OK:', conn.execute('SELECT sqlite_version()').fetchone()[0])
conn.close()
"
```

### 3.8 Iniciar o serviço

```bash
# Confere antes o QUION_ADMIN_SECRET: recusado, o QiON não sobe
sudo -u qion /opt/qion/venv/bin/python /opt/qion/deploy/conferir_segredo_de_sessao.py /opt/qion/.env \
  && systemctl start qion
systemctl status qion   # deve mostrar "active (running)"
```

Teste local no servidor:

```bash
curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8000/
# Esperado: 200 ou um redirect (301, 302, 307 ou 308) para a tela de login/setup
```

---

## Fase 4 — DNS e SSL: conectar domínio ao VPS

> Execute esta fase **depois** que a propagação dos nameservers do GoDaddy for confirmada
> (Cloudflare envia e-mail de confirmação).

### 4.1 Adicionar registro DNS na Cloudflare

No painel Cloudflare: **DNS** → **Records** → **Add record**:

| Tipo | Nome | Valor | Proxy |
|---|---|---|---|
| A | `app` | `203.0.113.10` (IP do Droplet) | **Ligado** (nuvem laranja) |

> O proxy fica ligado desde o início: o certificado de origem (Origin CA) não depende de validação
> HTTP direta no servidor.

### 4.2 Instalar o certificado Origin CA

Da máquina do dev (credenciais `CF_API_TOKEN`/`CF_ZONE_ID` do cofre de operação; chave SSH
`~/.ssh/qion_deploy`). Primeiro o planejamento, que só lê (token, SSH, `nginx -t`, certificado servido
hoje e o diff do site nginx):

```powershell
python deploy/instalar_origin_ca.py --hostname app.qion.site --ip 203.0.113.10 --aplicar-nginx
```

Com o planejamento em `OK` e a aprovação de Augusto para aquela execução, o mesmo comando com
`--executar`. O script emite um certificado Origin CA só para `app.qion.site` (ECDSA P-256, 5475 dias),
envia a chave por SSH sem tocar o disco local, troca os arquivos em `/etc/ssl/qion-origin/` com backup em
`/root/backup-origin-ca-<data>`, valida `nginx -t`, recarrega o nginx e confere no servidor que o serial
servido é o do certificado novo; qualquer falha restaura o backup e revoga o certificado novo.

No resumo impresso, conferir `hostname`, `cert_id`, `serial` e `vencimento`, e conferir a linha
`Inventário de certificados atualizado` (o script atualiza `inventario/certificados.json`; se constar
`INVENTÁRIO NÃO ATUALIZADO`, rodar o comando `registrar-origin-ca` impresso) e **commitar o `qion-operacao`**.
Reemissão ou rotação: `docs/runbook_deploy_multicliente.md` §1.5.

### 4.3 Conferir o proxy Cloudflare (orange cloud)

No painel Cloudflare, o registro `A` do `app.qion.site` deve estar com a **nuvem laranja** (proxy ativado).

Com o proxy ativado:
- O IP do VPS fica oculto (protegido).
- O WAF e DDoS protection estão ativos.
- O SSL entre o navegador e a Cloudflare usa o certificado da Cloudflare.
- O SSL entre a Cloudflare e o VPS usa o certificado Origin CA.
- O firewall do servidor só aceita a 443 vinda da Cloudflare, então o acesso direto pelo IP não responde.

### 4.4 Confirmar SSL Full Strict

No painel Cloudflare: **SSL/TLS** → **Overview** → confirme **Full (strict)**.

Teste final:

```bash
curl -s -o /dev/null -w "%{http_code}" https://app.qion.site/
# Esperado: 200 ou um redirect (301, 302, 307 ou 308) para a tela de login/setup
```

Acesse `https://app.qion.site/` no navegador — o QiON deve estar operacional.

---

## Fase 5 — ICP-Brasil: bundle e agendamento

No servidor:

```bash
cd /opt/qion

# Baixar e instalar o bundle inicial da cadeia ICP-Brasil (do ITI). O icp_bundle.py não lê o .env: sem o --url ele
# para com "Nenhuma fonte especificada". A URL é a mesma de QUION_ICP_CHAIN_URL no .env
sudo -u qion /opt/qion/venv/bin/python scripts/icp_bundle.py deploy \
  --url https://acraiz.icpbrasil.gov.br/credenciadas/CertificadosAC-ICP-Brasil/ACcompactado.zip \
  --out /var/qion/data/icp_brasil_bundle.pem

# Instalar tarefa cron para refresh mensal (dia 1 de cada mês às 05:00)
sudo -u qion /opt/qion/venv/bin/python scripts/icp_schedule.py install

# Confirmar o agendamento
sudo -u qion /opt/qion/venv/bin/python scripts/icp_schedule.py status

# O comando do bundle grava QUION_ICP_TRUST_BUNDLE_PATH no .env; o QiON só lê o .env ao iniciar
sudo -u qion /opt/qion/venv/bin/python /opt/qion/deploy/conferir_segredo_de_sessao.py /opt/qion/.env \
  && systemctl restart qion
```

---

## Fase 6 — WhatsApp: registrar webhook na Meta

> Só execute após o QiON estar acessível via HTTPS em `https://app.qion.site`.

### 6.1 URL do webhook

```
https://app.qion.site/whatsapp/webhook
```

### 6.2 Registrar no Meta for Developers

Passo a passo completo: `docs/manual_implantacao_whatsapp_meta.md`, Etapas 7 e 8. Em resumo:

1. Em `/identity/configuracoes/whatsapp` (Configurações → card **WhatsApp Business**), salve o **Verify Token** (você escolhe) e o **Webhook Secret** = **Chave Secreta do Aplicativo** (*App Secret*) do app na Meta. As credenciais ficam no banco (`usuario_whatsapp_config`), não no `.env`.
2. Acesse https://developers.facebook.com → seu App → **WhatsApp** → **Configuração**.
3. Em **Webhooks** → **Editar** → insira:
   - **URL de callback:** `https://app.qion.site/whatsapp/webhook`
   - **Token de verificação:** o mesmo Verify Token salvo no passo 1
4. Clique em **Verificar e salvar**.
5. Inscreva-se no campo `messages` (mensagens recebidas, botões e status de entrega e leitura). `message_template_status_update` é opcional: o QiON não lê esse campo.
6. Mande uma mensagem de teste ao número e confira que ela aparece no chat do QiON.

### 6.3 Sem reinício do serviço

O webhook e o envio leem as credenciais do banco a cada uso (`app/whatsapp/webhook_handler.py::handle_post_webhook`, `app/whatsapp/dispatcher.py`): salvar pela tela vale na hora, sem `systemctl restart qion`. Os campos `QUION_WAPP_*` do `.env` são legado (v1.25.0+, ver `README.md`).

---

## Fase 7 — Backup automático

O `deploy/backup.sh` roda todo dia pelo cron às 03:00, no fuso do servidor (`America/Sao_Paulo`,
definido pelo `setup-vps.sh` e pelo `cloud-init`), sempre no crontab de `qion`: neste roteiro, pelo
`setup-vps.sh`; nas instâncias de cliente, pelo `cloud-init`. Cada dia vai para
`/var/qion/backups/<data>/`: `qion.db`, `anexos/`, `uploads_perfil/`, `documentos/`, `uploads_editor/`
(imagens do editor de texto), `uploads_wapp/` (mídia recebida pelo WhatsApp) e `marca/` (de `/var/qion/marca`, quando a instalação tem marca própria); cada
pasta só se não estiver vazia. As pastas de arquivos são incrementais (`rsync --link-dest`; o servidor
precisa do `rsync`): a pasta do dia fica completa, mas o arquivo igual ao do backup anterior é um hardlink
e não ocupa disco de novo. O `du -sh` de uma pasta do dia mostra o tamanho cheio; o
`du -sh /var/qion/backups` conta cada arquivo uma vez. A cópia gerada do banco
passa por `PRAGMA integrity_check` antes de considerar o backup concluído (falha do check
para o script com exit ≠ 0 e mensagem clara no log).

A limpeza de 30 dias apaga as pastas `AAAA-MM-DD` e as cópias avulsas com ponto (`AAAA-MM-DD.<sufixo>`,
como a `.0300-cron` do runbook de reset); pastas com hífen (`AAAA-MM-DD-pre-importacao`) ficam até
alguém apagar à mão (`docs/runbook_importacao_legado.md`).

Execução manual: como `root` ou com `sudo -u qion`, qualquer que seja o usuário do cron. Rodando como
`root`, o script devolve a pasta do dia ao dono de `/var/qion/backups` (`qion`). Uma pasta do dia criada
como `root` por versão anterior do script faz a execução como `qion` parar com
`ERRO: ... sem permissão de escrita ... rode como root`: rode como `root`.

Servidor deste roteiro criado antes da v1.55.1 (em `Etc/UTC`): como root, uma vez,
`timedatectl set-timezone America/Sao_Paulo` e `systemctl restart cron qion`. O crontab fica igual;
o backup passa de 00:00 para 03:00 de Brasília. Instâncias de cliente: ver "Fuso horário do servidor"
em `docs/runbook_deploy_multicliente.md`.

Servidor deste roteiro com o backup no crontab de `root` (instalado pelo `setup-vps.sh` antes do item
19.94 do Backlog QiON): o único era o `app.qion.site`, que passou as linhas para o crontab de `qion` em
01/12/2026 (cópia do crontab antigo em `/root/crontab-root.antes-qion`). Servidor novo já nasce com o
cron em `qion`.

### 7.1 Backup externo no Backblaze B2

Uma conta Backblaze por cliente, sempre do cliente (como as contas de provedor), com um bucket por conta
e uma pasta por instância. O `backup.sh` envia o banco de cada dia para `b2:<destino>/<data>/qion.db` e as
pastas de arquivos (`anexos/`, `uploads_perfil/`, `documentos/`, `uploads_editor/`, `uploads_wapp/`, `marca/`) para o
caminho fixo `b2:<destino>/arquivos/<pasta>/`, só com o que for novo ou alterado; `<destino>` é a primeira linha de
`/etc/qion/b2-destino` (`<bucket>/<slug>`). O script nunca apaga nada no B2: arquivo alterado vira versão
nova e a anterior fica escondida até o ciclo de vida (passo 2) apagá-la; arquivo apagado no sistema continua
em `arquivos/`. Backups de antes da v1.68.0 têm as pastas de arquivos dentro de `b2:<destino>/<data>/`. O
primeiro envio depois da v1.68.0 manda todos os arquivos para `arquivos/` uma vez: confira antes o limite da
conta (Caps & Alerts). Sem o remote `b2:` ou sem um destino válido, o backup segue só local (aviso no log,
não falha).

1. **Bucket** `qion-backup-<conta>` (o `<conta>` do `contas/.env.<conta>.enc`), privado, com criptografia
   ligada. O nome de bucket é único entre todas as contas da Backblaze e não muda depois de criado: se
   já estiver em uso, a Backblaze recusa. Cada instância da conta grava na pasta `<slug>/` do bucket.
   Exceção (bucket legado): uma conta usa o bucket `qion-backup`, criado em 20/10/2026, antes deste
   padrão, com os backups na raiz (sem a pasta da instância); a conta está em `docs/clientes/`.
2. **Ciclo de vida** (Configurações de ciclo de vida → regras personalizadas): duas regras por instância, com
   a pasta `<slug>/` antes do prefixo (no bucket legado, com os backups na raiz, só o prefixo):
   - prefixo `<slug>/20` (as pastas do dia, `AAAA-MM-DD…`): esconder o arquivo 90 dias depois do envio e
     apagar 30 dias depois de escondido;
   - prefixo `<slug>/arquivos/`: só apagar 30 dias depois de escondido, sem esconder pela idade.

   Não deixe regra com prefixo vazio: regras que se sobrepõem valem pelo menor número de dias de cada campo,
   e a que esconde aos 90 dias esconderia também os arquivos de `arquivos/`, que são enviados uma vez só.
   Substitui "Keep only the last version": um arquivo sobrescrito continua recuperável por 30 dias. Fonte:
   "Lifecycle Rules" da Backblaze (https://www.backblaze.com/docs/cloud-storage-lifecycle-rules).
3. **Chave do servidor**, presa ao bucket e só com as 4 permissões que o `rclone copy` usa. Não use o
   painel web nem a ferramenta `b2`: o painel não deixa escolher as permissões (o tipo "Read and
   Write" inclui `deleteFiles`), e a `b2` atual (v4) grava a restrição de bucket no formato de vários
   buckets da API v4, que só autentica pela v4; o rclone autentica pela v1 e recusa a chave com "This
   request is not currently supported on API version number 1 (400 bad_request)". Crie a chave pela
   API v3 da Backblaze, no PowerShell da máquina de operação, com a chave mestra da conta do cliente:

   ```powershell
   $id  = Read-Host 'keyID da chave mestra'
   $sec = Read-Host 'Chave mestra' -AsSecureString   # sem eco e fora do histórico
   $par = '{0}:{1}' -f $id, [Net.NetworkCredential]::new('', $sec).Password
   $basico = 'Basic ' + [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($par))
   $auth = Invoke-RestMethod -Uri 'https://api.backblazeb2.com/b2api/v3/b2_authorize_account' `
     -Headers @{ Authorization = $basico }
   Remove-Variable par, sec, basico
   $auth.apiInfo.storageApi.capabilities -contains 'writeKeys'    # esperado: True (chave mestra)
   $api = $auth.apiInfo.storageApi.apiUrl
   $h = @{ Authorization = $auth.authorizationToken }
   $bucket = Read-Host 'Nome do bucket (passo 1)'
   $filtro = @{ accountId = $auth.accountId; bucketName = $bucket } | ConvertTo-Json
   $b = Invoke-RestMethod -Method Post -Uri "$api/b2api/v3/b2_list_buckets" -Headers $h `
     -ContentType 'application/json' -Body $filtro
   $b.buckets | Select-Object bucketName, bucketId                 # esperado: 1 linha, o bucket do passo 1
   $corpo = @{
     accountId    = $auth.accountId
     keyName      = 'qion-backup-<conta>-servidor'
     bucketId     = $b.buckets[0].bucketId
     capabilities = @('listBuckets', 'listFiles', 'readFiles', 'writeFiles')
   } | ConvertTo-Json
   $k = Invoke-RestMethod -Method Post -Uri "$api/b2api/v3/b2_create_key" -Headers $h `
     -ContentType 'application/json' -Body $corpo
   $k | Select-Object keyName, applicationKeyId, bucketId, capabilities   # não mostra a chave secreta
   ```

   Confira na última saída: `bucketId` preenchido (um só, o do bucket do passo 1) e as 4 permissões. A
   chave secreta (`$k.applicationKey`) só vem nesta resposta e nunca vai para a tela: leve-a ao cofre
   (passo 4) pela área de transferência (`Set-Clipboard $k.applicationKey`, colar no `sops`) e limpe
   em seguida com `Set-Clipboard ' '`; com o histórico da área de transferência do Windows ligado,
   apague também o item em Win+V. No fim: `Remove-Variable id, auth, api, h, bucket, filtro, b, corpo, k`.
   Nunca cole a chave mestra, a chave nova ou o token em chat, log ou print.

   Sem `deleteFiles`, quem invadir o servidor não apaga os backups externos. A trava contra exclusão do
   B2 (Object Lock) ainda não é usada. O painel web não mostra as chaves criadas fora dele pela `b2` v4
   (formato de vários buckets): para achar e apagar uma delas, `b2 key list --long` e `b2 key delete`.
   A chave criada pela API v3 aparece no painel (Application Keys). Se o rclone do passo 5 der o erro
   "API version number 1", a chave não saiu por este passo: apague-a e refaça. Fontes: "Understanding
   Backblaze B2 Native API Versions" (https://www.backblaze.com/docs/cloud-storage-native-api-versions)
   e a referência das chamadas (https://www.backblaze.com/apidocs).
4. **Cópia de recuperação no cofre:** grave no `contas/.env.<conta>.enc` do `qion-operacao` as chaves
   `B2_KEY_ID`, `B2_APPLICATION_KEY` e `B2_BUCKET` (`docs/runbook_gestao_segredos.md`, "Cofre de
   operação"); `B2_BUCKET` leva só o nome do bucket, sem a pasta da instância. É dessa cópia que sai a
   chave na restauração de um servidor perdido (`docs/runbook_restore_backup.md`).
5. **rclone no servidor**, com a configuração em `/etc/qion/rclone.conf`, fora de `/opt/qion` (home do
   `qion` e árvore do git). O `backup.sh` usa esse arquivo quando ele existe e lê o destino em
   `/etc/qion/b2-destino`: `qion-backup-<conta>/<slug>` (na conta do bucket legado, só `qion-backup`).
   Sem esse arquivo, ou com um destino fora do padrão, o envio não acontece (aviso no log e `/fail`):

   ```bash
   curl https://rclone.org/install.sh | sudo bash
   sudo install -d -o qion -g qion -m 0700 /etc/qion   # o cloud-init dos clientes já cria
   read -r B2_KEY_ID; read -rs B2_APPLICATION_KEY      # valores do cofre; não ficam no histórico
   sudo -u qion env RCLONE_CONFIG=/etc/qion/rclone.conf rclone config create b2 b2 \
     account "$B2_KEY_ID" key "$B2_APPLICATION_KEY" > /dev/null   # sem isso, a chave aparece na tela
   unset B2_KEY_ID B2_APPLICATION_KEY
   sudo chmod 0600 /etc/qion/rclone.conf
   printf '%s\n' 'qion-backup-<conta>/<slug>' | sudo -u qion sh -c 'umask 077 && cat > /etc/qion/b2-destino'
   cd / && sudo -u qion /opt/qion/deploy/backup.sh    # esperado no fim da saída: "Upload B2 OK"
   ```

6. **Trocar uma configuração antiga:** se o servidor já tinha o remote `b2:` em outro arquivo
   (`sudo -u qion rclone config file` mostra o arquivo em uso sem `RCLONE_CONFIG`), apague esse arquivo
   depois do "Upload B2 OK" com o arquivo novo, e apague a chave antiga no painel da Backblaze
   (Application Keys → Delete Key). Servidor que já enviava ao B2 antes de existir o
   `/etc/qion/b2-destino` (o da conta do bucket legado): grave o arquivo com `qion-backup` (comando
   do passo 5) ao instalar a primeira versão que o exige, antes do próximo backup.
7. **No dia seguinte:** `tail -3 /var/log/qion-backup.log` com "Upload B2 OK" e a pasta do dia em `<slug>/`
   no bucket (na conta do bucket legado, na raiz do bucket).

> **Servidor sem B2.** O "Upload B2 OK" dos passos 5 e 7 (e do passo 4 da 7.2) só vale para servidor com
> a 7.1 feita. No `app.qion.site`, que não usa B2 (decisão de 27/10/2026), o backup certo termina com
> "Backup concluído" e um `AVISO` de B2 ("backup só local"), que ali é esperado.

> **Permissão de execução do `backup.sh`.** O cron chama o script direto, sem `bash` na frente; por
> isso os comandos manuais deste runbook também chamam direto (com `bash` na frente, um `backup.sh`
> sem `+x` funcionaria na mão e falharia no cron sem ninguém ver). Para conferir:
> `test -x /opt/qion/deploy/backup.sh && echo OK`. Sem o `+x`, **não** rode `chmod` no servidor: nos
> clientes isso deixa a árvore do Git modificada e o `deploy-multicliente.yml` para antes do próximo
> checkout. Corrija no repositório (`git update-index --chmod=+x`, regra DP2) e publique numa versão.
> Os comandos manuais com `sudo -u qion` começam com `cd /`: o `sudo` mantém a pasta atual (como root,
> `/root`, que o `qion` não lê) e o `find` do script avisaria `Failed to restore initial working directory`.

### 7.2 Aviso de backup parado (Healthchecks)

O `backup.sh` sai com 0 mesmo quando o envio ao B2 falha (o backup local está íntegro), e o Uptime
(`docs/runbook_monitoramento.md` §2) só vê o site. O aviso vem de um check do Healthchecks
(healthchecks.io), na conta **do cliente**, como o Uptime e o Backblaze. O script pinga a URL do check
só depois de "Upload B2 OK"; se o ping não chegar no horário, o Healthchecks avisa por e-mail. Falha do
envio, remote `b2:` ausente ou `integrity_check` reprovado mandam `<URL>/fail`, e o aviso sai na hora.
Sem o arquivo da URL no servidor, o script não pinga nada e o backup segue como antes. A 7.2 só vale
para servidor com a 7.1 feita: sem B2, o script manda `/fail` todo dia. Por isso `app.qion.site`, que
não usa B2 (decisão de 27/10/2026), fica sem check.

1. **Conta** no healthchecks.io com o e-mail do cliente (plano Hobbyist, gratuito, até 20 checks; cada
   cliente usa 1). As regras do serviço tratam como abuso criar
   contas a mais só para fugir do limite do plano: a conta é sempre do titular do servidor.
2. **Check** (Add Check), um por instância: nome `qion-backup-<slug>`; agenda do tipo Cron com `0 3 * * *`
   (o horário do crontab de `qion` nos clientes); fuso `America/Sao_Paulo`; tolerância (Grace Time) de 3 horas, porque o
   envio do dia manda a pasta inteira. Ajuste a tolerância depois de medir no log o intervalo entre
   "Iniciando backup" e "Upload B2 OK". Confira que o e-mail da conta está ligado no check.
3. **Cofre:** grave a URL de ping do check como `BACKUP_HEARTBEAT_URL` no `contas/.env.<conta>.enc` do
   `qion-operacao` (`docs/runbook_gestao_segredos.md`, "Cofre de operação"); numa conta com mais de uma
   instância, uma chave por instância, `BACKUP_HEARTBEAT_URL_<SLUG>` (o slug em maiúsculas, com `-`
   trocado por `_`). Quem tem a URL marca o
   backup como feito: trate-a como segredo e nunca a cole em chat, log ou print.
4. **Servidor** (`/etc/qion` já existe pelo passo 5 da 7.1):

   ```bash
   read -rs BACKUP_HEARTBEAT_URL   # valor do cofre; não fica no histórico
   printf '%s\n' "$BACKUP_HEARTBEAT_URL" | sudo -u qion sh -c 'umask 077 && cat > /etc/qion/backup-heartbeat.url'
   unset BACKUP_HEARTBEAT_URL
   cd / && sudo -u qion /opt/qion/deploy/backup.sh   # esperado: "Upload B2 OK" na saída e o check "up" no painel
   ```

5. **Teste de disparo** (prova que o e-mail chega): mande um ping de falha, confira o e-mail e rode o
   `backup.sh` de novo para o check voltar a "up":

   ```bash
   sudo -u qion sh -c 'curl -fsS -m 10 -o /dev/null "$(cat /etc/qion/backup-heartbeat.url)/fail"'
   cd / && sudo -u qion /opt/qion/deploy/backup.sh
   ```

Para restaurar um backup (droplet limpo ou recuperação de desastre), ver
`docs/runbook_restore_backup.md`.

---

## Fase 8 — (removida) Distribuição do instalador desktop

O uso e o suporte do QiON como aplicativo desktop foram descontinuados em 24/09/2026: o instalador
Windows (`.exe`) não é mais gerado nem publicado, e o repositório `qion-releases` citado em versões
anteriores deste runbook nunca foi criado. A numeração das fases foi mantida.

---

## Referência: comandos de operação diária

Faixas de IP da Cloudflare mudaram (`scripts/check_cloudflare_ips_freshness.py` aponta no repositório):
atualizar `deploy/nginx-http.conf` e **rodar de novo** `configurar-firewall-cliente.sh` em **cada
servidor** (`qion-app` e cada instância de cliente): o script acrescenta as faixas novas e apaga as
retiradas (só regras da 443 com comentário `cloudflare`). Para conferir todos os servidores de uma vez (só
leitura, lista do inventário de certificados): `python deploy/verificar_firewall_servidores.py`; num servidor
só, `ufw status numbered`.

`deploy/nginx-http.conf` mudou (faixas da Cloudflare, formato ou arquivo de log, gzip): os workflows de
atualização (`deploy-classico.yml`, `deploy-multicliente.yml`), que entram sem root, só comparam o arquivo
com `/etc/nginx/conf.d/qion.conf` e terminam em erro com o comando a rodar como root em cada servidor
(`docs/runbook_usuario_deploy.md`, seção 6); `deploy/atualizar_clientes_vultr.py`, que entra como root,
recopia o arquivo. Nos dois casos quem copia é `deploy/atualizar-nginx-conf.sh`, que só recarrega o nginx
se o `nginx -t` passar; se falhar, a cópia anterior volta e o passo sai com erro (o site segue com a
configuração antiga). Versão instalada sem esse script (anterior à que o trouxe): em **cada servidor**,
como root, `cp /opt/qion/deploy/nginx-http.conf /etc/nginx/conf.d/qion.conf && nginx -t && systemctl reload nginx`.
Na troca do `qion_timing` para `/var/log/nginx/qion_timing.log`, confira em seguida com
`tail -1 /var/log/nginx/qion_timing.log` (linha com ` rt=`) e `grep -n '/var/log/nginx' /etc/logrotate.d/nginx`
(o padrão `/var/log/nginx/*.log` também gira o arquivo novo).

```bash
# Status do serviço
systemctl status qion

# Ver logs em tempo real
journalctl -u qion -f

# Reiniciar após mudança no .env ou atualização de código (confere antes o QUION_ADMIN_SECRET:
# recusado, o QiON não sobe)
sudo -u qion /opt/qion/venv/bin/python /opt/qion/deploy/conferir_segredo_de_sessao.py /opt/qion/.env \
  && systemctl restart qion

# Atualizar código no servidor pela rota manual (a de rotina é o deploy-classico.yml): o script lista antes o
# que o envio apaga em /opt/qion (o que saiu do código), envia e reinicia o serviço
.\deploy\enviar-codigo.ps1 -VpsIp 203.0.113.10 -RestartServico

# Enviar, reiniciar e purgar o cache da Cloudflare num só comando (-VpsIp é obrigatório e o script sempre envia
# o código; CF_API_TOKEN e CF_ZONE_ID no ambiente)
.\deploy\enviar-codigo.ps1 -VpsIp 203.0.113.10 -RestartServico -PurgeCache

# Backup manual imediato, como root (o cron roda no crontab de qion, aqui e nos clientes; o script devolve a
# pasta do dia ao dono qion)
/opt/qion/deploy/backup.sh

# Corrigir o dono do código, uma vez (ls -l /opt/qion mostrando número no lugar de qion)
chown -R qion:qion /opt/qion

# Verificar bundle ICP-Brasil
sudo -u qion /opt/qion/venv/bin/python scripts/icp_bundle.py validate
```

### Voltar para uma versão anterior

1. Veja se a versão que vai sair trouxe migration:
   `git diff --name-only <tag antiga> <tag instalada> -- app/migrations/`.
2. Se trouxe, o banco já está no esquema novo e a versão antiga não o conhece. Antes de trocar o código, como
   root: `systemctl stop qion` e a parte do banco da §4 de `docs/runbook_restore_backup.md`, com
   `/var/qion/backups/<data>/qion.db` (o backup de antes da instalação) no lugar de `/tmp/restore/qion.db`. Deixe
   o serviço parado. O que foi gravado depois desse backup se perde; para ter um ponto de volta sem perda, rode o
   backup manual (acima) logo antes de instalar uma versão com migration.
3. Acione o `deploy-classico.yml` com a tag antiga (`-f versao=<tag antiga>`, sempre com `--ref main`; Passo
   13.5-A de `docs/prompt_governanca_versao.md`), com `requirements_changed=true` se o `requirements.txt` mudou
   entre as duas tags. O envio apaga no servidor o que só existe na versão nova, inclusive as migrations dela (o
   log mostra a lista antes), e reinicia o serviço. Sem esse apagamento, as migrations novas que sobrassem em
   `app/migrations/` rodariam de novo no banco restaurado.

---

## Resumo de custos mensais

| Serviço | Plano | Custo |
|---|---|---|
| DigitalOcean Droplet (2GB/1vCPU/50GB — NYC1) | Basic | ~US$12/mês |
| Cloudflare (DNS + WAF + DDoS + SSL) | Free | R$0 |
| Backblaze B2 (backup off-site — até 10 GB) | Free | R$0 |
| Cloudflare Origin CA (SSL origin) | — | R$0 |
| GitHub (repositório privado) | Free | R$0 |
| **Total** | | **~US$12/mês (~R$65/mês)** |

---

## Checklist de go-live

- [ ] Conta Cloudflare criada e `qion.site` adicionado
- [ ] Nameservers do GoDaddy apontando para Cloudflare (propagação confirmada)
- [ ] Droplet DigitalOcean NYC1 criado (2GB/Ubuntu 22.04)
- [ ] `setup-vps.sh` executado com sucesso
- [ ] Dependências GTK (WeasyPrint) instaladas
- [ ] Código enviado via rsync
- [ ] `.env` preenchido e protegido (`chmod 600`)
- [ ] Serviço `qion` ativo (`systemctl status qion`)
- [ ] Certificado Origin CA instalado para `app.qion.site` (`instalar_origin_ca.py`) e entrada de `app.qion.site` no inventário commitada no `qion-operacao`
- [ ] Firewall ativo (`ufw status`: 22 + 443 só da Cloudflare)
- [ ] SSH só por chave: `sshd -T | grep -E '^(passwordauthentication|kbdinteractiveauthentication|permitrootlogin) '` como root no servidor → `no`, `no` e `without-password`
- [ ] Proxy Cloudflare ativado (orange cloud) + SSL Full (strict)
- [ ] `https://app.qion.site` acessível no navegador
- [ ] Bundle ICP-Brasil instalado (`icp_bundle.py deploy`)
- [ ] Cron de refresh ICP instalado (`icp_schedule.py install`)
- [ ] Webhook WhatsApp registrado na Meta (se aplicável)
- [ ] Backup automático configurado (`backup.sh` no cron)
- [ ] Só com B2 (Fase 7.1): aviso de backup parado no Healthchecks (Fase 7.2)
- [ ] Uptime de `app.qion.site` na conta DigitalOcean da QiON, com as 2 regras (`docs/runbook_monitoramento.md` §2)
- [ ] Agente de monitoramento ativo (`systemctl status do-agent`) e os 3 alertas de CPU, RAM e disco criados (`docs/runbook_monitoramento.md` §1.1)
