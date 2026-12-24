# Protocolo — Governança GitHub: menor privilégio para agentes e checklist de publicação

> **Natureza deste arquivo:** procedimento permanente (função §2.4 de `docs/protocolo_editorial_documentacao.md`,
> Protocolo) — **não** segue o ciclo gerado → executado → arquivado. É reverificado antes de cada release e no dia
> da publicação do repositório (seção 8). Criado em 2026-09-21 a partir de
> `docs/archive/prompt_governanca_github_menor_privilegio.md`. Os controles do lado do GitHub **não são versionados**;
> este documento é o único registro do que existe, do que não é enforçável hoje e do que deve ser aplicado na
> publicação.

---

## 1. Objetivo e escopo

Garantir, por controles verificáveis (não só por convenção), o acesso mínimo de cada ator ao GitHub. Complementa
`docs/protocolo_branch_push_pr_prompts.md` (ciclo branch/push/Draft PR) e **não** altera
`docs/prompt_governanca_versao.md`, exceto pelas pendências registradas na seção 6 (§6.1 passo 3 e §6.3, que criou o Passo 14).

## 2. Modelo de menor privilégio

| Ator | Credencial GitHub | Pode |
|---|---|---|
| Cowork (bridge `device_bash`, VM Linux) | nenhuma (sem `gh`, sem `.gitconfig` global, sem credential helper — verificado pela Cowork em 2026-09-21) | ler o repositório; gerar prompts; nunca `git add`/`commit`/`push` |
| Claude Code (máquina real, Windows) | `gh` autenticado como `ACAMODESTO` | branch, commit, push de branch, Draft PR |
| Augusto | dono da conta | merge, bump, tag, push de `main`/tag, aprovar deploy |

A ausência de credencial na Cowork **é** a barreira de menor privilégio e deve ser mantida. Regras derivadas:

- A credencial do `gh` da máquina real existe **só** lá e nunca em ambiente que a Cowork alcance.
- Leituras de `git` pela Cowork usam `git --no-optional-locks …` (ou `GIT_OPTIONAL_LOCKS=0`), que evita o refresh
  de índice associado ao `.git/index.lock` órfão do bridge (`C:\Dev\CLAUDE.md`, seção do bridge). **Recomendação não
  verificada:** a Cowork usou a flag na consulta de 2026-09-21 sem reproduzir o aviso, mas uma amostra não prova.
- `permissions.allow` para `git`, `rm`/`Remove-Item` e alvos `CLAUDE.md`/`.git/` continua proibido
  (`C:\Dev\CLAUDE.md`, seção "Bloqueio pelo classificador de auto mode").

## 3. Matriz de disponibilidade por plano/visibilidade

Consulta da documentação do GitHub: 2026-09-21 (transcrita do prompt de origem, que cita as fontes abaixo; a
execução de 2026-09-21 não reconsultou as páginas, apenas o comportamento observado da API, marcado como
"observado"). Célula sem fonte = "não verificado".

| Controle | Público (todos os planos) | Privado Free | Privado Pro/Team | Privado Enterprise |
|---|---|---|---|---|
| Rulesets | sim (Free em público) | **não** — observado: `403` "Upgrade to GitHub Pro or make this repository public" | sim | sim |
| Proteção de branch clássica | não verificado (a mesma mensagem `403` sugere disponível) | **não** — observado: `403`, mesma mensagem | não verificado (a mensagem cita Pro) | não verificado |
| *Required reviewers* de environment | sim | **não** (só em público, para Free/Pro/Team) | **não** (idem) | sim (por exclusão: a restrição citada vale só para Free/Pro/Team) |
| *Environment secrets* | sim | **não** (só em público, no Free) | sim (privado exige Pro ou Team) | não verificado |
| *Deployment branches/tags* | sim | **não** | sim (privado exige Pro ou Team) | não verificado |
| `permissions:` de workflow | não verificado | não verificado | não verificado | não verificado |
| *Delete head branches* | sim (basta admin no repositório; sem exigência de plano) | **sim** — ligado em `ACAMODESTO/qion` em 2026-09-24 (`delete_branch_on_merge: true`) | sim (mesma documentação) | não verificado |
| Secret scanning / push protection | não verificado | não verificado | não verificado | não verificado |

