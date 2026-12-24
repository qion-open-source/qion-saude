# Prompt para Governança de Versão do QiON

## Natureza deste arquivo

Este **não** é um prompt de execução única (não segue o ciclo "gerado → executado → arquivado" dos
demais `docs/prompt_*.md`). É um **procedimento canônico reutilizável**, no mesmo espírito de
`docs/prompt_validacao_conformidade_por_rota.md`: permanece em `docs/` indefinidamente e é invocado
sob demanda a cada ciclo de release, nunca arquivado.

Classificação editorial: Procedimento canônico permanente (função §2.3 de
`docs/protocolo_editorial_documentacao.md`) — isento de arquivamento. Mantém o prefixo `prompt_`
(não migrou para `procedimento_`) por decisão de Augusto em 2026-09-03: a renomeação exigiria
atualizar 32 referências cruzadas em troca de um ganho de clareza que esta nota já supre.

---

## INÍCIO DO PROMPT

Atue como **engenheiro(a) de release** do projeto QiON. Execute o protocolo de governança de versão
abaixo **em ordem estrita**. Não pule etapas obrigatórias. Não prossiga se qualquer passo
obrigatório falhar. Os Passos 13, 14 e 15 são **opcionais** (ver marcação neles) — podem ser pulados sem prejuízo
da correta execução do restante do protocolo.

**Três gates de confirmação obrigatórios:**

- **Gate A — antes do commit (passo 9):** apresente a versão determinada, o diff dos arquivos a
  serem alterados e o rascunho da entrada de CHANGELOG. Aguarde aprovação explícita.
- **Gate B — antes do push (passo 12):** confirme que a tag foi criada e exiba os comandos exatos a
  executar. Aguarde aprovação explícita.
- **Gate C — antes de atualizar qualquer ambiente de produção (passo 13):** apresente, para **cada**
  cliente ativo descoberto dinamicamente (hoje: `app.qion.site`; no futuro: quaisquer clientes
  multicliente provisionados), a avaliação de necessidade (critérios e veredito) e os comandos
  exatos a executar no VPS correspondente. Aguarde aprovação explícita — mesmo que a release
  anterior tenha sido autorizada, ou que outro cliente já tenha sido aprovado nesta mesma execução,
  cada atualização de produção é uma decisão nova.

> Operações irreversíveis ou que afetam sistemas compartilhados (commit, tag, push, atualização de
> qualquer VPS de produção, **exclusão de arquivos**) só são executadas após aprovação explícita em
> cada gate. Além dos três gates acima, o Passo 1 (limpeza do projeto) tem um **mini-gate próprio**
> (Passo 1.4): a lista de arquivos a deletar e a mover para `docs/archive/` é apresentada e aprovada
> **antes** de qualquer exclusão ou movimentação.

---

### Contexto do projeto (leia antes de iniciar)

- **Versão atual:** lida de `version.txt` — **fonte canônica**; nunca assumir de memória
  (na redação deste prompt: `1.31.2`). Não presumir que a tag mais recente em `origin` corresponde
  a `version.txt` — releases anteriores podem ter pulado o Passo 12 (push) ou não ter chegado a
  criar a tag; sempre determinar a versão a partir de `version.txt` e do histórico de commits
  (Passo 2), nunca da última tag isoladamente.
- **Artefatos de versão controlados:** `version.txt`, `README.md` (campo `**Versão:**`),
  `CHANGELOG.md`.
- **`app/main.py`** declara `version="1.4.0"` na instância `FastAPI(...)` (linha 101) — esta é uma
  **divergência cosmética documentada** (a API reporta versão interna, não a versão de release).
  **Não alterar** salvo instrução explícita.
- **Desktop descontinuado (24/09/2026):** não há instalador `.exe` nem build desktop; `setup.iss`,
  `QiON.spec`, `build.ps1`, `launcher.py` e `wizard.py` foram removidos do repositório. Os Passos 4
  e 11 ficam marcados como removidos para preservar a numeração.
- **Conformidade canônica é vinculante:** o hook `.githooks/pre-commit` executa
  `scripts/check_conformance.py` pelo Python do venv (`scripts/python_venv.sh`) e **bloqueia o commit**
  se houver não conformidade em qualquer domínio de `CHECKERS` ou se o venv não existir. Rode o
  verificador **antes** do Gate A.
- **Tags e remote:** tags anotadas no formato `vX.Y.Z`; remote `origin` (hoje o único configurado:
  `https://github.com/ACAMODESTO/qion.git`), branch `main`.
- **Correção de urgência com a `main` à frente da tag instalada:** não fazer o bump na `main`.
  Seguir a **Variante U** (no fim deste prompt): a correção sai de uma branch criada da tag
  instalada nos servidores e vira uma versão PATCH só com ela.
- **Ambiente:** Windows; shell PowerShell. Todos os comandos shell deste prompt são PowerShell. O
  Passo 13 (deploy) não roda mais `ssh`/`rsync` direto contra o VPS a partir desta máquina — desde
  2026-08-30 ele aciona um pipeline de GitHub Actions via `gh` (GitHub CLI: `winget install
  GitHub.cli`, depois `gh auth login`). Verifique `gh --version` e `gh auth status` antes do Passo
  13; se `gh` não estiver instalado/autenticado, é um bloqueio de pré-requisito, não uma falha de
  deploy (mesma categoria de tratamento da seção 13.7). `deploy/enviar-codigo.ps1` continua existindo
  como via manual de emergência (ver 13.7), e para essa via manual `rsync`/`ssh` via MSYS2 ou Git
  Bash ainda são necessários (ver `docs/runbook_deploy_producao_beta.md`, nota da seção 3.2).
- **Limpeza do projeto (Passo 1):** o repositório acumula dois tipos de resíduo tratados no
  Passo 1: (a) **arquivos temporários/obsoletos** não rastreados pelo git (resíduos de build,
  logs, caches — ex.: `build_pyinstaller.log`, `lock_audit.jsonl`, `__pycache__/`,
  `.pytest_cache/`), candidatos a **exclusão**; e (b) **documentação concluída** em `docs/`
  (principalmente `prompt_*.md` já implementados e `relatorio_*.md` supersedidos), candidata a
  **arquivamento** em `docs/archive/` — destino canônico já existente para documentos
  obsoletos/substituídos (ex.: `manual_implantacao_migracao.md`,
  `parecer_tecnico_rotinas_importacao.md`). **Nunca** ficam sujeitos a limpeza: especificações
  (`especificacao_*.md`), padrões canônicos (`padroes_canonicos.md`, `design_system.md`,
  `js_architecture.md`, `template_architecture.md`), runbooks de deploy (`deploy_*.md`,
  `manual_configuracao.md`), manuais ativos, este próprio prompt (`prompt_governanca_versao.md`) e
  qualquer `prompt_*.md` cuja implementação ainda esteja **pendente**.
- **Produção é multicliente:** o cliente **clássico** é `app.qion.site` (VPS Ubuntu na DigitalOcean, ambiente de
  teste permanente; deploy pelo Passo 13.5-A — `docs/runbook_deploy_producao_beta.md`). Os clientes **multicliente**
  têm, cada um, instância dedicada na conta do próprio cliente — na Vultr para cliente novo
  (`docs/contrato_prestacao_servicos.md` §3.4) —, provisionada por `deploy/provisionar_cliente_vultr.py`
  (`deploy/provisionar_cliente.py` na DigitalOcean, suporte técnico mantido) e atualizada por `git fetch`/`git checkout`
  de tag (`docs/runbook_deploy_multicliente_vultr.md`). O Passo 13 **descobre
  dinamicamente**, a cada execução, todos os clientes ativos (clássico + multicliente) — não
  presumir que a lista é a mesma da última vez que este protocolo rodou.
  Em todo cliente, `qion.service` roda `uvicorn app.main:app` diretamente; **não** passa por
  `start.py`.

### Arquivos de referência

```
version.txt                       # fonte canônica de versão — ler antes de qualquer decisão
README.md                         # linha: **Versão:** X.Y.Z
scripts/check_readme_freshness.py # Passo 5.2 — consultivo, sempre exit 0
CHANGELOG.md                      # histórico — ler o formato das últimas 2 entradas antes de adicionar nova; fonte de evidência p/ Passo 1.3
docs/archive/                     # destino canônico de documentação arquivada (Passo 1.3)
app/main.py                       # version="1.4.0" em FastAPI() — divergência cosmética, não alterar
scripts/check_conformance.py      # saída 0 = conforme (também executado pelo pre-commit)
scripts/check_whatsapp_api_freshness.py  # Passo 8.1 — consultivo, sempre exit 0
app/whatsapp/api_client.py        # constante _GRAPH_API_VERSION_VERIFICADA_EM (Passo 8.1)
scripts/check_cloudflare_ips_freshness.py  # Passo 8.2 — consultivo, sempre exit 0
deploy/verificar_firewall_servidores.py  # Passo 8.2 — consultivo; SSH só leitura nos servidores do inventário
deploy/nginx-http.conf, deploy/cloud-init-cliente.yaml.tmpl  # faixas set_real_ip_from (Passo 8.2)
scripts/check_auditoria_estatica_freshness.py  # Passo 8.4 — consultivo, sempre exit 0
docs/archive/relatorio_auditoria_estatica_360*.md  # relatórios já arquivados (Passo 8.4)
scripts/check_changelog_tags_freshness.py  # Passo 8.5 — consultivo, sempre exit 0
scripts/check_cofre_env_freshness.py  # Passo 8.6 — consultivo, sempre exit 0
.githooks/pre-commit              # gate de conformidade no commit
docs/runbook_deploy_producao_beta.md      # runbook do cliente clássico (app.qion.site) — fonte dos comandos do Passo 13.5-A
docs/runbook_deploy_multicliente.md       # runbook de clientes multicliente — fonte dos comandos do Passo 13.5-B
deploy/enviar-codigo.ps1          # script já pronto que executa o rsync do Passo 13.5-A (não duplicar o comando inline)
.github/workflows/deploy-classico.yml     # pipeline CI/CD do Passo 13.5-A — acionado via `gh workflow run`, nunca em push/tag
.github/workflows/deploy-multicliente.yml # pipeline CI/CD do Passo 13.5-B — acionado via `gh workflow run`, nunca em push/tag
deploy/provisionar_cliente.py     # cria clientes multicliente novos — não afeta clientes já ativos
deploy/cloud-init-cliente.yaml.tmpl # template consumido por provisionar_cliente.py — não afeta clientes já ativos
deploy/qion.service                # usado por TODOS os clientes (clássico e multicliente)
deploy/backup.sh                   # usado por TODOS os clientes
deploy/nginx.conf, deploy/setup-vps.sh  # usados SÓ pelo cliente clássico
```

---

## PASSO 1 — Limpeza do projeto

Quatro sub-passos, em ordem: 1.1 (resíduos de build — execução direta, comportamento já
estabelecido), 1.2 e 1.3 (**apenas levantamento** — nada é deletado ou movido ainda) e 1.4
(mini-gate: aprovação e execução).

### 1.1 — Verificar resíduos de builds anteriores

Verificar e remover apenas `dist\` e `build\` se existirem (resíduos de builds do instalador
desktop, descontinuado).

```powershell
# Verificar
$dist  = Test-Path dist
$build = Test-Path build
Write-Host "dist: $dist | build: $build"

