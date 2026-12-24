# Runbook — instalar e operar o QiON por conta própria

Para quem vai instalar o QiON num servidor seu ou de uma clínica que você atende, sem contratar a operação
gerenciada da QiON. Diz que servidor contratar, em que ordem seguir os passos e o que trocar nos guias que a QiON
usa nos servidores dela. O passo que é igual fica no guia de origem, citado aqui pelo título.

**Quem faz o quê**

| Situação | Conta no provedor, domínio, certificado, chaves e atualização |
|---|---|
| Cliente da operação gerenciada | A área técnica da QiON. Este runbook não se aplica |
| Instalação própria | Você. A QiON não tem acesso ao servidor nem aos dados |

O programa vem sem garantia (`LICENSE`, seções 15 e 16). Servidor, cópias de segurança, atualizações e dados dos
pacientes são responsabilidade de quem instala (`NOTICE`).

Nos comandos, troque `<dominio>` pelo endereço do sistema (ex.: `app.exemplo.com.br`), `<ip>` pelo IP do servidor e
`<tag>` pela versão (ex.: `v1.90.0`).

## 1. Escolher o servidor

Sempre Ubuntu 22.04, 64 bits, x86, um servidor por clínica. O banco de cada instalação é um arquivo próprio: não
junte clínicas diferentes na mesma instalação.

### 1.1 Memória e processador

- **Comece com 2 GB de memória e 1 vCPU.** É o mínimo, e é o tamanho que a QiON usa. A maior instalação que a QiON
  mediu nele tem cerca de 28 mil agendamentos, 6 mil pessoas e 12 mil anexos (9 GB).
- **Vá para 4 GB e 2 vCPU** se o volume for bem maior que esse ou se o uso de memória ou de processador ficar acima
  de 80% por vários dias. Não há teste de carga que diga um número de usuários por plano: decida pela medição.
- **Mais memória só vale depois de mudar o limite do serviço.** O `deploy/qion.service` reinicia o QiON quando ele
  passa de 1.500 MB. Num servidor de 4 GB, como root:

  ```bash
  mkdir -p /etc/systemd/system/qion.service.d
  printf '[Service]\nMemoryMax=3000M\n' > /etc/systemd/system/qion.service.d/memoria.conf
  systemctl daemon-reload && systemctl restart qion
  systemctl show qion -p MemoryMax    # esperado: MemoryMax=3145728000
  ```

- **Nunca aumente o `--workers 1`** do `deploy/qion.service`. Cada processo a mais repetiria as tarefas de fundo
  (envio de mensagens, lembretes, limpeza), e as travas da importação só valem dentro de um processo.

### 1.2 Disco

O disco guarda mais que os dados: os arquivos aparecem duas vezes (em uso e no backup local) e o banco, cerca de 37
(em uso, uma cópia por dia durante 30 dias e as cópias mensais compactadas). A conta, em GB:

> disco = (10 + 2 × arquivos + 37 × banco) ÷ 0,8

Os 10 GB são uma estimativa para o sistema, a memória de troca e os registros; a divisão por 0,8 deixa a folga de
20%, porque o backup avisa quando o disco passa de 80%.

| Arquivos (anexos, documentos, imagens) | Banco (`qion.db`) | Conta | Contrate pelo menos |
|---|---|---|---|
| até 5 GB | até 0,1 GB | 30 GB | 50 GB |
| até 10 GB | até 0,2 GB | 47 GB | 50 GB |
| até 25 GB | até 0,3 GB | 89 GB | 100 GB |
| até 50 GB | até 0,5 GB | 161 GB | 200 GB |
| até 100 GB | até 1 GB | 309 GB | 320 GB |

Clínica nova, sem dados de outro sistema: 50 GB. Para medir uma instalação que já roda:

```bash
du -sh /var/qion/data /var/qion/data/qion.db /var/qion/backups
df -h /
```