Fontes:

- <https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments> — *"If you
  are on a GitHub Free, GitHub Pro, or GitHub Team plan, required reviewers are only available for public
  repositories"*; *"If you are using GitHub Free, environment secrets are only available in public repositories"*;
  deployment branches/tags em repositório privado exigem Pro ou Team.
- <https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments>
  (consulta de 2026-11-15) — environments, segredos de environment e regras de proteção existem em
  repositório público em todos os planos; em privado, a criação de environment exige GitHub Pro (usuário) ou
  GitHub Team (organização), e revisor obrigatório e tempo de espera continuam só em público nesses planos.
- <https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets>
  — *"Rulesets are available in public repositories with GitHub Free … and in public and private repositories
  with GitHub Pro, GitHub Team, and GitHub Enterprise Cloud"*.
- <https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-the-automatic-deletion-of-branches>
  — *"Anyone with admin permissions to a repository can enable or disable the automatic deletion of
  branches."*; regras de proteção e rulesets podem impedir a exclusão das branches que cobrem.
- <https://code.claude.com/docs/en/github-actions> (seção "GitHub App permissions") — ver seção 7.

`ACAMODESTO/qion` é privado e de conta pessoal, com GitHub Pro desde 2026-12-05 (item 20.17), e **continua
privado** depois da publicação
(D5–D7, §9): o código sai sob AGPLv3 como cópia limpa em `qion-open-source/qion-saude` (meta até 02/01/2027,
Fase 18 do backlog). Os controles marcados "não" passam a valer no privado com o GitHub Pro (§6.1) e existem
no público desde a criação (§6.2).

## 4. Estado verificado

Atualização de **2026-12-05** (itens 20.17 e 20.18): proteções aplicadas por Augusto; estado conferido pelas
saídas do `gh` que ele colou e pelos relatórios do Claude Code (a Cowork não tem credencial GitHub). Só nomes
de segredos, nunca valores.

| Item | Resultado |
|---|---|
| Plano | GitHub Pro na conta `ACAMODESTO`: rulesets e environments respondem sem `403` |
| Ruleset `main-protegida` (id 28822571) | ativo: `deletion`, `non_fast_forward`, `pull_request` (0 aprovações), `required_status_checks` (`conformidade`, `strict` false); bypass `User` 36016597 (`ACAMODESTO`) com `bypass_mode: always`. O GitHub acrescentou `allowed_merge_methods` e `require_extra_approval_for_unattributed_changes: true`, sem efeito com 0 aprovações |
| Ruleset `protecao-main` (id 22966508) | ativo desde 2026-09-11, anterior a este protocolo: só `deletion` e `non_fast_forward`, sem bypass. Mantido (§6.1 passo 2) |
| Environment `producao` | *deployment branches* por política própria, com uma regra só: a branch `main`. Sem revisor |
| Segredos do environment `producao` | `CF_API_TOKEN`, `CF_ZONE_ID`, `DEPLOY_CI_SSH_KEY` |
| Segredos de repositório | nenhum (`gh secret list --repo ACAMODESTO/qion` vazio): os três foram apagados em 2026-12-05, depois do teste verde (§6.1 passo 5) |
| Teste do environment (§6.1 passo 5) | 1ª tentativa: SSH, envio, restart e nginx verdes, mas a purga da Cloudflare deu erro `7003` porque o `CF_ZONE_ID` copiado para o environment estava errado — o que mostrou na prática que o segredo do environment vale mais que o de repositório. Augusto regravou `CF_ZONE_ID` e `CF_API_TOKEN` no environment; a 2ª tentativa ficou toda verde (purga com `success: true`) |
| Chave do `qion-ci` | trocada em 2026-12-05 (ed25519 nova), instalada nos 5 servidores pela seção 2 de `docs/runbook_usuario_deploy.md` e conferida com `BatchMode`. A privada `~/.ssh/qion_ci` foi apagada da máquina de Augusto no mesmo dia, depois dos deploys verdes da v1.80.0 nos 5 servidores (os primeiros sem os segredos de repositório): a única cópia é o segredo `DEPLOY_CI_SSH_KEY` do environment |
| Permissões padrão de workflow e `delete_branch_on_merge` | sem mudança (`read`/`false`; `true`) |

