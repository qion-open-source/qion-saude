# Protocolo — Branch, push imediato e Draft PR por prompt canônico

> Aditivo ao protocolo de release (`docs/prompt_governanca_versao.md`), que continua exclusivo
> para versionamento e deploy. Este documento cobre apenas o ciclo de branch/push/PR de cada
> execução de prompt canônico — garantir que nenhum trabalho fique retido só localmente entre uma
> release e outra. Aprovado por Augusto em 2026-09-11.

---

## 1. Objetivo e escopo

Até esta formalização, o único ponto em que branches/commits eram empurrados ao remoto era o
Gate B do protocolo de release (`docs/prompt_governanca_versao.md`, Passo 12) — que roda em lote e
periodicamente, não a cada execução de prompt. Isso permitia acúmulo de trabalho retido só
localmente entre releases.

A partir de agora, toda execução de prompt canônico termina com push da sua branch para o remoto e
abertura (ou atualização) de um Pull Request em modo draft. Isso é **aditivo** ao protocolo de
release: o Gate B continua sendo o único responsável por consolidar, versionar e fazer deploy —
este protocolo só evita que trabalho já commitado fique invisível ao remoto entre uma release e
outra.

## 2. Convenção de branch

`<prefixo>/<slug-curto>`:

- **Prefixo:** espelha o tipo predominante do(s) commit(s) da execução, usando os mesmos prefixos
  já em uso no histórico do projeto — `feat/`, `fix/`, `docs/`, `refactor/`, `chore/`.
- **Slug:** kebab-case curto, derivado do nome do prompt que originou a execução (sem o prefixo
  `prompt_` nem a extensão `.md`).

Exemplo: para `docs/archive/prompt_formalizacao_push_branch_draft_pr_prompts.md`, a branch é
`docs/branch-push-pr-prompts` (slug abreviado, não o nome do arquivo inteiro).

**Momento da criação.** A branch é criada no Gate de execução, antes do primeiro commit — inclusive
o commit isolado do próprio `docs/prompt_*.md` (`CLAUDE.md`, regras de ouro). Parte de `main`
atualizada ou, no caso do §6, da branch reaproveitada. Nenhum commit de execução de prompt é feito
em `main`. Se o prompt deixar a criação da branch para um lote posterior, prevalece este
protocolo: criar a branch no Gate e registrar o desvio no relatório final.

**Exceção — correção de urgência.** Quando a correção precisa ir para os servidores antes da
próxima versão e a `main` está à frente da tag instalada, a branch `fix/<slug>` parte da linha de
manutenção `release/vX.Y.x`, criada da tag instalada, e a Draft PR tem essa linha como base
(`gh pr create --draft --base release/vX.Y.x`). Nunca parte da `main`. O procedimento completo
(nomes, bump, volta para a `main`) está na Variante U de `docs/prompt_governanca_versao.md`.

## 3. Push imediato

Após o(s) commit(s) da execução, `git push -u origin <branch>` é o passo final de toda execução de
prompt canônico — não mais deferido ao Gate B da release.

Se o classificador de auto mode bloquear o push, aplica-se integralmente a seção "Bloqueio pelo
classificador de auto mode" do `CLAUDE.md` de ambiente (`C:\Dev\CLAUDE.md`, fora do repositório): trocar
ferramenta/shell, pedir aprovação pontual ao usuário e, no limite, Augusto executa o `git push`
manualmente. **Nunca** `permissions.allow` para `git`, **nunca** comando manual como contorno automatizado.

## 4. Draft PR

No primeiro push de uma branch nova: `gh pr create --draft`, com título resumindo a execução em uma
linha e corpo referenciando o `docs/prompt_*.md` que originou o trabalho.

Se `gh` falhar por falta de credencial (limitação conhecida do bridge Cowork↔Windows — não afeta o
Claude Code rodando na máquina real do usuário), registrar a falha no relatório final da execução e
não insistir por outra via.

## 5. Transição para revisão

O PR passa de Draft para "Ready for review" quando os critérios de aceite do prompt originador
estiverem cumpridos e testes/conformidade estiverem verdes — ação manual de Augusto, ou via
`gh pr ready` a pedido explícito dele, nunca automática só pela conclusão da execução.

Merge continua manual, exclusivo de Augusto ou revisor designado — sem mudança em relação ao fluxo
já vigente.

## 6. Reaproveitamento de branch

Se mais de um prompt consecutivo ataca a mesma frente de trabalho antes do merge, reaproveitar a
branch já existente (novos commits + novo push) em vez de abrir uma branch nova a cada prompt —
para não repetir a classe de "branch órfã" já registrada em outro ciclo de governança deste
projeto.

## 7. Deleção de branch e sincronização local pós-merge

O agente não mescla PR nem apaga branch (§5). A limpeza depois do merge tem duas partes:

1. **Remoto (automático).** *Automatically delete head branches* está ligado em `ACAMODESTO/qion`
   desde 2026-09-24 (`delete_branch_on_merge: true`, ver `docs/protocolo_governanca_github.md` §4):
   o GitHub apaga a branch remota ao mesclar a PR.
2. **Local (Augusto, depois de cada merge; o Claude Code só a pedido explícito dele).** No
   PowerShell, em `C:\Dev\qion`:

   ```powershell
   git switch main
   git pull --ff-only
   git fetch --prune origin
   git branch -d <branch-da-PR>
   git log -1 --format="%h %p %s"
   git status --short
   ```

   - `git pull --ff-only` só avança a `main`; se falhar, há commit local fora do remoto — parar e
     investigar, sem criar merge local.
   - `git fetch --prune origin` remove a referência local à branch remota que o GitHub apagou.
   - `git branch -d` recusa branch que não está contida em `main`: é sinal de que algo não entrou no
     merge. Não trocar por `-D` sem investigar.
   - Conferência: o último commit é "Merge pull request #N…", com a ponta da branch como segundo
     pai, e `git status --short` sai vazio.

Faxina ocasional das branches locais já contidas em `main`:

```powershell
git branch --merged main | Where-Object { $_ -notmatch '^\*|^\s*main$' } | ForEach-Object { git branch -d $_.Trim() }
```

## 8. Relação com o protocolo de release

Este documento não substitui nem altera `docs/prompt_governanca_versao.md`. O Gate B da release
(Passo 12) segue sendo o ponto de consolidação de `main` e da tag de versão, com push próprio e
aprovação explícita de Augusto. O push-por-prompt descrito aqui opera em branches de execução
individuais, não em `main`, e só garante que esse trabalho não fique retido apenas localmente entre
uma release e outra.

Na correção de urgência (Variante U de `docs/prompt_governanca_versao.md`), o bump e a tag são
feitos na linha de manutenção `release/vX.Y.x`, não em `main`, e a correção volta para `main` por
uma PR própria, logo depois do push da tag.