**Com importação de outro sistema**, o disco também precisa de espaço livre para o pacote: o tamanho do `.zip` mais
o maior destes dois valores: 20% do disco ou 2 vezes o pacote descompactado. Sem isso, a importação recusa o pacote.

Escolha um provedor que deixe aumentar o disco depois, e uma região perto da clínica.

## 2. O que ter em mãos

- [ ] Conta no provedor do servidor, em nome de quem responde pelos dados.
- [ ] Domínio próprio, com acesso para apontá-lo à Cloudflare, e conta na Cloudflare.
- [ ] Chave SSH sua, já cadastrada no servidor: a instalação desliga a entrada por senha.
- [ ] Um lugar seguro, fora do servidor, para senhas e chaves (gerenciador de senhas).
- [ ] Conta de armazenamento para o backup externo (o script pronto usa Backblaze B2).
- [ ] Conforme o uso: certificado ICP-Brasil A1, conta do WhatsApp Business na Meta, conta no Asaas, conta na Brevo.

## 3. Instalar

Todos os comandos rodam no servidor, como root (`ssh root@<ip>`), salvo indicação.

### 3.1 Baixar o código

Use sempre uma versão publicada (tag), nunca a ponta da `main`.

```bash
apt-get update && apt-get install -y git
git clone --branch <tag> https://github.com/qion-open-source/qion-saude.git /opt/qion
```

Isto substitui a Fase 3.2 de `docs/runbook_deploy_producao_beta.md` (envio por `rsync`) e deixa a atualização mais
simples (seção 5).

### 3.2 Preparar o servidor

```bash
bash /opt/qion/deploy/setup-vps.sh
```

- Rode uma vez só: repetir duplica as tarefas de backup e manutenção na agenda (`crontab -u qion -l` mostra).
- Não precisa trocar o domínio dentro do script: ele só aparece na mensagem final. Ignore também o passo
  "Certificado" dessa mensagem: o `deploy/instalar_origin_ca.py` só aceita endereços da QiON.
- No fim, o servidor só aceita SSH (porta 22) e HTTPS (porta 443) vindo da Cloudflare (3.5).

Depois siga, do mesmo guia, "3.4 Instalar dependências do sistema para WeasyPrint" e "3.5 Instalar dependências
Python".

### 3.3 Preencher o `.env`

```bash
cp /opt/qion/.env.exemplo /opt/qion/.env
chown qion:qion /opt/qion/.env && chmod 600 /opt/qion/.env
python3 -c "import secrets; print(secrets.token_hex(32))"    # valor de QUION_ADMIN_SECRET
python3 /opt/qion/deploy/codigo_primeiro_acesso.py           # código do 1º cadastro e linha do hash
nano /opt/qion/.env
```

| Variável | O que pôr |
|---|---|
| `QUION_PUBLIC_BASE_URL` | `https://<dominio>`, sem barra no fim. Não vem no exemplo: acrescente. Sem ela, o QR Code dos documentos e o link de pagamento não funcionam |
| `QUION_ADMIN_SECRET` | O valor gerado acima. Sem ele, o serviço não inicia |
| `QUION_PRIMEIRO_ACESSO_HASH` | O hash gerado acima. Sem ele, a tela do primeiro cadastro fica bloqueada |
| `QUION_CONTACT_EMAIL` | Seu e-mail de contato |
| `QUION_SUPORTE_NOME` | Quem dá suporte a esta instalação (acrescente; vazio mostra `QiON`) |
| `QUION_MARCA_NOME`, `QUION_MARCA_DIR` e `QUION_CODIGO_FONTE_URL` | Só se você mudou o código: nome e imagens próprios e o endereço do seu código (seção 8) |

As variáveis terminadas em `_FERNET_KEY` ficam vazias: o sistema cria e grava cada uma no primeiro uso. A lista
completa está em `docs/manual_configuracao.md`.