A tabela abaixo é a verificação original, mantida como histórico.

Verificado em **2026-09-21**, somente leitura (`GET`), a partir da máquina real, `HEAD` `52f3fcb`.

| Item | Resultado |
|---|---|
| Login (`gh api user`) | `ACAMODESTO` |
| Plano (`.plan.name`) | indisponível (`null` para o escopo do token) |
| Visibilidade do repositório | `private: true` |
| Branch padrão | `main` |
| Permissões do token sobre o repositório | admin, maintain, push, triage, pull |
| `delete_branch_on_merge` | `true` — ligado por Augusto em 2026-09-24 (antes `false`) |
| Permissões padrão de workflow | `default_workflow_permissions: read`; `can_approve_pull_request_reviews: false` |
| Segredos de repositório (só nomes) | `CF_API_TOKEN`, `CF_ZONE_ID`, `DEPLOY_SSH_KEY`. Em 2026-12-01, por `gh secret list`: `CF_API_TOKEN`, `CF_ZONE_ID`, `DEPLOY_CI_SSH_KEY` (o `DEPLOY_SSH_KEY` saiu no item 20.7) |
| Environments | nenhum (`total_count: 0`) |
| Rulesets | `403` — "Upgrade to GitHub Pro or make this repository public to enable this feature." |
| Proteção de `main` | `403` — mesma mensagem |
| Token do `gh` | tipo OAuth do `gh` (armazenado no keyring); escopos `gist`, `read:org`, `repo` |
| Credential helper do Git | `manager` (Git Credential Manager), definido em `C:/Program Files/Git/etc/gitconfig` |
| Credencial usada pelo `git` (verificada em 2026-09-23 por Augusto) | app OAuth "Git Credential Manager" (git-ecosystem); escopos `gist`, `repo`, `workflow`. A conta não tem PAT clássico, token *fine-grained*, GitHub App nem OAuth App próprio |
| URL do remote sem credencial embutida | sim (`https://github.com/ACAMODESTO/qion.git`) |

Observação: o escopo `repo` dá controle total dos repositórios privados da conta (incluindo administração), e o
token **não** tem o escopo `workflow`. Observado em 2026-09-21: o `git push` de uma branch que altera arquivos em
`.github/workflows/` foi aceito — o `git` autentica pelo Git Credential Manager (`manager`), credencial
distinta do token do `gh`; em 2026-09-23 Augusto verificou que ela tem o escopo `workflow` (tabela acima), o que
explica o push aceito. Esses dados embasam a decisão **D2** (decidida em 2026-09-23, §9).

## 5. Controles ativos hoje

- `permissions: contents: read` no nível raiz de `deploy-classico.yml` e `deploy-multicliente.yml`.
- Passo `Validar entradas` como primeiro passo dos dois workflows: `ip` deve ser IPv4 com octetos de 0 a
  255, sem zero à esquerda
  (`^((25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])\.){3}(25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])$`), e
  `versao` deve casar `^v[0-9]+\.[0-9]+\.[0-9]+$` antes de qualquer `checkout`, chave SSH ou `ssh`/`rsync`
  como `root`. Coberto por `tests/deploy/test_workflows_deploy.py`. Limitação aceita (item 20.10): o
  `concurrency.group` usa o `ip` como digitado e é avaliado antes da validação; grafias alternativas do
  mesmo IP (zero à esquerda) são rejeitadas no primeiro passo e não chegam ao servidor.
- Nenhuma regra `permissions.allow` para `git` em `.claude/settings.local.json` (não versionado); só regras de
  `gh workflow run`/`gh run`/`ssh` do deploy.
- PR e merge manuais (`docs/protocolo_branch_push_pr_prompts.md` §5); Draft PR por execução.
- Desde 2026-12-05 (item 20.17): rulesets `main-protegida` e `protecao-main` na `main`, e environment
  `producao` restrito à `main`, com os segredos do deploy (§4).