# Remover apenas se existirem
if ($dist)  { Remove-Item -Recurse -Force dist  }
if ($build) { Remove-Item -Recurse -Force build }
```

### 1.2 — Levantar arquivos temporários/obsoletos (candidatos a exclusão)

Identificar, na raiz e nos diretórios de trabalho, arquivos **não rastreados e ignorados pelo
git** que sejam resíduo de build, log ou cache:

```powershell
# Fonte da verdade: o que o git ignora (nunca inferir de memória)
git status --ignored --short | Select-String '^!!'

# Confirmar individualmente que cada candidato NÃO é rastreado (saída vazia = não rastreado):
git ls-files <arquivo>
```

Candidatos típicos (confirmar existência a cada execução, não presumir):
`build_pyinstaller.log` e demais `*.log` na raiz, `lock_audit.jsonl`, `__pycache__\`,
`.pytest_cache\`, `.mypy_cache\`, `.ruff_cache\`, `htmlcov\`.

**Exclusões proibidas — nunca listar como candidato:**

- `data\` (banco e uploads reais), `.env` e variações (segredos), `.venv\` (ambiente),
  `.git\`, `.githooks\`, `.claude\`;
- `.machine_id` — ignorado pelo git, mas potencialmente consumido em runtime; não deletar
  salvo instrução explícita do usuário;
- **qualquer arquivo rastreado pelo git** — remoção de arquivo rastreado é mudança de código,
  fora do escopo deste protocolo; se um arquivo rastreado parecer obsoleto, apenas **reportar**
  no Passo 1.4, sem agir.

### 1.3 — Levantar documentação arquivável em `docs/` (candidatos a mover para `docs/archive/`)

Avaliar os arquivos de `docs/` (foco em `prompt_*.md` e `relatorio_*.md`) contra **três
critérios cumulativos** — só é candidato quem atende aos três:

1. **Concluído/supersedido:** a implementação descrita já está entregue (evidência: entrada
   correspondente no `CHANGELOG.md` e/ou código presente no repositório) ou o documento foi
   substituído por versão mais recente. Em dúvida se um prompt foi implementado, **não arquivar**
   — listar como "incerto" no Passo 1.4 para decisão do usuário.
2. **Sem referências bloqueantes:** nenhuma referência **funcional** ao arquivo em documentos
   vigentes ou código. Verificar sempre — há `prompt_*.md` citados por `CLAUDE.md`, `README.md`
   e até por scripts (ex.: `scripts/check_html_conformance.py`):

   ```powershell
   git grep -n -F "<nome-do-arquivo>.md" -- . ':!docs/archive' ':!CHANGELOG.md'
   ```

   A varredura não restringe a extensão: um comentário em arquivo de qualquer tipo rastreado (ex.:
   `.sql`) também é referência. `CHANGELOG.md` fica fora porque é histórico e cita prompts por
   construção: a limpeza nunca o reescreve. Entrada já publicada só muda pela correção de linha do
   Passo 6.1, nunca para trocar o caminho de um prompt arquivado.

   Se a única ocorrência for no próprio arquivo ou em `docs/archive/`, o critério está atendido
   sem ressalva.

   Para cada ocorrência fora do próprio arquivo/`docs/archive/`, classificar a linha encontrada:

   - **Referência funcional** (bloqueia o critério): o texto trata o arquivo como orientação
     vigente a seguir agora (ex.: "use `docs/prompt_X.md` para executar isto"), ou código/script
     que lê o arquivo pelo caminho. Em dúvida se é funcional, tratar como funcional — não
     arquivar.
   - **Citação de rastreabilidade** (não bloqueia — vira correção no Passo 1.5.4): o texto
     registra, no passado, que uma decisão/feature já concluída foi executada por aquele prompt
     (padrão típico: linha de tabela de decisão/status contendo "Implementado"/"Executado" +
     "via `docs/<arquivo>.md`"). Só classificar como citação de rastreabilidade quando o padrão
     for inequívoco; em dúvida, tratar como funcional.

   Se todas as ocorrências forem citação de rastreabilidade, o critério está atendido **com
   correção pendente** — listar no Passo 1.4 os arquivos/linhas exatos a corrigir no Passo 1.5.4.

   Regras por tipo de arquivo citante:

   - **`app/migrations/*.sql`** (migration já aplicada): o SQL é imutável; só linha inteira de
     comentário (`--`) pode mudar, e só com decisão de Augusto registrada (`docs/padroes_canonicos.md`
     §14, regra BR18 de `scripts/check_backend_conformance.py`; `run_migrations` em
     `app/database.py:105` guarda só `version` em `schema_migrations`, sem checksum, então a regra é do
     projeto e quem a confere é a BR18). Um comentário citando o prompt **bloqueia** o arquivamento até
     essa decisão: listar como bloqueado no Passo 1.4, com a proposta de trocar no comentário o caminho
     para `docs/archive/`. Caso real: `app/migrations/062_pagamentos_cobranca_transacoes.sql:3`
     impediu arquivar `docs/prompt_integracao_pagamentos_whatsapp_fase1_mvp_sumup.md`; 028, 057 e 060
     tiveram o comentário trocado por decisão (itens 24.5 e 18.28).
   - **`*.py`, `*.ps1`, `*.yml`, `*.yaml`, `*.html`, `*.js`, `*.css`, `*.iss`, `*.toml`, `*.txt`:** só
     se reescreve caminho dentro de comentário/docstring/string de documentação (regra do Passo
     1.5.4 para `.py`/`.ps1`, estendida); qualquer outra ocorrência é referência funcional.
   - **Ocorrência em arquivo binário ou gerado:** tratar como funcional e listar como incerto no
     Passo 1.4.
3. **Fora das categorias protegidas** (ver "Limpeza do projeto" no Contexto): especificações,
   padrões canônicos, deploy/configuração, manuais ativos, este próprio prompt e prompts
   pendentes **nunca** são arquivados.

### 1.4 — Mini-gate de limpeza: apresentar, aprovar e executar

Antes de deletar ou mover qualquer arquivo, apresentar em uma única mensagem:

1. **Tabela de exclusão** (Passo 1.2): arquivo → motivo → confirmação de "não rastreado".
2. **Tabela de arquivamento** (Passo 1.3): arquivo → evidência de conclusão (versão/entrada do
   CHANGELOG) → resultado da verificação de referências → **citações de rastreabilidade a
   corrigir** (arquivo:linha exatos, vazio quando não houver nenhuma) — o usuário aprova o
   arquivamento já sabendo exatamente quais linhas serão reescritas no Passo 1.5.4.
3. **Lista de incertos** (se houver): arquivos que falharam em algum critério ou geraram dúvida
   — para decisão explícita do usuário, item a item.

> **Aguardar aprovação explícita.** O usuário pode aprovar integralmente, remover itens ou
> decidir os incertos. Executar somente o que foi aprovado:

```powershell
# Exclusões (apenas itens aprovados; irreversível — conferir a lista antes)
Remove-Item -Recurse -Force <arquivo-ou-pasta-aprovado>

# Arquivamento (git mv preserva histórico e já deixa a mudança em staging p/ o commit do Passo 9)
git mv docs\<arquivo>.md docs\archive\<arquivo>.md

# Confirmar o resultado
git status --short -- docs/
```

Se não houver candidatos em 1.2 nem 1.3, registrar "nada a limpar nesta execução" e seguir ao
Passo 2 — não inventar limpeza para justificar o passo.

### 1.5 — Corrigir referências ao caminho de prompts arquivados

Para cada arquivo movido no Passo 1.4 (`git mv docs\<arquivo>.md docs\archive\<arquivo>.md`):

1. **Memória local do Claude Code** (arquivos de memória deste próprio agente, quando existirem
   referências ao caminho antigo `docs/<arquivo>.md`): corrigir para `docs/archive/<arquivo>.md`.
   Só correção de caminho — nunca alterar julgamento sobre se a feature foi implementada.
2. **Memória do Cowork:** fora do alcance desta execução (memória local e independente, em outro
   ambiente). Não tentar editá-la nem editar `OneDrive\Documentação\` (referência manual,
   somente leitura). Em vez disso, **relatar** ao final deste Passo 1 a lista de arquivos
   arquivados nesta rodada (nome antigo → novo caminho), para o usuário repassar ao Cowork quando
   desejar.
3. Se o Passo 1.4 não arquivou nenhum arquivo nesta execução, registrar "nada a corrigir" e seguir
   ao Passo 2 — não inventar correções para justificar o passo.
4. **Reescrever citações de rastreabilidade em outros arquivos rastreados (`docs/*.md` e os demais
   tipos das regras por tipo do critério 2 do Passo 1.3: `*.py`, `*.ps1`, `*.yml`, `*.yaml`,
   `*.html`, `*.js`, `*.css`, `*.iss`, `*.toml`, `*.txt`):** para cada arquivo/linha listado na
   tabela do Passo 1.4 como citação de
   rastreabilidade a corrigir — o critério 2 do Passo 1.3 já varre todos os tipos de arquivo
   rastreados (exceto `docs/archive/` e `CHANGELOG.md`), então a mesma classificação (funcional vs.
   rastreabilidade) vale para qualquer tipo, com as regras por tipo definidas nesse critério —
   substituir literalmente o caminho antigo pelo novo (`docs/<arquivo>.md` →
   `docs/archive/<arquivo>.md`; com barra invertida, `docs\<arquivo>.md` →
   `docs\archive\<arquivo>.md`) — **só o caminho**, nenhuma outra palavra da linha, e só dentro de
   comentário/docstring/string literal quando o arquivo não for `.md` (regras por tipo do
   critério 2) — nunca em código funcional (se o caminho aparecer fora de comentário/string, é por
   definição referência funcional — critério 2 já teria bloqueado o arquivamento; não deveria
   chegar aqui). Inclui
   documentos de categoria protegida (especificações) — a exceção está registrada na guardrail
   "Escopo mínimo". Após editar um `.py`, rodar `.venv\Scripts\python.exe -m py_compile <arquivo>` e, se houver
   arquivo de teste correspondente, rodar esse teste específico (nunca a suíte completa) para
   confirmar que a mudança de comentário não quebrou nada. **Estagiar imediatamente após cada
   reescrita — não adiar para o Passo 9:** rodar `git add <arquivo-citante>` logo em seguida à
   edição, mesmo (e principalmente) quando o arquivo citante é o mesmo arquivo que acabou de ser
   `git mv`ado no Passo 1.4 nesta mesma execução — o rename já está em staging, mas esta edição de
   conteúdo por cima dele é uma mudança separada que **não** fica automaticamente incluída; sem
   este `git add` explícito agora, ela fica de fora do commit final do Passo 9 (bug real,
   recorrente: v1.49.0 exigiu commit avulso `fd7d521`; v1.49.1 deixou
   `docs/archive/prompt_pops_rbac_colaborador_e_indice_paginado_caderno.md` modificado e não
   commitado até este prompt). Ao final, repetir o `git grep` do
   critério 2 do Passo 1.3 (mesmo pathspec, sem restrição de extensão) para o arquivo arquivado:
   deve retornar só o próprio arquivo e `docs/archive/`. Se ainda houver ocorrência fora daí, é sinal de que a classificação inicial
   errou (era referência funcional) — reportar e não desfazer o arquivamento unilateralmente;
   perguntar ao usuário como proceder.

## PASSO 2 — Determinar a versão SemVer

Analisar commits desde a última tag e mudanças em staging/working tree:

```powershell
git tag --list --sort=-version:refname | Select-Object -First 5

# Se houver tag, ver commits desde ela:
$lastTag = git describe --tags --abbrev=0 2>$null
if ($lastTag) {
    git log "$lastTag..HEAD" --oneline
} else {
    git log --oneline
}

git status --short
```

Aplicar SemVer:

| Tipo | Critério |
|------|---------|
| **PATCH** | Apenas correções de bugs; sem novas funcionalidades; sem mudança de schema. |
| **MINOR** | Novas funcionalidades retrocompatíveis: novos endpoints, telas, módulos, migrations aditivas, novas configurações. |
| **MAJOR** | Quebras de contrato, mudanças arquiteturais que exigem migração de dados manual ou reconfiguração de ambiente pelo usuário. |

**Classificação por mudança individual, nunca pela seção do CHANGELOG ou pelo tom predominante da
release:** avaliar cada commit/mudança do intervalo (`git log`, acima) contra a tabela acima,
independentemente de como a mudança será narrada no CHANGELOG (Passo 6). Uma mudança que introduz
endpoint, migration aditiva ou configuração nova dispara MINOR mesmo quando documentada dentro de
uma entrada de `### Corrigido` — nascer da investigação de um bug não torna PATCH uma mudança que,
isoladamente, atende ao critério MINOR.

**Regra do nível mais alto:** o bump da release é sempre o nível mais alto disparado por qualquer
mudança individual do intervalo (MAJOR > MINOR > PATCH) — nunca a média nem o nível da mudança
predominante. Uma release com 5 correções de bug e 1 endpoint novo é MINOR, não PATCH.

**Sinais de alerta a verificar no diff antes de decidir** (qualquer um presente ⇒ no mínimo MINOR):

```powershell
# Rota nova
git diff "$lastTag..HEAD" -- app/routers/ | Select-String '^\+\s*@router\.'
# Configuração nova (env var lida via os.getenv/os.environ)
git diff "$lastTag..HEAD" -- app/settings.py app | Select-String '^\+.*os\.(getenv|environ)'
# Migration nova
git diff "$lastTag..HEAD" --stat -- app/migrations/ | Select-String '\| \d+ \+*$'
# Template novo
git diff "$lastTag..HEAD" --diff-filter=A --stat -- app/templates/
```

> **Precedente documentado:** v1.44.2 (2026-08-05) foi taggeada como PATCH apesar de adicionar a
> rota `GET /documentos/{documento_id}/baixar-icp` e a configuração `QUION_PUBLIC_BASE_URL` — pelos
> critérios acima, deveria ter sido MINOR (v1.45.0). A release já estava publicada (tag + push)
> quando o erro foi identificado e **não foi revertida**. Custa menos perguntar de novo em caso de
> dúvida do que corrigir uma tag/push já públicos — por isso este parágrafo e os "sinais de alerta"
> acima existem; consultá-los é obrigatório antes de propor a versão no passo seguinte.

> **Apresentar a versão proposta e a justificativa antes de continuar para o passo 3.**
> Não prosseguir sem confirmação.

## PASSO 3 — Atualizar `version.txt`

Substituir o conteúdo pelo novo número de versão. Sem espaços ou quebra de linha final, e **sem BOM
UTF-8** — este é o padrão do repositório desde v1.51.0 (as releases v1.51.0 → v1.52.2 gravaram
`version.txt` sem BOM). O padrão deste passo é não escrevê-lo, para manter o diff de cada bump
limpo: só o número de versão muda, nunca a codificação de bytes.

```powershell
[System.IO.File]::WriteAllText((Join-Path $PWD "version.txt"), "X.Y.Z", (New-Object System.Text.UTF8Encoding($false)))
Get-Content "version.txt"   # confirmar resultado
```

`Set-Content -Encoding UTF8` não é usado porque no Windows PowerShell 5.1 sempre emite BOM, e
`-Encoding UTF8NoBOM` só existe a partir do PowerShell 6+/Core — por isso o método .NET
`System.IO.File.WriteAllText` com `UTF8Encoding($false)` explícito.

## PASSO 4 — (removido) Atualizar `setup.iss`

Removido em 24/09/2026 com a descontinuação do desktop: `setup.iss` não existe mais. Seguir do Passo 3
para o Passo 5.

## PASSO 5 — Atualizar `README.md`

Três sub-passos, no mesmo espírito do Passo 1 (execução mecânica → levantamento determinístico →
mini-gate de aprovação antes de editar conteúdo além do campo de versão).

### 5.1 — Atualizar o campo de versão (mecânico, sempre executado)

Atualizar o campo `**Versão:** X.Y.Z (YYYY-MM-DD)` no cabeçalho — **número e data**, ambos no mesmo
campo (achado 2026-08-30: a regex anterior só trocava o número e deixava a data de uma release
anterior; a data acompanha a versão nesse campo desde antes desta correção).

```powershell
$dataHoje = Get-Date -Format "yyyy-MM-dd"
$utf8 = New-Object System.Text.UTF8Encoding($false)
$caminho = Join-Path $PWD "README.md"
$conteudo = [System.IO.File]::ReadAllText($caminho, $utf8)
$conteudo = [regex]::Replace($conteudo, '(?<=\*\*Versão:\*\*\s+)[\d.]+(\s+\(\d{4}-\d{2}-\d{2}\))?', "X.Y.Z ($dataHoje)")
[System.IO.File]::WriteAllText($caminho, $conteudo, $utf8)
# Confirmar (número e data; o diff deve mostrar 1 linha alterada):
Select-String -Path README.md -Pattern "Versão"
git diff --stat -- README.md
```

Não usar `Get-Content README.md -Raw` neste passo: no Windows PowerShell 5.1 ele lê o README (UTF-8 sem
BOM) como ANSI, `Versão` vira `VersÃ£o` e a regex acima deixa de casar em silêncio (reproduzido em
2026-09-21, release v1.53.0). Estado conferido nessa data: `README.md` sem BOM e com finais de linha LF —
preservados por `WriteAllText` com `UTF8Encoding($false)`.

### 5.2 — Verificar frescor estrutural do README (script determinístico)

```powershell
.venv\Scripts\python.exe scripts\check_readme_freshness.py
```

Consultivo, nunca bloqueia a release (sempre retorna 0). Compara sinais **objetivos** entre código
e README — routers de `app/routers/` vs. a tabela `### Routers`, última migration real vs. a faixa
citada em `### Migrations`, contagem de arquivos CSS, contagem de módulos de `app/whatsapp/` e
contradição literal "Sem CI/CD" vs. a existência de `.github/workflows/*.yml`. **Não** avalia drift
semântico (um módulo novo sem parágrafo dedicado, uma mudança de RBAC não refletida em prosa) — só
o que tem fonte de verdade mecânica no código; esse tipo de divergência continua a cargo do Passo
5.3, item 3, abaixo. Achado que motivou este script (revisão manual, 2026-09-02): o README.md
estava desatualizado desde ao menos a v1.31.0 (módulo Financeiro nunca documentado, seguido de
POPs na v1.35.0) e continha uma contradição direta com a própria v1.52.1 ("Sem CI/CD" com os
workflows já implementados) — nenhum dos dois exigia julgamento, ambos eram sinais mecânicos que
sobreviveram a mais de dez releases sem detecção.

### 5.3 — Se houver AVISO no Passo 5.2: mini-gate de atualização de conteúdo

Se o Passo 5.2 não apontou nenhuma divergência, registrar "README sem divergências estruturais
detectadas" e seguir ao Passo 6 — não inventar edição para justificar o passo.

Se houver divergência(s), apresentar em uma única mensagem, **antes de editar qualquer coisa além
do campo de versão**:

1. **Tabela de achados** do Passo 5.2 (sinal → valor no README → valor real no código).
2. **Edição mínima proposta** para cada achado — só a linha/célula/tabela afetada (ex.: adicionar
   uma linha à tabela de routers, estender a faixa de migrations, corrigir uma contagem) — nunca
   reescrita geral da seção.
3. Separadamente, **para cada bullet do CHANGELOG desta release já rascunhado no Passo 6** (se o
   Passo 6 já tiver sido executado nesta execução; senão, revisitar este item ao final do Passo 6)
   que descreva um módulo, rota, tabela ou configuração nova: confirmar se a seção correspondente
   do README já reflete a mudança, e propor a frase mínima equivalente quando não refletir. Este
   item cobre o drift **semântico** que o Passo 5.2 não alcança — é avaliação de conteúdo, não
   script, e é a única parte deste passo que depende de julgamento.

> **Aguardar aprovação explícita.** O usuário pode aprovar integralmente, remover itens ou recusar
> qualquer edição de conteúdo. Editar **somente** o que foi aprovado — o guardrail de "escopo
> mínimo" deste protocolo (ver "Guardrails") continua valendo: nenhuma reformatação ou reescrita de
> seção não relacionada aos achados.

## PASSO 6 — Atualizar `CHANGELOG.md`

Ler as **últimas 2 entradas** do `CHANGELOG.md` para verificar o formato exato antes de adicionar.
Inserir nova entrada no **topo** (abaixo do cabeçalho introdutório, acima da entrada anterior).
Formato observado no arquivo (manter travessão `—` no título e o padrão de bullet
`- **Módulo — recurso**: descrição`):

```markdown
## [X.Y.Z] — YYYY-MM-DD

### Adicionado

- **<Módulo — recurso>**: <mudança observável pelo usuário ou que afeta integração/deploy>

### Corrigido

- **<Módulo — recurso>**: <bug corrigido com impacto observável>

### Alterado

- **<Módulo — recurso>**: <mudança de comportamento existente>

### Removido

- **<Módulo — recurso>**: <funcionalidade ou endpoint removido>
```

> **Regras:**
> - Listar apenas mudanças observáveis pelo usuário ou que afetam integração e deploy.
> - Não listar refatorações internas, normalizações de dados sem impacto de contrato, ou ajustes
>   de conformidade canônica sem impacto externo.
> - Omitir seções (`### Adicionado` etc.) que não tiverem entradas nesta release.
> - Usar a data de hoje no formato `YYYY-MM-DD`.

### 6.1 — Linha errada em entrada já publicada

Vale quando uma linha de uma entrada de versão já publicada (com tag) descreve errado o que aquela
versão entregou, conferido no código ou na especificação daquela tag. A entrada não é reescrita: o
cabeçalho `## [X.Y.Z] — YYYY-MM-DD`, a tag e as demais linhas ficam como estão.

1. **Corrigir a linha na própria entrada**, no mesmo lugar, mudando só o texto errado. Nunca
   acrescentar mudança que a versão não entregou nem tirar mudança que ela entregou. A correção
   chega à `main` entre duas releases, num prompt próprio de um item do backlog (precedentes:
   `c07f1388`, `8bd6ca7a`, `3c58fde6`), ou nesta execução, só com aprovação no Gate A.
2. **Registrar a correção na entrada nova**, em `### Corrigido`, com uma linha por entrada
   corrigida, no formato `- **Changelog — entrada X.Y.Z**: <o que foi corrigido, numa frase>.`
   Modelo: entrada `[1.69.1]`, linha "Changelog — entrada 1.69.0".
3. **Como achar as correções desta release:** antes de escrever a entrada nova, rodar
   `git log --format="%h %s" <tag anterior>..HEAD -- CHANGELOG.md` e abrir cada commit listado
   (`git show <hash> -- CHANGELOG.md`). Toda linha alterada numa entrada que já tinha tag pede a
   linha do item 2. Ajuste só de forma (linha em branco, espaço), sem mudar o texto, não pede
   linha (precedente: `c07f1388`).

## PASSO 7 — Executar testes de regressão

```powershell
.venv\Scripts\pytest tests\ -n auto -q --tb=short
```

**Não prosseguir se houver qualquer falha.** Identificar e corrigir a causa antes de continuar.
Registrar o resultado (ex.: `142 passed in 6.3s`) para incluir no Gate A.
Se uma falha aparecer só em paralelo, reexecute o teste com `-p no:xdist` e trate como defeito de isolamento (T6 do `CLAUDE.md`); não libere a release com retry.

## PASSO 8 — Verificar conformidade canônica

```powershell
.venv\Scripts\python.exe scripts\check_conformance.py
```

Usar sempre o Python do `.venv` neste passo e nos 8.x: o Python global não tem `httpx`
(`check_whatsapp_api_freshness.py`).

**Saída deve ser 0.** O hook `.githooks/pre-commit` executa esta mesma verificação e bloqueará o
commit em caso de violação — resolver **antes** do Gate A, nunca contornar o hook (`--no-verify`
é proibido).

## PASSO 8.1 — Verificar frescor da versão da Graph API do WhatsApp

```powershell
.venv\Scripts\python.exe scripts\check_whatsapp_api_freshness.py
```

Consultivo, nunca bloqueia a release (sempre retorna 0). Se o resultado for **AVISO**, registrar
isso no Gate A (Passo 9) e avaliar, junto ao usuário, se vale reconfirmar a versão da Graph API
nesta mesma release ou tratar como item separado — não é obrigatório resolver antes de prosseguir,
apenas visível.

## PASSO 8.2 — Verificar frescor da lista de IPs da Cloudflare

```powershell
.venv\Scripts\python.exe scripts\check_cloudflare_ips_freshness.py
```

Consultivo, nunca bloqueia a release (sempre retorna 0; faz um diff ao vivo contra
`cloudflare.com/ips-v4`/`ips-v6`, sem gravar nenhum estado local). Se o resultado for **AVISO**,
registrar isso no Gate A (Passo 9) e, se houver divergência real, gerar um novo prompt de
correção seguindo o modelo de `docs/prompt_nginx_realip_hsts_cloudflare.md` — não é obrigatório
resolver antes de prosseguir, apenas visível. Se a rede estiver indisponível na execução, o
aviso é só informativo; repetir depois.

Em seguida, conferir se cada servidor aplica essa lista e serve o certificado do inventário, por SSH, só leitura:

```powershell
.venv\Scripts\python.exe deploy\verificar_firewall_servidores.py
```

Lê os servidores de `inventario/certificados.json` do `qion-operacao`, resolve o IP pela API do provedor com a
credencial da conta no cofre e entra como `root` com `~/.ssh/qion_deploy` (`--ssh-key` troca). Saída 0 = OK,
1 = ALERTA, 2 = CRITICO. Também consultivo: registrar o resultado no Gate A. Faixa faltando, `ufw` inativo ou entrada
liberada: rodar de novo `deploy/configurar-firewall-cliente.sh` no servidor (`docs/runbook_deploy_producao_beta.md`,
"Referência: comandos de operação diária"). Serial servido diferente do inventário: rotação incompleta
(`docs/runbook_deploy_multicliente.md` §1.5). IP não resolvido ou SSH que falha: nada foi conferido naquele
servidor; corrigir o cofre da conta ou a chave e repetir. Detalhes em `docs/runbook_monitoramento.md` §7.

## PASSO 8.3 — Verificar frescor e veracidade de pendências da memória do Claude Code

```powershell
.venv\Scripts\python.exe scripts\check_claude_memory_freshness.py
.venv\Scripts\python.exe scripts\check_claude_memory_pendencias.py
```

Ambos consultivos, nunca bloqueiam a release (sempre retornam 0). O primeiro sinaliza arquivos além
do limiar de idade; o segundo sinaliza alegações de pendência (commit já mesclado, PR já fechada,
arquivo citado que não existe mais) que já divergem do repositório real, independente da idade do
arquivo. Se qualquer um sinalizar candidatos, executar a metodologia de
`docs/protocolo_revisao_memoria_claude_code.md` (antes ou depois desta release — decisão do usuário)
e atualizar `docs/relatorio_revisao_memoria_claude_code.md`. Registrar o resultado dos dois no Gate A
(Passo 9) — não é obrigatório resolver antes de prosseguir, apenas visível.

## PASSO 8.4 — Verificar frescor da auditoria estática 360°

```powershell
.venv\Scripts\python.exe scripts\check_auditoria_estatica_freshness.py
```

Consultivo, nunca bloqueia a release (sempre retorna 0; compara a data do relatório mais recente
em `docs/archive/relatorio_auditoria_estatica_360*.md` contra um limiar trimestral). Existem dois
gatilhos para uma nova rodada da auditoria 360°, e só este é automatizado:

1. **Sob demanda explícita** — o usuário solicita a auditoria para uma versão específica que
   decidiu testar a fundo (ex.: candidata a virar a base de um cliente real). Este script não
   participa dessa decisão — é sempre iniciativa do usuário, a qualquer momento.
2. **Recorrente, por tempo decorrido** — o que este passo sinaliza. Se o resultado for **AVISO**,
   registrar isso no Gate A (Passo 9) e avaliar, junto ao usuário, se vale solicitar uma nova
   rodada da auditoria 360° (prompt sempre gerado do zero, nunca reaproveitado de uma execução
   anterior — ver `docs/archive/prompt_auditoria_estatica_360.md` como exemplo do formato, não
   como ponto de partida a editar). Não é obrigatório agir antes de prosseguir com a release,
   apenas visível.

## PASSO 8.5 — Verificar cobertura do CHANGELOG.md contra as tags

```powershell
.venv\Scripts\python.exe scripts\check_changelog_tags_freshness.py
```

Consultivo, nunca bloqueia a release (sempre retorna 0; compara as tags locais `vX.Y.Z` contra os
cabeçalhos `## [X.Y.Z]` de `CHANGELOG.md`). Se o resultado for **AVISO**, registrar isso no Gate A
(Passo 9) e avaliar, junto ao usuário, se vale reconstruir a(s) entrada(s) retroativamente a
partir do `git log`/diff da tag em questão, ou registrar a lacuna como aceita — não é obrigatório
resolver antes de prosseguir com a release atual, apenas visível.

## PASSO 8.6 — Verificar frescor do cofre de segredos de desenvolvimento

```powershell
.venv\Scripts\python.exe scripts\check_cofre_env_freshness.py --valores
```

Consultivo, nunca bloqueia a release (sempre retorna 0; compara o `.env` local com o `.env.dev.enc` por
nome e, com a chave age desta máquina, por valor, decifrando só em memória e imprimindo só nomes). Se
o resultado for **AVISO**, registrar isso no Gate A (Passo 9) e sincronizar o cofre pela seção
"Sincronizar o cofre com o .env local" de `docs/runbook_gestao_segredos.md` num commit à parte, fora do
commit de release — não é obrigatório resolver antes de prosseguir, apenas visível.

## PASSO 9 — Gate A: revisar e confirmar o commit

Antes de criar o commit, apresentar:

1. **Versão determinada** e justificativa SemVer.
2. **Diff dos 3 arquivos de versão** (`version.txt`, `README.md`, `CHANGELOG.md`).
3. **Resultado dos testes** (passo 7) e da conformidade (passo 8).
4. **Resultado da checagem de frescor estrutural do README.md** (Passo 5.2) e, se houve AVISO,
   resumo do mini-gate do Passo 5.3 (achados aprovados/recusados e revisão cruzada com o
   CHANGELOG desta release).
5. **Resultado da checagem de frescor da Graph API do WhatsApp** (Passo 8.1).
6. **Resultado da checagem de frescor da lista de IPs Cloudflare e do detector de firewall e certificado nos servidores** (Passo 8.2).
7. **Resultado da checagem de frescor e de veracidade de pendências da memória do Claude Code**
   (Passo 8.3, os dois scripts).
8. **Resultado da checagem de frescor da auditoria estática 360°** (Passo 8.4).
9. **Resultado da checagem de cobertura do CHANGELOG.md contra as tags** (Passo 8.5).
10. **Lista de arquivos de código alterados nesta release** (além dos 3 de versão).
11. **Resumo da limpeza** (Passo 1): arquivos deletados e arquivos movidos para `docs/archive/`
   (os `git mv` do Passo 1.4 já estão em staging e entram neste commit). Se não houve limpeza,
   registrar explicitamente.
12. **Resultado da verificação de staging pós-Passo 1.5.4** (comando abaixo): confirmar que
   nenhuma linha `M ` (modificado, fora de staging) aparece em `docs/` — qualquer uma indica uma
   reescrita de citação do Passo 1.5.4 ainda não adicionada ao staging, mesmo em arquivo já
   `git mv`ado nesta execução (o rename staged não cobre edição de conteúdo feita por cima dele).
13. **Resultado da checagem de frescor do cofre de segredos de desenvolvimento** (Passo 8.6).

> **Aguardar aprovação explícita antes de executar os comandos abaixo.**

```powershell
# Verificação de staging do Passo 1.5.4 — rodar ANTES do staging final. Qualquer linha "M " aqui
# (modificado, não staged) é uma reescrita de citação ainda não adicionada — inclusive quando o
# mesmo arquivo já aparece como "R " (rename) em outra linha, staged pelo Passo 1.4: o rename não
# cobre a edição de conteúdo feita por cima dele.
git status --short -- docs/
# Para cada linha "M " encontrada: git add <arquivo> antes de prosseguir.

# Staging seletivo — NUNCA usar git add . ou git add -A
git add version.txt README.md CHANGELOG.md
# Adicionar apenas os arquivos de código alterados nesta release:
git add <arquivos específicos identificados no Gate A>
# (Os renames do Passo 1.4 já estão em staging via git mv — não requerem git add; qualquer edição
# de conteúdo do Passo 1.5.4 já deve ter sido staged pela verificação acima)

# Confirmar o que está em staging:
git diff --cached --stat

git commit -m 'chore(release): bump para vX.Y.Z' -m 'Assisted-by: Claude Code:<modelo em uso>'

# Confirmar (o trailer deve aparecer na saída de interpret-trailers):
git log --oneline -3
git log -1 --format=%B | git interpret-trailers --parse
```

> No trailer `Assisted-by`, identificar a ferramenta e o modelo em uso (ex.: `Claude Code:claude-sonnet-5`).
> A ferramenta de IA nunca entra como `Co-Authored-By` (política de IA em `CONTRIBUTING.md`).
>
> Mensagem sempre em aspas simples, numa única linha por `-m` — nunca here-string (`@" ... "@`) nem
> heredoc: `C:\Dev\CLAUDE.md` (seção "Bloqueio pelo classificador de auto mode") registra que essa forma
> dispara recusa do classificador (diagnóstico de 2026-09-04, commit `d9d4964`). O segundo `-m`
> vira um parágrafo próprio, e é assim que o Git reconhece o trailer (testado em branch descartável
> em 2026-09-21).

## PASSO 10 — Criar a tag de release

A tag identifica precisamente o código-fonte desta release. É o que os clientes multicliente vão
consumir via `git fetch`/`git checkout` (Passo 13.5-B) — por isso é criada logo após o commit. O
commit já passou por testes e conformidade (passos 7-8) antes do Gate A; isso é suficiente para
justificar a tag.

```powershell
git tag -a "vX.Y.Z" -m "vX.Y.Z"
git tag --list --sort=-version:refname | Select-Object -First 3
```

### 10.1 — Conferir o snapshot público antes do push

O commit da release sempre altera arquivo público (`version.txt`, `README.md`, `CHANGELOG.md`). Pela regra do
`CLAUDE.md` ("Documentos públicos não citam cliente"), rode o verificador depois da tag e antes do push; ele
confere o `HEAD` e leva cerca de 40 s no Windows:

```powershell
.venv\Scripts\python.exe scripts\exportar_publicacao.py --verificar
```

Saída **0**: siga para o Gate B. Qualquer outra saída: pare e reporte só o arquivo e o número da regra, nunca o
texto do padrão; nada é enviado até Augusto decidir a correção. Achado de citação
(`ACHADO <arquivo>:<linha> cita <documento>`) não traz padrão: reporte como está. Sem o `qion-operacao` ao lado deste repositório
(ou em `QION_OPERACAO_DIR`), registre no Gate B que a conferência não rodou.

## PASSO 11 — (removido) Executar `build.ps1`

Removido em 24/09/2026 com a descontinuação do desktop. Seguir do Passo 10 para o Passo 12.

## PASSO 12 — Gate B: confirmar e executar o push

Apresentar:

1. Confirmação de que a tag `vX.Y.Z` foi criada (Passo 10).
2. A saída do `--verificar` (Passo 10.1), ou o registro de que ele não rodou.
3. Os comandos exatos a executar.

> **Aguardar aprovação explícita antes de executar o push.**

```powershell
git push origin main
git push origin "vX.Y.Z"
```

> **Distribuição de código-fonte para clientes multicliente:** desde a PR #31 (item 19.9), cada
> cliente provisionado por `deploy/provisionar_cliente.py` ou `deploy/provisionar_cliente_vultr.py`
> clona `git@github.com:ACAMODESTO/qion.git` (configurável por `QION_REPO_GIT`) na tag da release,
> com uma deploy key somente-leitura por instância (`deploy/deploy_key_github.py`), e mantém `.git`
> em `/opt/qion`. As atualizações seguem por `git fetch`/`git checkout` da tag (Passo 13.5-B),
> então o push para `origin` feito acima já é o que esses clientes consomem — não há remote
> adicional.

## PASSO 13 — Executar Deploy em Produção Multicliente — **opcional**

**Este passo pode ser pulado sem prejuízo da correta execução do restante do protocolo.** Pergunte
ao usuário se deseja avaliar/atualizar os ambientes de produção nesta execução; se a resposta for
não, encerrar o protocolo aqui — os Passos 1-12 já deixaram a release commitada, tageada e
publicada.

Nem toda release exige atualizar produção, e "produção" pode significar **um ou vários clientes**.
Avalie **antes de perguntar** — não pergunte "quer atualizar produção?" genericamente; apresente o
veredito já formado por cliente (Gate C existe para autorizar a *execução*, não para terceirizar a
*avaliação*).

### 13.1 — Descobrir os clientes ativos

Não presumir que a lista de clientes é a mesma da última execução deste protocolo — descobrir
dinamicamente a cada vez. Cada cliente tem a própria conta no provedor (item 19.16;
`docs/runbook_gestao_segredos.md` § Cofre de operação), então a descoberta é **por conta**, num
único comando que cobre os dois provedores:

```powershell
python deploy/listar_clientes_provedores.py
```

O script lê cada conta do cofre de operação (`deploy/contas_provedor.listar_contas()`) e lista as
instâncias de cliente de cada uma (uma linha por instância: conta, provedor, tipo, nome, id, IP,
status). O cliente clássico `app.qion.site` também precisa de conta no cofre
(`contas/.env.qion.enc`, `PROVEDOR=digitalocean`) para aparecer nesta listagem.

Classificação (já aplicada pelo script):

- `qion-app` → cliente **Clássico** (`app.qion.site`, único hoje; deploy via `rsync`,
  `docs/runbook_deploy_producao_beta.md`).
- Nome terminado em `-qion` → cliente **Multicliente**, DigitalOcean ou Vultr conforme o provedor
  registrado na linha (deploy via `git`, `docs/runbook_deploy_multicliente.md`/
  `docs/runbook_deploy_multicliente_vultr.md`).
- Qualquer outro nome (inclusive `*-prova`, da prova automatizada de
  `deploy/prova_provisionamento_vultr.py`): ignorado pelo próprio script, não aparece na listagem.

> **Falha de qualquer conta = parar e reportar** (saída diferente de 0) — nunca presumir que "não há
> clientes" numa conta que falhou. O script já lista as contas que funcionaram antes de sair `1`;
> revisar a mensagem de erro (nome da conta, nunca valor de credencial) antes de prosseguir.
> Registrar o **provedor** de cada cliente descoberto, para a tabela do Gate C (13.4).

### 13.2 — Levantar tipo e versão implantada de cada cliente

```bash
ssh -i "$env:USERPROFILE\.ssh\qion_deploy" root@<ip> \
  "test -d /opt/qion/.git && echo TIPO=multicliente || echo TIPO=classico; cat /opt/qion/version.txt"
```

(`.git` só existe nos clientes multicliente, que são `git clone`ados pelo `cloud-init`; o cliente
clássico recebe o código via `rsync`, que exclui `.git` — `deploy/enviar-codigo.ps1`.)

O acesso é idêntico nos dois provedores (mesmo `root@<ip>` e mesma chave `qion_deploy`): registrar,
junto ao tipo e à versão implantada, o provedor de cada cliente (o da listagem que o descobriu, 13.1).

### 13.3 — Avaliar necessidade de atualização por cliente

Para cada cliente, comparar a versão implantada (Passo 13.2) com a versão desta release
(`git diff v<versão_implantada>..v<versão_desta_release>` — ou `..HEAD` se a tag antiga não
existir no repositório local) e classificar as mudanças pela tabela:

| Alteração em | Afeta qual cliente | Ação |
|---|---|---|
| `app/**` (routers, services, repositories, templates, static) | Todos | Sincronizar código |
| `scripts/**` usados no servidor (`icp_bundle.py`, `icp_schedule.py`, `implantacao.py`, etc.) | Todos | Sincronizar código |
| `requirements.txt` | Todos | Sincronizar **+** reinstalar dependências na venv do cliente |
| `app/migrations/*.sql` (nova migration) | Todos | Sincronizar; migration roda automaticamente no próximo start — confirmar após restart |
| `deploy/backup.sh` | Todos | Sincronizar (efetiva no próximo cron; sem restart necessário) |
| `deploy/qion.service` | Todos | Sincronizar **+** `cp` para `/etc/systemd/system/qion.service` **+** `systemctl daemon-reload` |
| `deploy/nginx-http.conf` | Todos | Sincronizar; os workflows (sem root, `docs/runbook_usuario_deploy.md`) só comparam com `/etc/nginx/conf.d/qion.conf` e terminam em erro se mudou: aí, como root, `bash /opt/qion/deploy/atualizar-nginx-conf.sh` em cada servidor (só recarrega se o `nginx -t` passar; se falhar, volta a cópia anterior) |
| `deploy/nginx.conf`, `deploy/setup-vps.sh` | Só Clássico | Clientes multicliente não usam estes arquivos — o nginx de cada um é gerado inline por `cloud-init-cliente.yaml.tmpl` na criação e não é re-executado em updates de rotina; avaliar caso a caso no Clássico (`nginx -t` + `systemctl reload nginx`) |
| `deploy/cloud-init-cliente.yaml.tmpl`, `deploy/provisionar_cliente.py` | Nenhum cliente já ativo | Afeta só o **provisionamento de clientes novos** — nenhuma ação nos já ativos, salvo o caso da linha seguinte |
| `deploy/cloud-init-cliente.yaml.tmpl` no nginx que ele gera (bloco `server`: `location`, cabeçalhos) | Multicliente já ativos | O cloud-init não roda de novo nos servidores que já existem: passo manual, como root, em cada um, pelo procedimento que a PR da mudança deixou num runbook (precedente: §9.1 de `docs/runbook_monitoramento.md`, v1.81.2). Sem procedimento escrito, pare e reporte no Gate C (13.4) antes de tocar em servidor |
| `version.txt`, `README.md`, `CHANGELOG.md`, `docs/**` | Nenhum | Metadado de release/documentação |

Veredito possível por cliente: **"Requer atualização"**, **"Não requer atualização"** ou **"Requer
atualização + passo manual adicional"** (quando há mudança com ação manual: na categoria "Só Clássico",
ex.: nginx/systemd, ou no nginx gerado pelo cloud-init, nos multicliente já ativos).

### 13.4 — Gate C: apresentar avaliação consolidada e aguardar autorização

Antes de tocar em qualquer servidor, apresentar uma tabela cobrindo **todos** os clientes
descobertos no Passo 13.1, com: nome da droplet/instância, IP, provedor (DigitalOcean/Vultr),
tipo (Clássico/Multicliente), versão
atualmente implantada, veredito e justificativa em uma frase. Em seguida, os comandos exatos a
executar por cliente com veredito "Requer atualização" (Passo 13.5).

> **Aguardar aprovação explícita antes de executar qualquer comando em qualquer servidor.** Uma
> autorização anterior — de uma release passada, ou de outro cliente aprovado nesta mesma execução
> — não vale para o próximo; pedir de novo, mesmo que o padrão pareça óbvio. Clientes com veredito
> "Não requer atualização" não são tocados.

### 13.5 — Procedimento de atualização (somente após Gate C aprovado, por cliente)

**13.5-A — Cliente Clássico (`app.qion.site`, deploy via pipeline CI/CD `deploy-classico.yml`):**

```powershell
# Aciona o workflow (não executa nada localmente — todo o rsync/ssh roda no runner do GitHub)
gh workflow run deploy-classico.yml --repo ACAMODESTO/qion --ref main `
  -f ip=<ip> -f versao=vX.Y.Z -f requirements_changed=true|false -f purge_cache=true

# Acompanha a execução até o fim e traz o log completo
gh run watch --repo ACAMODESTO/qion --exit-status
```

> `--ref main` acima escolhe de qual branch o GitHub lê a *definição* do workflow (normalmente
> `main`, onde este prompt commitou os `.yml`) — não confundir com `-f versao=vX.Y.Z`, que é o
> parâmetro que diz ao workflow qual tag efetivamente colocar no cliente (`actions/checkout` +
> rsync). São dois parâmetros independentes.
>
> `gh workflow run` não imprime o ID da execução recém-criada de forma direta; se `gh run watch`
> pegar a execução errada (corrida rara, dois disparos quase simultâneos), use `gh run list
> --workflow=deploy-classico.yml --limit 1` para confirmar o ID antes de `gh run watch <id>`.
>
> Reportar o log completo de `gh run watch` da mesma forma que hoje se reporta a saída do
> `ssh`/`rsync` direto — nada muda na exigência de transparência do resultado.

**13.5-B — Cliente Multicliente (deploy via pipeline CI/CD `deploy-multicliente.yml`, `git`
internamente — ver `docs/runbook_deploy_multicliente.md` Fase 5):**

```powershell
gh workflow run deploy-multicliente.yml --repo ACAMODESTO/qion --ref main `
  -f ip=<ip-do-cliente> -f versao=vX.Y.Z -f requirements_changed=true|false

gh run watch --repo ACAMODESTO/qion --exit-status
```

> Vale para clientes multicliente de **qualquer provedor** (DigitalOcean ou Vultr): o workflow só
> depende de IP, do secret `DEPLOY_CI_SSH_KEY` (usuário `qion-ci`, `docs/runbook_usuario_deploy.md`), de `/opt/qion` e de `systemctl`,
> sem nada específico do provedor. `deploy/atualizar_clientes_vultr.py` (rolling update por `ssh`
> direto a partir da máquina local) não é o caminho deste protocolo — cai no bloqueio descrito em 13.7.
>
> Mesma distinção do 13.5-A: `--ref main` escolhe a definição do workflow, `-f versao=vX.Y.Z` é a
> tag a implantar no cliente. `requirements_changed=false` faz o workflow pular o `pip install`
> automaticamente — não precisa mais omitir manualmente uma linha do comando como antes.
> Repetir por cada cliente com veredito "Requer atualização" — a falha em um cliente não bloqueia a
> avaliação/atualização dos demais, mas interrompe o procedimento **daquele**
> cliente até a causa ser corrigida (ver "Recuperação em caso de falha").

Se a categoria "Requer atualização + passo manual adicional" estiver envolvida (nginx/systemd no
Clássico), tratar como caso à parte: apresentar o comando adicional específico no Gate C antes de
executar — não assumir que o procedimento padrão acima é suficiente.

**Não prosseguir com o próximo cliente se a verificação do cliente atual falhar.** Reportar o erro
completo e não tentar contornar (ex.: reiniciar o serviço mesmo com `nginx -t` falhando).

### 13.6 — Validação operacional de performance pós-atualização (opcional, por cliente)

Após atualizar um cliente com sucesso (Passo 13.5), perguntar ao usuário se deseja rodar os itens
**não destrutivos** do runbook `docs/runbook_validacao_operacional_performance.md` (latência real,
duração de PDF/ICP, gzip origin→edge, cache HIT — itens 1, 2, 3 e 5 da tabela §1 do runbook)
contra esse cliente — consultivo, nunca obrigatório, nunca bloqueia o Gate C dos demais clientes.
Os itens destrutivos/de carga do mesmo runbook (restore,
k6) **não** são oferecidos aqui — só fazem sentido em janela de manutenção agendada (cliente já
ativo) ou pré-lançamento (cliente novo), fora do fluxo de atualização de rotina. Se executado,
registrar o resultado na §8 do runbook (histórico de execuções).

---

### 13.7 — Se o Claude Code recusar rodar SSH/rsync por falta de permissão

O Passo 13.5 é o único trecho deste protocolo que sai do sandbox padrão do Claude Code — precisa de
permissão de ferramenta para `Bash(ssh ...)`/`Bash(rsync ...)` contra o VPS de produção. Isso é
**diferente** do Gate C (13.4): Gate C é autorização (decidir se aquele cliente deve ser atualizado
agora); a permissão de ferramenta é uma pré-condição técnica para o Claude Code sequer tentar o
comando em modo automático.

Sem as regras `permissions.allow` necessárias em `.claude/settings.local.json` — para
`Bash(ssh ... root@<vps>*)` / `Bash(rsync *<vps>*)` (Passo 13.2, verificação de versão implantada)
**e** para `Bash(gh workflow run deploy-classico.yml:*)` / `Bash(gh workflow run
deploy-multicliente.yml:*)` / `Bash(gh run watch:*)` / `Bash(gh run view:*)` / `Bash(gh run
list:*)` (Passo 13.5, pipeline CI/CD) —, o classificador de modo automático do Claude Code **pode**
recusar o comando. A decisão é dele, caso a caso, e não dá para prever: na v1.52.2 (03/09/2026) o
`gh workflow run` foi recusado; na v1.82.0 (12/12/2026) o `ssh` do Passo 13.2 nos 4 servidores da
Vultr rodou como root sem regra. Se recusar, o Claude Code **não escreve essas regras sozinho** —
mesmo dentro de uma execução já aprovada no Gate C —, porque uma regra permanente de acesso a
produção (direto ou via pipeline) criada pelo próprio agente é tratada como autoescalonamento de
privilégio. É um limite do produto Claude Code, não deste protocolo, e não deve ser contornado.

> **Recomendação preventiva:** verificar se `.claude/settings.local.json` já contém todas as regras
> acima **antes de iniciar o Passo 13** (não só ao chegar no 13.5). Confirmar isso com antecedência
> evita descobrir o bloqueio no meio da execução e reduz idas e vindas com o usuário — mas a decisão
> de criar as regras que faltarem continua sendo do usuário (ver "Saída imediata por release"
> abaixo), nunca do Claude Code.

Quando isso ocorrer: **parar e reportar** (não é falha de deploy — é bloqueio de pré-condição,
diferente das falhas cobertas em "Recuperação em caso de falha" abaixo). A decisão é do usuário
(Augusto), não do Claude Code:

- **Pipeline implementado (2026-08-30 → 2026-08-30):** o Passo 13.5 aciona
  `.github/workflows/deploy-classico.yml`/`deploy-multicliente.yml` via `gh workflow run` (ver
  13.5-A/13.5-B) — a chave SSH e os tokens de Cloudflare vivem como secrets do environment `producao`,
  restrito à `main` (`DEPLOY_CI_SSH_KEY`, `CF_API_TOKEN`, `CF_ZONE_ID`; item 20.18), nunca expostos ao
  ambiente local do Claude Code.
  **Confirmado em produção real (execução da release v1.52.2, 2026-09-03):** o classificador de
  modo automático bloqueia também `gh workflow run`/`gh run watch` pelo mesmo princípio desta
  seção — não é uma chamada mais "segura" só por não ser SSH direto a produção. Tratar exatamente
  como o bloqueio de SSH/rsync: não insistir, reportar e usar uma das saídas abaixo.
- **Saída imediata por release (enquanto faltar a permissão de ferramenta):** o usuário cria
  `.claude/settings.local.json` fora do fluxo desta execução — decisão deliberada, não reativa —
  com as regras necessárias e autoriza retomar em 13.5; ou executa pessoalmente os comandos do
  Passo 13.5 e devolve a saída ao Claude Code para registrar o fecho e o checklist de aceite; ou
  encerra o protocolo sem o Passo 13 (a release já está publicada pelos Passos 1-12).

## PASSO 14 — Publicar a versão no repositório público — **opcional**

**Este passo pode ser pulado** (a release já está publicada no repositório privado pelos Passos 1-12). Vale a
partir da primeira publicação (até 02/01/2027, item 20.12 do backlog) e segue a decisão D6 de
`docs/protocolo_governanca_github.md` (§6.3): uma versão do privado = um commit no público
`qion-open-source/qion-saude`, com a mesma tag. **O Claude Code nunca envia ao público**: prepara o commit e a
tag no clone local e para no Gate D.

### 14.1 — Exportar e conferir

Rodar na raiz do repositório privado, com a tag `vX.Y.Z` do Passo 10 (pasta de destino fora do repositório):

```bash
DEST="$(mktemp -d)"
.venv/Scripts/python.exe scripts/exportar_publicacao.py --destino "$DEST" --ref "vX.Y.Z"
( cd "$DEST" && gitleaks dir . )
```

O `gitleaks` roda de dentro da pasta exportada (`gitleaks dir .`): as entradas do snapshot no `.gitleaksignore`
(`arquivo:regra:linha`) só casam com o caminho relativo à pasta varrida. Com o caminho completo
(`gitleaks dir "$DEST"`), no Windows, os falsos positivos já conferidos voltam como achados (item 18.32). Os
parênteses deixam o `cd` só nessa linha: o 14.2 começa na raiz do repositório privado.

Qualquer achado (saída 1 do exportador ou achado do `gitleaks`) **para** o passo: reportar só o número da
regra ou o arquivo, nunca o texto do padrão.

### 14.2 — Preparar o commit no clone do público

O clone local fica em `C:\Dev\qion-saude` (`git clone https://github.com/qion-open-source/qion-saude.git`,
feito uma vez por Augusto). A árvore inteira é substituída pela exportada, para que arquivo apagado no
privado também saia do público:

```bash
cd ../qion-saude
git switch main && git pull --ff-only
git rm -rq --ignore-unmatch .
cp -a "$DEST"/. .
git add -A
git -C ../qion ls-tree -r "vX.Y.Z" | awk -F'\t' '$1 ~ /^100755 /{print $2}' | while read -r f; do
  if [ -f "$f" ]; then git update-index --chmod=+x -- "$f"; fi
done
git diff --cached --stat | tail -1
git commit -m "QiON Saúde vX.Y.Z" -m "<uma linha Co-authored-by: Nome <email> por contribuição recebida no público nesta versão, se houver>"
../qion/.venv/Scripts/python.exe ../qion/scripts/exportar_publicacao.py --ref "vX.Y.Z" --conferir .
git tag -a "vX.Y.Z" -m "QiON Saúde vX.Y.Z"
```

O laço do `git update-index --chmod=+x` devolve o bit de execução aos arquivos que o têm na tag (`deploy/*.sh`,
`.githooks/pre-commit`, `scripts/python_venv.sh`). No Linux e no macOS o exportador já grava esses arquivos com o
bit e o `cp -a` o mantém; no Windows o disco não guarda esse bit e o Git do Windows (`core.fileMode=false`) não vê a
diferença. Por isso o laço fica em todos os sistemas (onde o bit já veio, ele não muda nada). O `--conferir`
compara a árvore do commit com a tag (caminho, conteúdo e modo) e tem de sair 0 antes da tag; saída 1 lista cada
divergência (`FALTA`, `SOBRA`, `CONTEUDO` ou `MODO`): pare e reporte, sem criar a tag.

### 14.3 — Gate D: Augusto confere e envia

Apresentar: tag, número de arquivos (`git diff --cached --stat` do 14.2), resultado do exportador e do
`gitleaks`, e as contribuições creditadas. Augusto envia pelo próprio terminal (bypass do ruleset do público):

```powershell
git push origin main
git push origin "vX.Y.Z"
```

Depois, fechar no público os PRs incorporados nesta versão com o link da versão (§6.4 do protocolo).

## PASSO 15 — Atualizar a cópia do código no GitHub de cada cliente — **opcional**

**Este passo pode ser pulado** quando nenhuma conta foi atualizada no Passo 13. Ele cumpre a Cláusula 9.4 de
`docs/contrato_prestacao_servicos.md`: a cada versão instalada no servidor do cliente, a cópia integral do
código-fonte dessa versão fica num repositório GitHub do cliente, sem segredos nem dados. A cópia é a mesma pasta
exportada do Passo 14.1 (o snapshot público, sem `docs/clientes/`, prompts, contrato e cofre), num commit por versão,
com a mesma tag. **O Claude Code nunca envia ao repositório do cliente**: prepara o commit e a tag no clone local e
para no Gate E. Augusto envia com o próprio usuário do GitHub, que o cliente convidou com acesso de escrita (Anexo
IV, item d, do contrato); não há chave nem token do QiON para isso no servidor nem neste repositório.

### 15.1 — Quais contas

A cópia acompanha a versão **instalada**, não a versão criada: entra só a conta atualizada com esta versão no Passo
13.5. Para cada uma:

- O clone fica em `C:\Dev\copias-codigo\<conta>`, com `<conta>` igual ao nome da conta na listagem do Passo 13.1,
  clonado uma vez por Augusto na implantação (checklist de go-live de `docs/runbook_deploy_multicliente_vultr.md`).
  Antes, confira a seção "Cópia do código (Cláusula 9.4)" de `docs/clientes/<cliente>/operacao_sistema.md`: conta
  registrada ali como sem a cláusula no contrato fica de fora deste passo e entra no Gate E como "sem Cláusula
  9.4", sem nova pergunta a Augusto. Conta sem esse registro e sem a pasta: não crie; liste a conta no Gate E
  como "sem clone", para Augusto confirmar se o contrato dela tem a Cláusula 9.4. O cliente Clássico
  (`app.qion.site`) não tem cópia e fica de fora.
- Todas as instâncias da conta têm de estar nesta versão (Passo 13.2 refeito depois do 13.5). Se alguma ficou em
  outra versão, pule a conta e registre: a cópia fica na versão anterior até todas chegarem à mesma.

### 15.2 — Preparar o commit no clone do cliente

A pasta é a exportada no Passo 14.1; se o Passo 14 foi pulado, rode antes o Passo 14.1 (exportador e `gitleaks`),
com as mesmas regras de parada. Por conta, a partir da raiz deste repositório:

```bash
DEST="<pasta exportada no Passo 14.1>"
cd ../copias-codigo/<conta>
git switch main && git pull --ff-only
git rm -rq --ignore-unmatch .
cp -a "$DEST"/. .
git add -A
git -C ../../qion ls-tree -r "vX.Y.Z" | awk -F'\t' '$1 ~ /^100755 /{print $2}' | while read -r f; do
  if [ -f "$f" ]; then git update-index --chmod=+x -- "$f"; fi
done
git diff --cached --stat | tail -1
git commit -m 'QiON Saúde vX.Y.Z' -m 'Cópia do código-fonte da versão instalada (Cláusula 9.4 do contrato).'
../../qion/.venv/Scripts/python.exe ../../qion/scripts/exportar_publicacao.py --ref "vX.Y.Z" --conferir .
git tag -a "vX.Y.Z" -m 'QiON Saúde vX.Y.Z'
cd ../../qion
```

Na primeira cópia o repositório do cliente está vazio: troque a linha `git switch main && git pull --ff-only` por
`git symbolic-ref HEAD refs/heads/main`. O `--conferir` tem de sair 0 antes da tag; saída 1 lista cada divergência
(`FALTA`, `SOBRA`, `CONTEUDO` ou `MODO`): pare e reporte, sem criar a tag e sem passar à próxima conta. O commit
fica só no clone local até o Gate E.

### 15.3 — Gate E: Augusto confere e envia

Apresentar, por conta: a tag, o resumo do `git diff --cached --stat` e a saída do `--conferir`; e as contas puladas
(versões diferentes, sem clone ou sem Cláusula 9.4), com o motivo. Augusto envia pelo próprio terminal:

```powershell
cd C:\Dev\copias-codigo\<conta>
git push origin main
git push origin "vX.Y.Z"
```

Na primeira cópia, o primeiro envio é `git push -u origin main`. Depois, `git ls-remote origin "refs/tags/vX.Y.Z"`
tem de devolver a tag.

---

### Recuperação em caso de falha

- **Limpeza executada com engano (passo 1.4):** exclusão de arquivo não rastreado é
  **irreversível** — por isso o mini-gate exige a lista exata antes de deletar; se ocorrer,
  reportar imediatamente o que foi perdido. Arquivamento indevido é reversível antes do push:
  `git mv docs\archive\<arquivo>.md docs\<arquivo>.md` (ou `git restore --staged` + mover de
  volta, se ainda não commitado).
- **Testes ou conformidade falham (passos 7–8):** corrigir a causa; nada foi commitado ainda.
- **Commit falha por `.git/index.lock` órfão (passo 9), possivelmente causado pela camada de
  permissão do bridge Cowork↔Windows:** se `git add`/`git commit` recusar com erro de lock
  (`Unable to create '...\.git\index.lock': File exists.` ou equivalente do Git for Windows),
  **antes de presumir outro processo git concorrente**, verificar se o Cowork rodou comandos de
  leitura (`git status`/`git diff`/`git show`/`git ls-files`) neste mesmo repositório via bridge
  (`device_bash`) pouco antes desta tentativa de commit — nessa configuração, a camada de permissão
  do bridge (a mesma que bloqueia `rm` por padrão) pode impedir o próprio `git` de remover seu lock
  temporário depois de um comando de leitura, deixando-o órfão para a próxima operação de escrita.
  Padrão observado e reproduzido repetidamente entre 2026-09-03 e 2026-09-04 (commits `2194fee`,
  `636b974`, `b179a87`, `ed17342`), sempre nessa mesma configuração de sessão. Reapareceu em
  2026-09-19 (execução do item 17.2, removido sob a autorização permanente de `CLAUDE.md`) e em
  2026-09-21 (release v1.53.0: lock com cerca de 40 min de idade, sem processo `git`; e de novo na
  execução do prompt de correção deste protocolo, lock vazio com 76 min, também sem processo `git`).
  Do lado do Cowork o mecanismo foi visto em 2026-09-21: `warning: unable to unlink
  '.git/index.lock': Operation not permitted` ao rodar uma leitura via bridge. Sem mudança de decisão:
  `C:\Dev\CLAUDE.md` registra que não se adota `permissions.allow` para isso. Confirmar que não há
  processo `git` de fato em execução (Gerenciador de Tarefas ou `Get-Process git`) e que o lock tem
  mais de alguns minutos de idade; se ambos, apagar `.git\index.lock` manualmente e repetir o
  commit — não é sintoma de corrupção do repositório.
- **Tag criada com erro (antes do push):** `git tag -d vX.Y.Z` e recriar. Após o push, a remoção
  remota é operação destrutiva — **somente com instrução explícita**.
- **Push falha:** reportar o erro completo (auth, rejeição, rede) e aguardar; não usar `--force`.
- **Atualização de produção falha (passo 13) em um cliente:** reportar o erro completo (rsync, git,
  SSH, `pip install`, `systemctl restart`, `nginx -t`) e parar **aquele cliente**. Se o serviço já
  estava rodando com o código anterior, **não** deixá-lo parado — se o restart falhar, verificar se
  o serviço voltou ao estado anterior ou se precisa de intervenção manual, e comunicar a situação
  exata antes de tentar de novo. A falha em um cliente não impede seguir com os demais clientes já
  aprovados no Gate C, desde que a falha seja reportada nominalmente para cada um.

---

### Checklist de aceite

**Limpeza (verificar antes do Gate A):**

- [ ] Candidatos a exclusão levantados via `git status --ignored` e confirmados como não
  rastreados (Passo 1.2) — nenhum item das exclusões proibidas na lista.
- [ ] Candidatos a arquivamento aprovados nos três critérios do Passo 1.3 (concluído/supersedido
  com evidência, sem referências ativas via `git grep` em qualquer tipo de arquivo, fora das
  categorias protegidas).
- [ ] Mini-gate do Passo 1.4 aprovado explicitamente antes de qualquer `Remove-Item`/`git mv`;
  incertos decididos item a item pelo usuário.
- [ ] Movimentações feitas com `git mv` para `docs\archive\` (histórico preservado, staging
  automático). Se não houve limpeza: registrado "nada a limpar nesta execução".

**Release (verificar antes do Gate B):**

- [ ] `version.txt` contém `X.Y.Z` sem espaço ou newline final.
- [ ] `README.md` campo `**Versão:**` atualizado para `X.Y.Z`.
- [ ] `.venv\Scripts\python.exe scripts\check_readme_freshness.py` executado (Passo 5.2) e resultado registrado (OK
  ou AVISO). Se AVISO: mini-gate do Passo 5.3 conduzido, achados aprovados/recusados registrados, e
  só as edições aprovadas aplicadas ao README.md.
- [ ] `CHANGELOG.md` entrada `## [X.Y.Z] — YYYY-MM-DD` no topo, formato correto (travessão `—`,
  bullets `- **Módulo — recurso**: ...`), sem seções vazias.
- [ ] Passo 6.1: cada linha de entrada já publicada corrigida desde a tag anterior tem a sua linha
  `**Changelog — entrada X.Y.Z**` em `### Corrigido` da entrada nova (ou "nenhuma correção").
- [ ] `app/main.py` **não alterado** (divergência cosmética documentada).
- [ ] `pytest` verde antes do commit (resultado registrado).
- [ ] `.venv\Scripts\python.exe scripts\check_conformance.py` com saída **0** antes do commit.
- [ ] Passo 8.1 executado e resultado registrado (OK ou AVISO).
- [ ] Passo 8.2 executado (os dois scripts) e resultado registrado (OK ou AVISO; detector: OK, ALERTA ou CRITICO).
- [ ] Passo 8.3 executado e resultado registrado (OK ou AVISO).
- [ ] Passo 8.4 executado e resultado registrado (OK ou AVISO).
- [ ] Passo 8.5 executado e resultado registrado (OK ou AVISO).
- [ ] Passo 8.6 executado e resultado registrado (OK ou AVISO).
- [ ] Commit convencional `chore(release): bump para vX.Y.Z` criado com staging seletivo.
- [ ] `git status --short -- docs/` rodado antes do commit final (Passo 9, item 12): nenhuma
  reescrita do Passo 1.5.4 ficou fora do staging — inclusive em arquivo recém-arquivado no mesmo
  lote.
- [ ] Tag anotada `vX.Y.Z` criada (passo 10, logo após o commit).
- [ ] Passo 10.1: `exportar_publicacao.py --verificar` com saída 0 depois da tag e antes do push (ou registrado
  no Gate B que não rodou, sem o `qion-operacao`).
- [ ] `git push origin main` e `git push origin vX.Y.Z` executados após Gate B aprovado.

**Produção (verificar antes/no Gate C, se o passo 13 não foi pulado):**

- [ ] Todos os clientes ativos descobertos por conta, pelo `listar_clientes_provedores.py`
  (Passo 13.1) — lista não presumida de execuções anteriores.
- [ ] Avaliação de necessidade de atualização apresentada por cliente (veredito + justificativa),
  mesmo quando o veredito for "não requer".
- [ ] Gate C aprovado explicitamente antes de qualquer comando em qualquer VPS.
- [ ] Por cliente atualizado: `systemctl status qion` confirmando `active (running)` (os dois workflows o
  imprimem logo depois do restart) e verificação local (`curl 127.0.0.1:8000/`) com `200` ou um redirect
  (`301`, `302`, `307` ou `308`) para a tela de login/setup após o restart.
- [ ] Cache Cloudflare purgado após o restart (Passo 13.5-A, passo 4).

**Cópias do código (Passos 14 e 15, se não foram pulados):**

- [ ] Passo 14: `exportar_publicacao.py --conferir` com saída 0 no clone do público, antes da tag.
- [ ] Passo 15: por conta atualizada, `--conferir` com saída 0 no clone do cliente, antes da tag; contas puladas
  listadas no Gate E com o motivo.
- [ ] Gate E: Augusto enviou `main` e a tag de cada conta; `git ls-remote` devolve a tag.

---

### Guardrails

- **Nunca usar `git add .` ou `git add -A`** — staging sempre seletivo e explícito. Exceção: os clones dos
  Passos 14.2 e 15.2, em que a árvore inteira é trocada de propósito pela pasta exportada.
- **Nunca usar `git commit --no-verify`** — o pre-commit é gate canônico vinculante.
- **`app/main.py`** — não alterar o campo `version=` salvo instrução explícita (divergência cosmética).
- **Operações irreversíveis** (commit, tag, push, atualização de produção) apenas após aprovação
  explícita no gate correspondente.
- **Em qualquer falha** (testes, conformidade, build, push, deploy), parar imediatamente e
  reportar o erro completo antes de sugerir qualquer ação. Não tentar contornar falhas
  silenciosamente.
- **Em ambiguidade sobre o tipo de bump SemVer**, apresentar as opções com prós/contras e
  aguardar decisão. Não escolher unilateralmente em caso de dúvida entre PATCH e MINOR, nem entre
  MINOR e MAJOR — inclusive quando a maioria das mudanças da release for de correção de bugs e
  apenas uma delas disparar o nível mais alto (ver "regra do nível mais alto" e o precedente de
  v1.44.2 no Passo 2).
- **Escopo mínimo:** este protocolo não é ocasião para refatorações, ajustes de docs não
  relacionados ou "melhorias" oportunistas — inclusive nos arquivos de `deploy/` mencionados nos
  passos 12-13. A **única** exceção é a limpeza do Passo 1, que é escopo explícito —
  mas limitada a deletar temporários não rastreados e mover docs para `docs/archive/`; limpeza
  **não inclui** editar conteúdo de arquivos, remover arquivos rastreados nem reorganizar
  pastas além de `docs/archive/` — **exceto** a reescrita mecânica de caminho prevista no Passo
  1.5.4 (substituição literal de `docs/<arquivo>.md` pelo novo caminho `docs/archive/<arquivo>.md`
  numa citação de rastreabilidade já identificada no Passo 1.3; nunca outra alteração de conteúdo,
  inclusive dentro de categorias protegidas como especificações). A partir da v1.47.4, essa exceção
  também cobre `.py`/`.ps1` e, desde a correção de 21/09/2026 (PR #21), os demais tipos das regras
  por tipo do critério 2 do Passo 1.3 (`.yml`, `.yaml`, `.html`, `.js`, `.css`, `.iss`, `.toml`,
  `.txt`) — **restrita a comentário/docstring/string literal**; migration `.sql` já aplicada nunca é
  reescrita; editar código
  funcional para "corrigir" um caminho citado nunca é escopo deste protocolo, mesmo que o caminho
  esteja dentro de uma string usada em lógica (nesse caso é referência funcional, tratada pelo
  critério 2, não por esta exceção).
- **Limpeza nunca deleta arquivo rastreado nem categoria protegida:** exclusão restrita a
  não rastreados/ignorados (Passo 1.2); arquivamento restrito aos três critérios do Passo 1.3.
  Em dúvida sobre qualquer arquivo (implementação incerta, referência ambígua, `.machine_id`),
  classificar como "incerto" e delegar a decisão ao usuário no mini-gate — nunca decidir
  unilateralmente pela exclusão.
- **Produção nunca é atualizada por inércia:** a existência de uma release/tag/push não implica
  atualizar nenhum VPS. A avaliação (passo 13.3) é sempre apresentada; a execução só ocorre com
  autorização explícita no Gate C, pedida a cada vez, por cliente.
- **Nunca hardcodar IP/usuário/chave/nome de cliente** neste prompt — descobrir sempre
  dinamicamente no passo 13.1, pelo `listar_clientes_provedores.py`, por conta dos dois provedores
  (sem imprimir nem registrar valor de credencial). Referenciar
  `docs/runbook_deploy_producao_beta.md` / `docs/runbook_deploy_multicliente.md` /
  `docs/runbook_deploy_multicliente_vultr.md` como fonte atual, para não divergir se a infraestrutura
  mudar ou novos clientes forem provisionados.
- **Passo 13 é opcional** — perguntar ao usuário antes dele; pulá-lo não invalida os demais passos
  do protocolo.
- **Correção de urgência nunca sai da `main`** quando a `main` está à frente da tag instalada nos
  servidores: seguir a Variante U, abaixo. Uma tag criada na `main` levaria para produção tudo o
  que foi mesclado depois da tag instalada.

---

## VARIANTE U — Correção de urgência a partir da tag instalada

Use esta variante quando uma correção precisa chegar aos servidores antes da próxima versão normal
e a `main` já tem commits que ainda não podem ir para produção (por exemplo, no congelamento antes
de um go-live). A correção sai da tag instalada nos servidores e vira uma versão PATCH só com ela.
**Nunca sai da `main`:** a instalação é sempre por tag (`deploy/atualizar_clientes_vultr.py` faz
`git checkout {release_tag}`; os workflows `deploy-*.yml` recebem `-f versao=vX.Y.Z`), e uma tag
criada na `main` levaria junto tudo o que foi mesclado depois da tag instalada.

Exemplo de nomes: tag instalada `v2.4.0` → linha de manutenção `release/v2.4.x` → versão nova
`v2.4.1`.

### U.1 — Quando usar e quando parar

- **Usar** quando `git log <tag instalada>..origin/main --oneline` não sai vazio. Se sair vazio,
  a `main` é a própria tag: seguir o protocolo normal (Passos 1 a 14).
- **Parar e perguntar a Augusto** se a correção precisar de migration, rota nova, configuração
  nova (sinais de alerta do Passo 2) ou mudança em `requirements.txt`. Não é PATCH, e uma
  migration criada na linha de manutenção pode colidir com a numeração das migrations da `main`.
- **Parar** se os servidores não estiverem todos na mesma tag (Passo 13.2): a linha de manutenção
  parte de uma tag só.

### U.2 — Nomes e responsáveis

| O quê | Nome | Quem faz |
|---|---|---|
| Tag base | a instalada nos servidores, `vX.Y.Z` (Passo 13.2) | — |
| Linha de manutenção | branch `release/vX.Y.x`, criada da tag base | Claude Code |
| Branch da correção | `fix/<slug>`, criada da linha de manutenção | Claude Code |
| Merge da correção | PR com base `release/vX.Y.x` | Augusto |
| Bump, tag e push | este protocolo, na `release/vX.Y.x` (U.3, passo 4) | Gates A e B |
| Instalação | pela tag nova, Gate C | Augusto |
| Volta para a `main` | branch `chore/<slug>` criada da `main`, com PR (U.3, passo 5) | Claude Code; merge de Augusto |

A versão nova é a próxima PATCH da linha: `vX.Y.(Z+1)` na primeira correção; se a linha já tiver
`vX.Y.(Z+1)`, a próxima é `vX.Y.(Z+2)`, sempre sobre a ponta de `release/vX.Y.x`.

### U.3 — Passo a passo

1. **Criar a linha de manutenção** (uma vez por tag base, no Gate do prompt da correção):

   ```powershell
   git fetch origin --tags
   git switch -c release/vX.Y.x "vX.Y.Z"
   git rev-parse HEAD "vX.Y.Z^{commit}"
   git push -u origin release/vX.Y.x
   ```

   As duas linhas do `git rev-parse` têm de ser iguais. Se a branch já existir no remoto:
   `git switch release/vX.Y.x` e `git pull --ff-only`. Nunca criar a partir de `main` nem de
   `origin/main`.
2. **Prompt da correção.** Igual a qualquer prompt canônico, com três diferenças: o Gate espera
   HEAD na ponta de `release/vX.Y.x` (não na `main`); a branch `fix/<slug>` é criada a partir
   dela; a Draft PR tem essa linha como base (`gh pr create --draft --base release/vX.Y.x`). Só a
   correção e o teste dela, sem outro item junto. O CI de conformidade
   (`.github/workflows/conformidade.yml`) roda em PR para `main` e para `release/**` só quando a
   tag base já traz esse gatilho; numa linha criada de tag mais antiga, que ainda não o traz,
   ele não roda e o verde desta PR é o local (testes afetados por lote, `check_conformance` = 0 e
   suíte completa antes do push), registrado no relatório.
3. **Merge da PR na `release/vX.Y.x`** — Augusto. O GitHub apaga só a `fix/<slug>`
   (`delete_branch_on_merge`); a linha de manutenção fica.
4. **Versão PATCH na linha de manutenção** — este protocolo, rodado com HEAD na
   `release/vX.Y.x` atualizada (`git pull --ff-only`), nunca na `main`, com estas mudanças:
   - **Passo 1:** pular. A versão de urgência leva só a correção e o bump; nada é apagado nem
     arquivado.
   - **Passo 2:** `git describe --tags --abbrev=0` tem de dar a tag base (ou a última PATCH da
     linha). A versão é PATCH; qualquer sinal de alerta: parar (U.1).
   - **Passos 3, 5 e 6:** `version.txt`, `README.md` e `CHANGELOG.md` com a versão nova; a entrada
     do CHANGELOG fica no topo e descreve só a correção.
   - **Passos 7 a 10:** iguais, com o commit `chore(release): bump para vX.Y.(Z+1)` e a tag
     anotada na `release/vX.Y.x`.
   - **Passo 12 (Gate B):** enviar a linha de manutenção e a tag; **nunca** `git push origin main`:

     ```powershell
     git push origin release/vX.Y.x
     git push origin "vX.Y.(Z+1)"
     ```

   - **Passo 13:** instalação pela tag nova (`-f versao=vX.Y.(Z+1)`), com o Gate C de sempre. Para
     `requirements_changed`, comparar com a tag base.
   - **Passo 14:** opcional, como sempre.
   - **Passo 15:** a cópia de cada conta atualizada acompanha a versão nova, como sempre.
5. **Levar a correção para a `main`** — logo depois do Passo 12, antes do próximo bump da `main`
   (exemplo de branch: `chore/traz-v2-4-1-para-main`):

   ```powershell
   git switch main
   git pull --ff-only
   git switch -c chore/traz-vX-Y-Z-para-main
   git merge --no-ff "vX.Y.(Z+1)" -m 'chore(release): traz vX.Y.(Z+1) para a main'
   ```

   Se houver conflito, resolver assim e concluir com `git commit --no-edit`:
   - `version.txt` e a linha `**Versão:**` do `README.md`: fica a versão mais alta das duas;
   - `CHANGELOG.md`: as duas entradas ficam, em ordem decrescente de versão, sem perder nenhuma
     linha da `main`;
   - código da correção: se a `main` mudou o mesmo trecho, refazer a correção sobre o código da
     `main`, com o teste da correção verde.

   Depois: suíte completa, `check_conformance` = 0, push e Draft PR com base `main` (aqui o CI
   roda). O merge é de Augusto. Conferência depois do merge:
   `git merge-base --is-ancestor "vX.Y.(Z+1)" main` com `$LASTEXITCODE` = 0. Mesclar a tag (e não
   copiar o commit da correção) mantém a tag no histórico da `main`: o Passo 2 da próxima versão e
   o Passo 8.5 (CHANGELOG contra tags) passam a enxergá-la.
6. **Não perder a correção depois.** Antes de instalar qualquer tag mais nova `vA.B.C`,
   `git merge-base --is-ancestor "vX.Y.(Z+1)" "vA.B.C"` tem de dar `$LASTEXITCODE` = 0. Se não
   der, parar: a instalação tiraria a correção dos servidores. Se a `main` já tiver uma tag sem a
   correção, a próxima instalação da `main` é uma tag nova, criada depois do passo 5.
7. **Fim da linha.** A `release/vX.Y.x` fica no remoto enquanto alguma versão `vX.Y.*` estiver
   instalada. Depois que todos os servidores receberem uma versão da `main` que contém a correção,
   Augusto pode apagá-la (`git push origin --delete release/vX.Y.x`). As tags nunca são apagadas.

## FIM DO PROMPT