### 3.4 Ligar o serviço

```bash
# Confere antes o QUION_ADMIN_SECRET: recusado, o QiON não sobe
sudo -u qion /opt/qion/venv/bin/python /opt/qion/deploy/conferir_segredo_de_sessao.py /opt/qion/.env \
  && systemctl start qion
systemctl is-active qion                                                     # esperado: active
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8000/identity/login   # esperado: 200 ou 30x
```

Não ficou `active`: `journalctl -u qion -n 50` mostra o motivo.

### 3.5 Domínio e certificado

O caminho deste runbook passa pela Cloudflare (o plano gratuito basta): ela esconde o IP do servidor, filtra ataques e
é o que a QiON usa e testa.

1. Ponha o domínio na Cloudflare e crie o registro `A` de `<dominio>` para `<ip>`, com a nuvem laranja ligada.
2. Em **SSL/TLS → Origin Server → Create Certificate**, crie um certificado para `<dominio>` em formato PEM. A chave
   privada só aparece nessa hora.
3. No servidor, cole cada um no seu arquivo:

   ```bash
   install -d -m 0755 /etc/ssl/qion-origin
   nano /etc/ssl/qion-origin/origin.pem                        # o certificado
   (umask 077 && nano /etc/ssl/qion-origin/origin-key.pem)     # a chave privada
   chmod 600 /etc/ssl/qion-origin/origin-key.pem
   ```

4. Ligue o site:

   ```bash
   sed 's/qion\.seudominio\.com\.br/<dominio>/g' /opt/qion/deploy/nginx.conf > /etc/nginx/sites-available/qion
   ln -sfn /etc/nginx/sites-available/qion /etc/nginx/sites-enabled/qion
   nginx -t && systemctl reload nginx
   ```

5. Em **SSL/TLS → Overview**, escolha **Full (strict)**. O modo vale para o domínio inteiro: se ele já tem outros
   sites na Cloudflare, confira antes que todos têm certificado válido no servidor.
6. Confira de fora do servidor:

   ```bash
   curl -s -o /dev/null -w "%{http_code}\n" https://<dominio>/identity/login    # esperado: 200 ou 30x
   ```

**Sem a Cloudflare** o QiON também funciona, mas este runbook não cobre esse caminho, que a QiON não usa nem testa:
você precisa de um certificado público, com renovação, nos mesmos dois arquivos do passo 3, e de abrir as portas no
firewall (`ufw`), que o `setup-vps.sh` deixa só para a Cloudflare. O servidor fica exposto direto na internet.

### 3.6 Primeiro acesso

Abra `https://<dominio>/identity/setup`, informe o código de primeiro acesso (3.3) e cadastre o administrador. O
código vale uma vez.

### 3.7 O que ligar conforme o uso

| Para | Siga |
|---|---|
| Assinatura digital ICP-Brasil | "Fase 5 — ICP-Brasil: bundle e agendamento" de `docs/runbook_deploy_producao_beta.md`, a partir da pasta `/opt/qion` |
| WhatsApp | `docs/manual_implantacao_whatsapp_meta.md` |
| Trazer dados de outro sistema | `docs/manual_exportacao_legado.md` e `docs/manual_implantacao.md`. Ensaie numa instalação separada antes |
| Nome e logotipo da clínica | Na tela, em Configurações → Identidade do sistema |

## 4. Cópias de segurança

O `setup-vps.sh` já agenda o backup local, todo dia às 3h. Falta o que protege de perder o servidor inteiro:

1. **Backup fora do servidor.** Siga "7.1 Backup externo no Backblaze B2" e "7.2 Aviso de backup parado
   (Healthchecks)" de `docs/runbook_deploy_producao_beta.md`, com as suas contas. Onde o guia manda gravar no cofre
   do `qion-operacao` (repositório privado da QiON), grave no seu gerenciador de senhas.