- Desde o item 20.18: o job `deploy` dos dois workflows declara `environment: producao`. Disparado de outra
  branch que não a `main`, o GitHub não deixa o job rodar (a regra de *deployment branches* é conferida
  contra o `GITHUB_REF` da execução) e os segredos do environment não chegam a ele. Coberto por
  `tests/deploy/test_workflows_deploy.py`.

**Limitação honesta.** O `gh` do agente usa a credencial de Augusto. Nenhum gate do GitHub separa "Augusto" de
"agente rodando como Augusto": os controles acima protegem contra erro, disparo por branch errada e credencial
de CI vazada, **não** contra o uso legítimo da credencial pelo agente. A barreira estrutural seria um PAT
*fine-grained* dedicado ao Claude Code (decisão **D2**, seção 9 — decidida em 2026-09-23: não criar antes da publicação).

## 6. Checklist das proteções e da publicação (cópia limpa, Fase 18)

Modelo vigente desde as decisões **D5–D7** (15/11/2026, item 20.16 do backlog; §9): o repositório
`ACAMODESTO/qion` **continua privado** e é a única fonte do código e do deploy; a publicação é uma cópia
limpa, sem histórico, gerada por `scripts/exportar_publicacao.py` e enviada a `qion-open-source/qion-saude`
(organização QiON Open Source Solutions). Itens de configuração remota ou segredo têm **executor: Augusto**.
A §6.1 foi aplicada por inteiro em 2026-12-05 (itens 20.17 e 20.18); a §6.2 ainda não.

### 6.1 Repositório privado `ACAMODESTO/qion` (D5) — depois do go-live de 23/11/2026

1. **Assinar o GitHub Pro** na conta `ACAMODESTO` (executor: Augusto). Sem ele, rulesets e segredos de
   environment não existem em repositório privado (§3). **Aplicado em 2026-12-05.**
2. **Ruleset em `main`** (executor: Augusto). Payload de referência — validar contra a REST API vigente antes de
   aplicar, via `gh api -X POST repos/ACAMODESTO/qion/rulesets --input <arquivo>`. Inclui `required_status_checks`
   com o *context* `conformidade` — id do job de `.github/workflows/conformidade.yml`, que roda
   `scripts/check_conformance.py` em PR e push em `main` e nas linhas `release/**` —, com
   `strict_required_status_checks_policy: false` (não obriga a branch a estar atualizada com `main` antes do
   merge). O formato exato dessa regra também deve ser validado contra a REST API vigente antes de aplicar.
   `<ACTOR_TYPE>`/`<ACTOR_ID>` em `bypass_actors` são
   marcadores a validar (ver passo 3):

   ```json
   {
     "name": "main-protegida",
     "target": "branch",
     "enforcement": "active",
     "bypass_actors": [
       { "actor_type": "<ACTOR_TYPE>", "actor_id": "<ACTOR_ID>", "bypass_mode": "always" }
     ],
     "conditions": { "ref_name": { "include": ["~DEFAULT_BRANCH"], "exclude": [] } },
     "rules": [
       { "type": "deletion" },
       { "type": "non_fast_forward" },
       { "type": "pull_request", "parameters": {
           "required_approving_review_count": 0,
           "dismiss_stale_reviews_on_push": false,
           "require_code_owner_review": false,
           "require_last_push_approval": false,
           "required_review_thread_resolution": false } },
       { "type": "required_status_checks", "parameters": {
           "strict_required_status_checks_policy": false,
           "required_status_checks": [ { "context": "conformidade" } ] } }
     ]
   }
   ```

   `required_approving_review_count` = 0 porque o autor não aprova o próprio PR (operador único hoje; havendo
   revisor, subir para 1). O histórico usa merge commits (`52f3fcb` "Merge pull request #21"), logo **não**
   exigir histórico linear.
   **Aplicado em 2026-12-05** (id 28822571; ator `User`, com o id de `gh api user --jq .id`; estado na §4). O
   ruleset `protecao-main` (id 22966508), criado em 2026-09-11 com `deletion` e `non_fast_forward` e sem
   bypass, foi **mantido**: não bloqueia o push normal (avanço rápido) do Passo 12 e continua impedindo
   apagar ou reescrever a `main`, inclusive para quem está no bypass do `main-protegida`.
