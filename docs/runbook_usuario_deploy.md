# Runbook — usuário de deploy `qion-ci` (workflows sem root)

Os workflows `.github/workflows/deploy-classico.yml` e `deploy-multicliente.yml` entram no servidor como
`qion-ci`, não como `root` (item 20.7 do painel Backlog QiON, decisão D3 de
`docs/protocolo_governanca_github.md`). O `qion-ci` só consegue:

- rodar qualquer comando **como o usuário `qion`** (o dono de `/opt/qion`): enviar o código, `git`,
  `pip` no venv;
- rodar **como root** um único comando: `/usr/bin/systemctl restart qion`.

A chave do `qion-ci` é só do GitHub, no segredo `DEPLOY_CI_SSH_KEY` do environment `producao` (item
20.18). A chave `qion_deploy` continua
abrindo o `root` para os runbooks manuais e não fica mais no GitHub.

O nginx não é recarregado pelos workflows: eles só comparam `deploy/nginx-http.conf` com
`/etc/nginx/conf.d/qion.conf`. Se o arquivo mudou na versão, o passo "Conferir configuração do nginx"
termina em erro (o código novo já está no ar) e a troca é feita como root (seção 6).

## 1. Gerar a chave (uma vez, no seu terminal)

No Git Bash, na sua máquina (a chave privada nunca passa pelo Claude Code nem pela Cowork). Não use o
PowerShell: no 5.1 o `-N ""` e o `<` deste bloco falham.

```bash
ssh-keygen -t ed25519 -C qion-ci -N "" -f ~/.ssh/qion_ci
gh secret set DEPLOY_CI_SSH_KEY --env producao --repo ACAMODESTO/qion < ~/.ssh/qion_ci
```

O segredo vai no environment `producao`, não no repositório: os workflows usam o environment desde o
item 20.18, e um segredo de mesmo nome no environment vale mais que o de repositório (gravado só no
repositório, ele seria ignorado).

Guarde `~/.ssh/qion_ci.pub` (usada na seção 2). Depois da seção 4, a privada `~/.ssh/qion_ci` pode
ser apagada da sua máquina: ela só precisa existir no segredo.

A privada foi apagada em 2026-12-05 (item 20.17). Para entrar à mão como `qion-ci`, gere uma chave nova
por esta seção e instale-a pela seção 2 nos 5 servidores: a seção 2 troca a chave, e o segredo passa a
ser o da chave nova.

## 2. Criar o usuário num servidor (como root, com a sua chave)

No Git Bash, na raiz do repositório (com `deploy/criar-usuario-deploy.sh` presente):

```bash
ssh -i ~/.ssh/qion_deploy root@<ip> "bash -s -- '$(cat ~/.ssh/qion_ci.pub)'" < deploy/criar-usuario-deploy.sh
```

Saída esperada: `QION: usuário qion-ci pronto (chave gravada e regras de sudo aprovadas pelo visudo)`.
Rodar de novo é seguro: troca a chave e regrava as regras.

Conferências no mesmo servidor, também no Git Bash:

```bash
ssh -i ~/.ssh/qion_ci qion-ci@<ip> "sudo -n -u qion true && sudo -n -l /usr/bin/systemctl restart qion"
ssh -i ~/.ssh/qion_deploy root@<ip> "find /opt/qion -xdev ! -user qion | head"
```

A primeira imprime `/usr/bin/systemctl restart qion`. A segunda não imprime nada; se listar arquivos,
eles são de outro dono e o `qion-ci` não conseguirá trocá-los: corrija com
`ssh -i ~/.ssh/qion_deploy root@<ip> "chown -R qion:qion /opt/qion"`.

## 3. Primeiro teste: `app.qion.site`, antes do merge

> **Desde o item 20.18** o job `deploy` usa o environment `producao`, que só aceita execuções disparadas
> da `main`: com `--ref <branch-da-PR>`, o GitHub não deixa o job rodar e nada muda no servidor. Por isso
> uma mudança nos workflows só se testa depois do merge, com `--ref main`, reinstalando a versão que já
> está no servidor (comando do passo 2); se falhar, veja a seção 7. Os passos abaixo registram o teste do
> item 20.7.

1. Seção 2 no servidor de `app.qion.site`.
2. No PowerShell, rode o workflow clássico **a partir da branch da PR** (`--ref main`, se a PR já foi
   mesclada e a branch apagada), reinstalando a versão que já está no servidor (nada muda para quem
   usa o sistema):

   ```powershell
   gh workflow run deploy-classico.yml --repo ACAMODESTO/qion --ref <branch-da-PR> `
     -f ip=<ip> -f versao=<tag instalada> -f requirements_changed=false -f purge_cache=false
   gh run watch --repo ACAMODESTO/qion --exit-status
   ```

3. Esperado: todos os passos verdes, com `local: 307` no restart e `nginx-http.conf igual ao instalado`.
   Se falhar antes do merge, a PR não é mesclada: o servidor segue com a versão de antes e o root
   intacto. Se a PR já estiver mesclada, veja a seção 7.

## 4. Os servidores multicliente, depois do teste

1. Seção 2 em cada um dos 4 servidores multicliente (pode ser em horário de uso: criar o usuário
   não reinicia nada).
2. Mescle a PR. A partir daí os dois workflows da `main` entram como `qion-ci`; um servidor sem o
   usuário falha no passo "Conferir usuario de deploy (qion-ci) e regras de sudo", antes de mudar
   qualquer coisa.
3. No próximo deploy de versão, confira no log de cada servidor o passo do restart e o do nginx.
4. Com os 5 servidores implantados pelo `qion-ci`, apague o segredo antigo:
   `gh secret delete DEPLOY_SSH_KEY --repo ACAMODESTO/qion`.

## 5. Servidor novo

Depois do provisionamento (`docs/runbook_deploy_multicliente_vultr.md` ou
`docs/runbook_deploy_multicliente.md`) e antes do primeiro deploy pelo workflow, rode a seção 2 nele.

## 6. `deploy/nginx-http.conf` mudou na versão

O passo "Conferir configuração do nginx" termina com
`nginx-http.conf mudou nesta versao: como root, rode bash /opt/qion/deploy/atualizar-nginx-conf.sh`.
Em cada servidor atualizado, no Git Bash:

```bash
ssh -i ~/.ssh/qion_deploy root@<ip> "bash /opt/qion/deploy/atualizar-nginx-conf.sh"
```

O script só recarrega o nginx se o `nginx -t` passar; se falhar, volta a cópia anterior.

## 7. Desfazer

O segredo `DEPLOY_SSH_KEY` (chave do root) é apagado no passo 4 da seção 4. Depois disso, reverter a
PR sozinho deixa os workflows sem chave, e eles falham antes de entrar no servidor. Há dois caminhos:

- **Voltar os workflows ao root:** reverter a PR **e** regravar o segredo com a chave do root, no Git
  Bash: `gh secret set DEPLOY_SSH_KEY --repo ACAMODESTO/qion < ~/.ssh/qion_deploy`. Isso devolve ao
  GitHub o acesso de root que o item 20.7 tirou; apague o segredo de novo ao voltar para o `qion-ci`.
- **Sem os workflows:** instalar a versão pelos comandos manuais como root
  (`docs/runbook_deploy_producao_beta.md`, "Referência: comandos de operação diária", e
  `docs/runbook_deploy_multicliente.md`, Fase 5), sem mexer na PR nem nos segredos.

Para tirar o usuário de um servidor, no Git Bash:

```bash
ssh -i ~/.ssh/qion_deploy root@<ip> "rm -f /etc/sudoers.d/qion-ci && userdel -r qion-ci"
```