2. **Cópia do `.env` fora do servidor.** O backup **não** leva o `.env`, e é nele que ficam as chaves que abrem o
   certificado digital e as senhas do WhatsApp, do Asaas e do e-mail gravadas no banco. Sem essas chaves, o resto do
   banco restaurado abre, mas o que está cifrado se perde, e o certificado e as contas precisam ser cadastrados de
   novo. Guarde a cópia no gerenciador de senhas e refaça sempre que configurar um desses serviços pela primeira vez.
3. **Teste de restauração** antes de usar com pacientes e a cada três meses, num servidor temporário.

   > **Cuidado:** com o `.env` guardado, o servidor de teste tem as chaves reais. Se o QiON ligar nele com a internet
   > aberta, envia WhatsApp aos pacientes em duplicidade com o servidor de verdade. O corte da saída, abaixo, vem
   > **antes** de ligar o serviço.

   - Prepare o servidor temporário pelos passos 3.1 e 3.2, com a mesma versão do servidor de verdade. **Pule o 3.4, o
     3.5 e o resto desta seção:** o domínio continua apontado para o servidor de verdade, e o backup do teste não pode
     ir para a sua conta.
   - Logo depois do 3.2, rode `systemctl disable qion`: sem isso, um reinício do servidor temporário ligaria o QiON
     antes do corte da saída.
   - Ponha o `.env` guardado em `/opt/qion/.env`, com o dono e a permissão do 3.3, e mude nele duas linhas:
     `QUION_SECURE_COOKIES=false` e `QUION_PUBLIC_BASE_URL=` (vazio).
   - Siga `docs/runbook_restore_backup.md` a partir da seção 3, com "Teste: cortar a saída antes de ligar".
   - Abra pelo túnel, do seu computador: `ssh -L 8000:127.0.0.1:8000 root@<ip do teste>` e, no navegador,
     `http://localhost:8000`.
   - Confira, além da lista da seção 6 daquele runbook, que a tela do WhatsApp em Configurações não avisa que o token
     não pôde ser lido: é a prova de que a cópia do `.env` serve.
   - Apague o servidor temporário no provedor: ele tem dados de pacientes.

4. **Se perder o servidor:** siga `docs/runbook_restore_backup.md` desde o começo, com "Recuperação de um servidor
   perdido". A seção 7 dele refaz no servidor novo o backup externo, o aviso e o ICP-Brasil, que não vêm no backup.

## 5. Atualizar a versão

Leia antes, no `CHANGELOG.md`, as versões entre a sua e a nova. Faça fora do horário de atendimento: o sistema
reinicia. Como root:

```bash
cd / && sudo -u qion /opt/qion/deploy/backup.sh                 # ponto de volta: tem de aparecer "Backup concluído"
cd /opt/qion
sudo -u qion git describe --tags                                # anote a versão atual
sudo -u qion git status --short --untracked-files=no            # esperado: nada
sudo -u qion git fetch --tags origin
sudo -u qion git show <tag>:deploy/conferir_segredo_de_sessao.py | sudo -u qion venv/bin/python -I - .env &&   # recusou: nada abaixo roda
sudo -u qion git checkout <tag> &&
sudo -u qion venv/bin/pip install -r requirements.txt &&
systemctl restart qion && systemctl is-active qion &&           # o banco é atualizado sozinho na subida
bash deploy/atualizar-nginx-conf.sh
```

- O `git show` confere o `QUION_ADMIN_SECRET` com o `deploy/conferir_segredo_de_sessao.py` da versão nova e para antes do
  `checkout` se ele for recusado. Versão anterior à v1.85.0 não tem esse arquivo: aparece um erro do `git show` e a
  atualização segue sem a conferência.
- Compare as configurações que ficam fora de `/opt/qion`:
  `sudo -u qion git diff --stat <tag antiga> <tag> -- deploy/nginx.conf deploy/qion.service`. Se
  `deploy/nginx.conf` mudou, repita o passo 4 da 3.5. Se `deploy/qion.service` mudou, copie-o para
  `/etc/systemd/system/` e rode `systemctl daemon-reload && systemctl restart qion`.