3. **Ruleset × Passo 12** — decisão **D4, decidida em 23/09/2026: opção (a)**.
   O Passo 12 de `docs/prompt_governanca_versao.md` executa `git push origin main` e `git push origin "vX.Y.Z"`
   direto; um ruleset que exija PR em `main` bloquearia o Passo 12. Augusto entra em `bypass_actors` com
   `bypass_mode: "always"` e o Passo 12 fica como está. **Não** usar `pull_request`: segundo a documentação da
   REST API de rulesets (`https://docs.github.com/en/rest/repos/rules`), `bypass_mode` aceita `always`,
   `pull_request` e `exempt`, e "`pull_request` means that an actor can only bypass rules on pull requests" —
   não liberaria o push direto. O ator fica como marcador a validar contra a API vigente antes de aplicar:
   `User` com o id numérico de `gh api user --jq .id`, ou `RepositoryRole` de admin (qual dos dois vale num
   repositório pessoal não foi verificado). A opção (b) — PR de release e tag após o merge — foi descartada.
   **Linha de manutenção `release/vX.Y.x`** (Variante U de `docs/prompt_governanca_versao.md`, item 1.43 do
   painel "Backlog Achados de Uso"): o ruleset `main-protegida` vale só para a `main`, e a linha fica sem
   ruleset próprio. Assim o Passo 12 da Variante U envia o bump e a tag direto para `release/vX.Y.x`, sem
   bypass, e a correção entra nela por PR (`fix/<slug>`, merge de Augusto). A conformidade de
   `.github/workflows/conformidade.yml` roda em PR e push para `release/**` desde a versão que trouxe esse
   gatilho: numa linha criada de tag mais antiga, que ainda não o traz, o arquivo do workflow é o da tag e
   só dispara para `main`, e o verde da PR continua sendo o local.
4. **Environment `producao`** (executor: Augusto): *deployment branches* = só `main`. **Sem** *required
   reviewer*: em repositório privado ele só existe no GitHub Enterprise (§3); a aprovação do deploy continua
   sendo Augusto disparar o workflow. Referência:
   `gh api -X PUT repos/ACAMODESTO/qion/environments/producao --input <arquivo>`. **Aplicado em 2026-12-05.**
5. **Segredos no environment, em quatro etapas**, **concluídas em 2026-12-05** (executor: Augusto, no Git
   Bash do próprio terminal — no PowerShell o `<` não funciona; o valor nunca passa pelo agente nem por log):
   - **Copiar** (feito em 2026-12-05):
     `gh secret set DEPLOY_CI_SSH_KEY --env producao --repo ACAMODESTO/qion < <caminho-da-chave-no-terminal-de-Augusto>`;
     idem `CF_API_TOKEN` e `CF_ZONE_ID`. Os de repositório ficaram até a terceira etapa: antes do passo 6, os
     workflows só liam segredos de repositório.
   - **Testar** depois do merge do passo 6: um deploy do `deploy-classico.yml` com `--ref main` (o
     environment só aceita a `main`) em `app.qion.site`, reinstalando a versão que já está lá, com
     `purge_cache=true` para usar os três segredos; todos os passos verdes. **Feito em 2026-12-05**, verde na
     2ª tentativa (a 1ª deu o erro `7003` da §4).
   - **Apagar os de repositório** só depois do teste verde: `gh secret delete <NOME> --repo ACAMODESTO/qion`
     para os três; conferir com `gh secret list --repo ACAMODESTO/qion` (nenhum) e
     `gh secret list --env producao --repo ACAMODESTO/qion` (os três). **Feito em 2026-12-05.**
   - **Apagar a chave privada local** (`~/.ssh/qion_ci`) só depois do primeiro deploy verde sem os segredos de
     repositório (o próximo deploy de versão serve). Até lá ela permite regravar o segredo sem trocar a chave
     nos 5 servidores. **Feito em 2026-12-05**, depois dos deploys da v1.80.0. Para entrar à mão como
     `qion-ci`, gere chave nova (seções 1 e 2 de `docs/runbook_usuario_deploy.md`).

   Com o mesmo nome nos dois níveis, o segredo do environment vale mais que o de repositório
   (<https://docs.github.com/en/actions/reference/security/secrets>, consulta de 2026-12-05), o que o erro
   `7003` do 1º teste confirmou (§4). Motivo da migração:
   `workflow_dispatch` executa a definição do workflow da `--ref` escolhida; com segredo de **repositório**,
   uma branch com o `.yml` alterado (sem `environment:`) leria a chave — com segredo de **environment**
   restrito a `main`, não. Também conferir as permissões padrão de workflow (hoje `read`, seção 4).
6. **Nos dois workflows de deploy** (item 20.18, PR #347, **aplicado em 2026-12-05**): `environment: producao`
   no job `deploy` de `deploy-classico.yml` e `deploy-multicliente.yml`, coberto por
   `tests/deploy/test_workflows_deploy.py`.
   Disparado de outra branch que não a `main`, o job não roda: mudança nos workflows só se testa depois do
   merge, com `--ref main` (`docs/runbook_usuario_deploy.md`, seção 3).
7. **Chave de deploy (D3, decidida em 30/11/2026):** os workflows entram como `qion-ci`, com chave própria no
   segredo `DEPLOY_CI_SSH_KEY` e `sudo` restrito (como `qion`, qualquer comando; como root, só
   `systemctl restart qion`); a chave `qion_deploy` fica só com o `root`, para os runbooks manuais. Troca e
   teste em `docs/runbook_usuario_deploy.md`.
8. *Automatically delete head branches* já está ligado desde 2026-09-24 — só conferir
   (`gh api repos/ACAMODESTO/qion --jq .delete_branch_on_merge` deve devolver `true`).

### 6.2 Repositório público `qion-open-source/qion-saude` — no dia da publicação (até 02/01/2027)

O repositório foi criado privado e vazio em 15/11/2026. Ele **não guarda segredo nem environment** e nunca
faz deploy: os workflows de deploy vão na cópia (são parte dos scripts de instalação e os testes de `tests/deploy/`
os leem), mas sem segredos não rodam. Depois da primeira cópia, Augusto os desliga no repositório público, para que
ninguém os dispare ali por engano, com o endereço de um servidor nas entradas e o log à vista de todos (item 25.8):
`gh workflow disable deploy-classico.yml --repo qion-open-source/qion-saude` e o mesmo com `deploy-multicliente.yml`.
Conferência: `gh api repos/qion-open-source/qion-saude/actions/workflows --jq '.workflows[] | [.path, .state] | @tsv'`
mostra os dois em `disabled_manually`.

1. **Primeira cópia** pelo procedimento da §6.3 (Passo 14 de `docs/prompt_governanca_versao.md`), com
   `gitleaks dir .` rodado de dentro da pasta exportada, sem achado. Falsos positivos conferidos ficam em
   `.gitleaksignore` (fingerprint, sem valor). Cada entrada do snapshot leva o número da linha marcada, e
   `tests/test_gitleaksignore.py` confere que essa linha ainda tem o trecho conferido (um pedaço curto, nunca o
   valor): ao mover a linha, corrija o número; ao acrescentar entrada, acrescente o trecho no teste. Como a
   cópia não leva histórico, o histórico do privado nunca é publicado.
2. **Ruleset `main-protegida`** (executor: Augusto): o mesmo payload da §6.1 passo 2, aplicado com
   `gh api -X POST repos/qion-open-source/qion-saude/rulesets --input <arquivo>`. O ator de bypass é quem envia
   o commit de cada versão (Augusto); validar o `actor_type` contra a API vigente (`OrganizationAdmin` ou
   `RepositoryRole` de admin, não verificado).
3. **Recursos de segurança** (executor: Augusto): *secret scanning*, *push protection* e *private vulnerability
   reporting* (o `SECURITY.md` aponta o canal); *Automatically delete head branches* ligado.
   Também antes de abrir: criar os rótulos das Issues com os comandos de `docs/protocolo_gestao_defeitos_qion.md` §3 e o
   marco (milestone) da próxima versão. Rótulo que não existe não entra na Issue aberta pelo formulário.
4. **Tornar público** só depois do primeiro push conferido (árvore igual à pasta exportada).
5. Conferir no ar que `/sobre` de uma instância mostra `https://github.com/qion-open-source/qion-saude`.
6. Conferir em `https://github.com/qion-open-source/qion-saude/issues/new/choose` os três formulários e o aviso privado.

### 6.3 Publicação de cada versão (D6)

Uma versão do privado = um commit no público, com a mesma tag. O procedimento é o Passo 14 (opcional) de
`docs/prompt_governanca_versao.md`: o Claude Code exporta a tag com `scripts/exportar_publicacao.py`, roda
`gitleaks dir .` de dentro da pasta exportada, substitui a árvore do clone local do público, devolve o bit de
execução aos arquivos que o têm na tag, faz o commit "QiON Saúde vX.Y.Z", confere a árvore com
`scripts/exportar_publicacao.py --conferir` e cria a tag, **sem** enviar; Augusto confere e faz o push (bypass da
§6.2 passo 2). Nunca se publica commit fora de versão.

### 6.4 Contribuições recebidas no público (D7)

O privado é a única fonte; o público é gerado a partir dele. Por isso **nenhum PR é mesclado no público**: a
exportação seguinte apagaria a mudança.

1. O PR é revisado no público (conversa, conformidade do `conformidade.yml`, DCO com `Signed-off-by`).
2. Aceito, o Claude Code aplica o patch no privado, preservando autor e `Signed-off-by`:
   `gh pr diff <N> --repo qion-open-source/qion-saude --patch > pr.patch` e `git am --3way pr.patch`, numa branch
   `contrib/pr-<N>-<slug>`, com a mesma conformidade e testes de qualquer mudança e Draft PR no privado. PR que
   altera `.github/workflows/` ou `deploy/` exige revisão linha a linha de Augusto.
3. Augusto mescla no privado. A versão seguinte leva a mudança ao público; o commit da versão traz uma linha
   `Co-authored-by:` por contribuinte e o `CHANGELOG.md` dá o crédito.
4. O PR do público é fechado com um comentário que aponta a versão em que a mudança entrou.

### 6.5 Cópia do código no GitHub do cliente (Cláusula 9.4 do contrato)

A cada versão instalada no servidor de um cliente, a cópia do código dessa versão vai para um repositório GitHub do
cliente, criado por ele, com o QiON convidado com acesso de escrita. É a mesma pasta exportada da §6.3, num commit
por versão com a mesma tag, preparado pelo Claude Code no clone local (`C:\Dev\copias-codigo\<conta>`) e enviado
por Augusto: Passo 15 de `docs/prompt_governanca_versao.md`. Nenhuma credencial do QiON fica no servidor ou neste
repositório; o envio usa o usuário do GitHub de Augusto. Conta cujo contrato não tem a cláusula fica de fora,
com o registro em `docs/clientes/<cliente>/operacao_sistema.md`.

## 7. Integração Anthropic (referência)

- O App oficial do GitHub da Anthropic é um conjunto **único** de permissões — Actions, Checks, Contents,
  Discussions, Issues, Pull requests, Repository hooks e Workflows com leitura/escrita; Members, Metadata e
  Statuses só leitura — **sem aceite parcial** (<https://code.claude.com/docs/en/github-actions>). Só instalar se
  Code Review/auto-fix/`@claude` forem usados, e apenas nos repositórios necessários.
- A integração do claude.ai (Projects/chats) sincroniza só nomes e conteúdo de arquivos de uma branch, sem
  histórico, PRs ou metadados, e não escreve no repositório.
- Nada nas fontes consultadas descreve comportamento específico de sessões Cowork — não afirmar.

## 8. Reverificação

Repetir antes de cada release e no dia da publicação. Somente `GET`; nunca `-X POST/PUT/PATCH/DELETE`, nunca
`gh secret`, nunca `gh workflow run`. Registrar só **nomes** de segredos e **nomes** de escopos do token — nunca
valores. Erros `403`/`404` com mensagem de plano são resultado informativo: transcrever a mensagem literal.

```powershell
gh auth status
gh api user --jq '{login: .login, plan: .plan.name}'
gh api repos/ACAMODESTO/qion --jq '{private: .private, visibility: .visibility, default_branch: .default_branch, delete_branch_on_merge: .delete_branch_on_merge, permissions: .permissions}'
gh api repos/ACAMODESTO/qion/actions/permissions/workflow
gh api repos/ACAMODESTO/qion/actions/secrets --jq '.secrets[].name'
gh api repos/ACAMODESTO/qion/environments
gh api repos/ACAMODESTO/qion/environments/producao/secrets --jq '.secrets[].name'
gh api repos/ACAMODESTO/qion/rulesets
gh api repos/ACAMODESTO/qion/branches/main/protection
gh api repos/qion-open-source/qion-saude --jq '{private: .private, visibility: .visibility, delete_branch_on_merge: .delete_branch_on_merge}'
gh api repos/qion-open-source/qion-saude/rulesets
gh api repos/qion-open-source/qion-saude/actions/secrets --jq '.secrets[].name'
git config --show-origin --get-all credential.helper
git remote -v
```

Classificar: **cenário A** (privado, Free/Pro/Team, sem ruleset/environment/proteção — os itens da seção 6 são
preparação) ou **cenário B** (público, Enterprise ou controles já existentes — os itens da seção 6 passam a
ser aplicáveis e a decisão é de Augusto). Atualizar a seção 4 com a data e o resultado.

## 9. Decisões que ficam com Augusto

| # | Decisão | Dado que a embasa |
|---|---|---|
| D1 | Plano e visibilidade — **decidida em 23/09/2026**: manter privado no Free até a publicação; ruleset, environment e segredos de environment ficam no checklist da §6. **Superada em parte pela D5 (15/11/2026):** o `ACAMODESTO/qion` continua privado depois da publicação, com GitHub Pro; o código sai como cópia limpa em `qion-open-source/qion-saude` | Rulesets e proteção de `main` retornam `403` de plano; environments = 0 (2026-09-21); revisores obrigatórios de environment só existem em repositório público nos planos Free, Pro e Team |
| D2 | Credencial do agente — **decidida em 23/09/2026**: manter a credencial atual até a publicação, sem PAT *fine-grained* agora; revisar com a organização GitHub e o checklist da §6 | `gh`: OAuth com `gist`, `read:org`, `repo` (2026-09-21). `git`: app OAuth do GCM com `gist`, `repo`, `workflow`; nenhum PAT na conta (2026-09-23). Sem ruleset, um PAT com escrita em Contents também empurraria para `main`; os prompts editam workflows |
| D3 | Usuário de deploy no VPS em lugar de `root` — **decidida em 30/11/2026** (item 20.7): usuário `qion-ci` com chave própria (`DEPLOY_CI_SSH_KEY`) e `sudo` restrito; nginx fora dos workflows (§6.1 passo 7) | Workflows entravam como `root@<ip>` com a chave `qion_deploy` |
| D4 | Ruleset × Passo 12 — **decidida em 23/09/2026**: bypass de Augusto com `bypass_mode: "always"`; Passo 12 inalterado (§6.1 passo 3) | `docs/prompt_governanca_versao.md` (Passo 12) faz push direto em `main` e da tag |
| D5 | Proteções sob a cópia limpa — **decidida em 15/11/2026** (item 20.16): deploy só no privado; GitHub Pro na conta `ACAMODESTO` para o ruleset e o environment `producao` restrito a `main` com os segredos (§6.1); o público sem segredo nem environment, com ruleset e recursos de segurança (§6.2) | Environments em repositório privado exigem Pro ou Team; revisor obrigatório só em público ou no Enterprise (§3); a chave de deploy era segredo de repositório até 2026-12-05 e hoje fica só no environment `producao` (§4) |
| D6 | Publicação de cada versão — **decidida em 15/11/2026**: um commit por versão no público, com a mesma tag; o Claude Code prepara e Augusto envia (§6.3; Passo 14 de `docs/prompt_governanca_versao.md`) | `scripts/exportar_publicacao.py` gera a cópia sem histórico e confere os padrões proibidos |
| D7 | Contribuições — **decidida em 15/11/2026**: PR revisado no público e aplicado no privado com `git am` (autoria e `Signed-off-by` preservados); nada é mesclado no público; crédito por `Co-authored-by` e `CHANGELOG.md` (§6.4) | A exportação substitui a árvore inteira do público |