- Na Cloudflare, limpe o cache: **Caching → Configuration → Purge Everything**.
- Entre no sistema e abra a agenda, um paciente e um documento.

**Voltar atrás.** Se a versão nova não mexeu no banco
(`sudo -u qion git diff --name-only <tag antiga> <tag> -- app/migrations/` sem nenhuma linha), repita os comandos
com a tag antiga. Se mexeu, a versão antiga não entende o banco novo: siga os passos 1 e 2 de "Voltar para uma versão
anterior" de `docs/runbook_deploy_producao_beta.md` e, no lugar do passo 3, faça o `git checkout` da tag antiga, o
`pip install` e `systemctl start qion`. O que foi gravado depois do backup se perde.

## 6. Acompanhar

| O quê | Quando | Como |
|---|---|---|
| Backup feito e enviado | Todo dia, pelo aviso da 7.2 | `tail -3 /var/log/qion-backup.log` |
| Disco, memória e processador | Toda semana no primeiro mês; depois, todo mês | `df -h /`, `free -m` e o painel do provedor |
| Versão nova e falha de segurança | Todo mês | Página de versões do repositório público e `SECURITY.md` |
| Atualizações do Ubuntu | Todo mês | `apt-get update && apt-get upgrade`, depois do backup |
| Faixas de endereço da Cloudflare | A cada versão | `bash /opt/qion/deploy/configurar-firewall-cliente.sh /opt/qion/deploy/nginx-http.conf` |
| Vencimento do certificado | Uma vez por ano | `openssl x509 -enddate -noout -in /etc/ssl/qion-origin/origin.pem` |

O que olhar primeiro em cada alerta: `docs/runbook_monitoramento.md`, "Tabela — alerta → o que olhar primeiro".

## 7. O que não usar dos guias da QiON

Estas ferramentas estão no código, mas dependem das contas da QiON:

- `deploy/provisionar_cliente_vultr.py`, `deploy/provisionar_cliente.py` e os dois runbooks multicliente: criam
  servidores sob a zona `qion.site`.
- `deploy/instalar_origin_ca.py`: só aceita endereços de `qion.site`.
- Os workflows `.github/workflows/deploy-*.yml`: precisam de segredos que a cópia pública não tem.
- Os passos que citam o repositório `qion-operacao`: ele é privado.

## 8. Licença e marca

- O código é AGPL-3.0-or-later. **Se você mudar o código** e outras pessoas usarem o sistema pela rede, ofereça a
  elas o código mudado: publique-o e ponha o endereço em `QUION_CODIGO_FONTE_URL`, que aparece na página `/sobre`.
- O nome e o logotipo QiON não são licenciados. Quem distribui uma versão modificada troca o nome e as imagens
  (`docs/licenciamento.md`, "Marca configurável").

## 9. Conferência antes de usar com pacientes

- [ ] `https://<dominio>` abre com cadeado, e `http://<ip>:8000` não abre de fora.
- [ ] `ufw status`: porta 22 aberta e 443 só para a Cloudflare.
- [ ] `sshd -T | grep -E '^(passwordauthentication|permitrootlogin) '` → `no` e `without-password`.
- [ ] `timedatectl` mostra `America/Sao_Paulo` (lembretes e agenda usam a hora do servidor).
- [ ] `crontab -u qion -l`: uma linha de `backup.sh` e duas de `manutencao-sqlite.sh`.
- [ ] Um documento de teste gera PDF, e o QR Code dele abre no endereço certo.
- [ ] Backup externo com "Upload B2 OK" e aviso de backup parado testado.
- [ ] Cópia do `.env` guardada fora do servidor.
- [ ] Restauração testada num servidor descartável.
