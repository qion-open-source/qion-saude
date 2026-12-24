# Playbook de Implantação — Onboarding de Cliente

> **Escopo deste documento (estado atual):** contém, por ora, apenas a seção de onboarding de
> landing page de cliente (item B do plano de governança de landing pages, aprovado em 2026-09-04).
> A consolidação completa do processo de implantação do QiON — Fases 0, 1 e 3–9 de
> `docs/plano_acao_unificado_implantacao.md` §1 (jurídico, infraestrutura, configuração de produto,
> capacitação e go-live) — permanece pendente, para um lote futuro dedicado. Este arquivo nasce aqui,
> e não como `runbook_onboarding_landing_page_cliente.md` avulso, por decisão registrada no plano de
> governança de landing pages: evita dois documentos cobrindo o mesmo processo de onboarding por
> ângulos diferentes. Ver `docs/plano_acao_unificado_implantacao.md` §2.1 para o escopo final
> pretendido deste arquivo.

## Provedor de VPS — Vultr

A QiON implanta cliente novo só na Vultr (`docs/contrato_prestacao_servicos.md` §3.4), na região escolhida pelo
cliente (Anexo I.2 do contrato; ver `docs/plano_acao_unificado_implantacao.md` § 2.2). Runbook correspondente:
[`docs/runbook_deploy_multicliente_vultr.md`](./runbook_deploy_multicliente_vultr.md). O runbook da DigitalOcean
([`docs/runbook_deploy_multicliente.md`](./runbook_deploy_multicliente.md)) segue mantido como suporte técnico, para
quem implanta o QiON por conta própria, fora da oferta a cliente novo.

---

## Onboarding de Landing Page de Cliente

Runbook operacional para implantar a landing page de um novo cliente, do repositório ao domínio no
ar. Consolida e expande a seção "Onboarding resumido por cliente" de
`docs/especificacao_landing_page_stack.md`, cruzando com as Fases 1.10–1.12 e 2.1–2.3 de
`docs/plano_acao_unificado_implantacao.md`.

Pré-requisito: `docs/especificacao_landing_page_stack.md` (stack canônica, estrutura de referência,
convenções de deploy), o `landing-page-modelo` (`C:\Dev\landing-page-modelo`) como
repositório-modelo e o Manual do Designer QiON (`docs/manual_designer_landing_page.md` do modelo,
replicado igual em cada site derivado) — releia antes de iniciar um onboarding real. O Manual é o
guia do designer e traz os modelos dos Prompts 0 a 3, o Portão de fundação e o Aviso de fundação
concluída; este playbook é o roteiro da equipe e aponta para o Manual, sem repetir o texto dele.
Mudar o Manual é governança: a mudança nasce no modelo e é replicada nos sites derivados
(`docs/protocolo_governanca_versionamento_landing_page.md` §1.1 do modelo).

### 0. Antes de começar

0.1. **Máquina de quem executa** (o membro da equipe que roda o Claude Code no repositório do
cliente): GitHub CLI instalado e autenticado, porque o runbook de push de conteúdo abre o Pull
Request com `gh pr create`. Instalar com `winget install --id GitHub.cli` no Windows (ou o
instalador de `https://cli.github.com/`) ou `brew install gh` no macOS; autenticar com
`gh auth login` (GitHub.com, HTTPS, Git autenticado pelo próprio `gh`); conferir com
`gh auth status`, que tem de mostrar a conta conectada. Ter também o Microsoft Edge ou o Google
Chrome instalado: o `pnpm check:contraste` do `verify` mede o contraste nele.

0.2. **Quem faz o quê:** o designer nunca digita comandos git nem executa prompt canônico. O
conteúdo dele (textos, imagens, ajustes visuais dentro da estrutura aprovada) é publicado pelo
Claude Code local, pelo `docs/runbook_push_pr_conteudo_landing_page.md` do repositório do site. A
fundação, a construção inicial e toda mudança de governança
(`docs/protocolo_governanca_versionamento_landing_page.md` §2) são da equipe da QiON, por prompt
canônico. Quem revisa e faz o merge é a equipe. O que o designer pode e não pode fazer está nas
seções 3, 12 e 18 do Manual.

### 1. Repositório

1.1. Cliente cria o repositório `github.com/<cliente>/landing-page`, numa organização do GitHub ou
na sua conta pessoal — a escolha é sempre do cliente, não da QiON. O conteúdo vem do modelo na
fundação (passo 2.1).

1.2. Cliente convida o QiON (`docs/contrato_prestacao_servicos.md` Anexo IV.2.d): numa
organização, como colaborador externo com permissão `Maintain`; numa conta pessoal, que não tem
papéis por colaborador, como colaborador, com o acesso de escrita fixo da conta — as
configurações do repositório (proteção da `main`, conexão com o Cloudflare Pages) ficam com o dono
da conta.

1.3. Habilitar branch protection em `main` (exige PR + review) — mesma disciplina do
`docs/protocolo_governanca_versionamento_landing_page.md` §1 do modelo. Numa conta pessoal, quem
habilita é o dono da conta. Em repositório privado no plano GitHub Free a regra fica "Not
enforced" — documentar isso para o cliente; a trava efetiva é o hook `.githooks/pre-push` do
modelo, que recusa push na `main` na máquina de quem trabalha.

1.4. Cliente convida o designer com o usuário próprio dele no GitHub e permissão de escrita
(`Write` numa organização; colaborador numa conta pessoal), sem fork. Antes do convite, o cliente
dá ciência no Termo de Aceite (`docs/contrato_prestacao_servicos.md` Anexo IV.2.e) do usuário do
designer, da permissão de escrita e da retirada desse acesso no fim do contrato. O convite só sai
depois da fundação (passo 2), para o designer já receber o repositório com o hook de push.

### 2. Fundação a partir do modelo (item A)

2.1. Fundar o repositório a partir do `landing-page-modelo`, por prompt canônico da equipe: trazer o
conteúdo da `main` do modelo sem o histórico, trocar o `name` do `package.json` pelo slug do
cliente e trocar todos os marcadores e valores de exemplo pelos dados do cliente (`README.md` do
modelo, § "Repositório-modelo e fundação"). `CLAUDE.md`, `README.md`, protocolos de `docs/`,
verificadores e hooks vêm do modelo; o `pnpm check:modelo` reprova o que tiver sobrado. O prompt
segue o modelo do Prompt 0, parte A1, do Manual (seção 10, Etapa 0) e começa confirmando que o
repositório do cliente existe e está vazio.

2.2. Conferir que os hooks vieram com permissão de execução (`git ls-files -s .githooks/` → modo
`100755`) e que o `pnpm install` ativou `core.hooksPath = .githooks`.

2.3. Criar `docs/clientes/<slug>/checklist.md` a partir do template
`docs/clientes/_template/checklist.md` (Parte 2 deste lote), substituindo `<slug>` pelo identificador
do cliente e preenchendo datas e responsáveis conforme o onboarding avança — rastreabilidade jurídica
e operacional (`docs/plano_acao_unificado_implantacao.md` §2.4).

2.4. Conferir os fins de linha na máquina de quem executou a fundação: `git ls-files --eol` não
pode mostrar `w/crlf` nem `w/mixed` em arquivo `i/lf`. O `.gitattributes` do modelo (`eol=lf`)
vale para o que é commitado, mas não reescreve bytes que um `core.autocrlf` do Git for Windows já
gravou no disco, e o `pnpm format:check` do `verify` reprova esses arquivos mesmo com o repositório
correto. A correção é local, sem commit, pelo procedimento "Fins de linha em disco (Git for
Windows)" do `CLAUDE.md` do próprio site, herdado do `landing-page-modelo` (nunca
`git add --renormalize .` nem `git reset --hard`).

2.5. O Aviso de fundação concluída (Manual, seção 8) é o portão do designer: sai quando a fundação
(passos 2.1 a 2.4) e o roteiro de painel (Prompt 0, parte A2, do Manual — passos 1.3, 5 e 6 deste
playbook) estiverem feitos, com evidência em cada campo. O designer só clona o repositório e
começa o passo 3 depois do aviso.

### 3. Branding e conteúdo

3.1. Ajustar branding, copy e domínio: assets em `client/public/assets/`, textos nos componentes de
`client/src/`, domínio nas constantes e no `index.html`.

3.2. A direção visual do passo 3.1 vem da identidade visual e do design system produzidos pelo
designer no Claude Design, ferramenta obrigatória (`docs/especificacao_landing_page_stack.md` §
Ferramenta obrigatória do designer: Claude Design), cada um aprovado pelo cliente por escrito antes
da construção. Os modelos dos pedidos ao Claude Design são os Prompts 1 e 2 do Manual (seção 10,
Etapa A). A construção a partir do design system aprovado é um prompt canônico da equipe, gerado
pelo modelo do Prompt 3 (Etapa B) e executado pelo Claude Code da equipe.

3.3. Política de Privacidade e Termos de Uso: a equipe prepara os textos em `client/src/legal/`,
com os dados do cliente em `legal.config.ts` (o cliente é o controlador dos dados do site). O
cliente aprova o texto por escrito e o advogado indicado pela QiON o revisa antes da primeira
publicação.

### 4. Conformidade antes do primeiro deploy (item C)

4.1. O protocolo de conferência, o ESLint, os verificadores e os scripts do `package.json` vêm do
modelo na fundação (passo 2.1); nenhuma regra de lint ou de verificador muda por cliente. No
`package.json`, `scripts`, `engines`, `packageManager`, `pnpm` e `devDependencies` ficam iguais
aos do modelo; `name`, `version`, `license` e `dependencies` são do site (§1.1 do protocolo de
governança do modelo). Regra nova chega a um site já fundado por réplica, nunca por edição direta
no site.

4.2. Rodar `pnpm run verify` (format:check → lint → check → check:conformidade → check:legal →
check:modelo → build → check:contraste) e resolver tudo antes de abrir o primeiro PR de conteúdo.

### 5. Deploy (Cloudflare Pages)

5.1. Conectar o repositório ao projeto Cloudflare Pages do cliente (OAuth manual do GitHub do cliente,
fora do escopo de qualquer prompt).

5.2. Seguir as convenções de deploy de `docs/especificacao_landing_page_stack.md` § Convenções de
deploy: `pnpm build` → `dist/public`, `client/public/_redirects` presente, `NODE_VERSION` /
`PNPM_VERSION` fixados no painel.

5.3. Prévia por Pull Request: conferir no projeto Pages que a prévia está ligada para as branches
que não são de produção. Cada PR aberta no próprio repositório ganha uma URL de prévia, em que o
designer e o cliente conferem a página antes do merge (PR vinda de fork não ganha prévia — por
isso o designer trabalha sem fork). A URL de prévia é pública por padrão: avisar o cliente de que
quem tiver o link vê conteúdo ainda não aprovado.

### 6. Domínio

6.1. Antes de apontar o domínio: checar se o registrador não deixou registros de Domain Connect /
quick-connect / website builder ocupando a zona (`docs/especificacao_landing_page_stack.md` §
Pré-requisitos de DNS antes do Custom Domain) — desconectar o serviço no registrador e limpar os
registros conflitantes primeiro.

6.2. Apontar o domínio raiz (ou `www.`) do cliente para o projeto Pages, na mesma zona Cloudflare que
serve `app.<cliente>` (produto QiON).

6.3. Criar a Redirect Rule de canonicalização `www.<cliente>` → 301 para o domínio raiz (ou o inverso,
conforme o domínio canônico escolhido no passo 3.1).

6.4. Desligar a análise do Cloudflare (Web Analytics) para o domínio do site, na conta do cliente
(Analytics & Logs → Web Analytics): ligada, ela injeta o script
`static.cloudflareinsights.com/beacon.min.js`, que a Política de Privacidade diz não existir.
Desligar o Web Analytics nas configurações do projeto Pages não basta: o site do domínio aparece
na página Web Analytics da conta e tem de ser desligado lá (implantação de cliente, 2026-10-18).
Conferir no ar com um navegador (o script só aparece com user-agent de navegador; `curl` sem esse
cabeçalho não o mostra).

### 7. Validação e go-live

7.1. Validar com `pnpm run verify` (não apenas `pnpm check` + `pnpm build`) e conferir que rotas fora
de `/` retornam o `NotFound` da aplicação (não o 404 nativo do Cloudflare Pages).

7.2. Marcar o checklist do cliente (`docs/clientes/<slug>/checklist.md`) como concluído, com data e
responsável.

### 8. Lições das implantações anteriores

O que as primeiras implantações (o `qion-site` e um cliente, setembro e outubro de 2026) ensinaram,
com a regra que vale hoje e onde ela está garantida. Vale para quem prepara, executa e confere os
prompts canônicos das landing pages.

8.1. **Um documento por público.** O roteiro da equipe é este playbook; o guia do designer é o
Manual; o registro de cada cliente é o `docs/clientes/<slug>/checklist.md`. Um aponta para o outro,
sem copiar o texto.

8.2. **Fundação antes do designer.** Antes de fundar, confirmar que o repositório do cliente existe
e está vazio: endereço que não responde tem duas causas, nome errado ou repositório ainda sem
nenhum envio. O designer só começa depois do Aviso de fundação concluída (passo 2.5).

8.3. **Fins de linha.** Arquivo em CRLF no disco com o repositório em LF é estado da máquina, não
defeito do repositório: medir com `git ls-files --eol` e corrigir pelo passo 2.4, sem commit.

8.4. **`package.json` igual ao modelo.** As partes comuns do `package.json` não mudam por cliente
(passo 4.1). Ferramenta usada uma vez (um conversor de imagem, por exemplo) é instalada, usada e
removida no mesmo lote: o commit não muda `package.json` nem `pnpm-lock.yaml`.

8.5. **`CLAUDE.md` de cada site.** O `CLAUDE.md` de um site é adaptado do modelo com os dados do
site (§1.1 do protocolo de governança do modelo). O que vale num repositório se confere nele, e
nunca se presume a partir de outro.

8.6. **O prompt conta a si mesmo.** O `git status` esperado no Gate é "só o próprio prompt como
`??`", e toda contagem ditada (arquivos do commit, linhas de `git ls-files`) inclui o próprio
`docs/prompt_*.md`, que passa a ser rastreado no commit isolado.

8.7. **Verificar antes de afirmar.** (a) Nenhuma premissa técnica entra num prompt sem ter sido
conferida no repositório, com `arquivo:linha`. (b) Merge se confirma pelo commit de merge na `main`
local (pais e árvore iguais à ponta conferida), e não por um `origin/main` que pode estar parado
por falta de `git fetch`. (c) Imagem não é redimensionada nem recortada sem decisão registrada do
cliente ou da equipe; os limites de peso e largura são os da seção 13 do Manual. (d) O `verify`
roda na máquina de quem executa o prompt, e quem confere reproduz num clone próprio: a ponte entre
a Cowork e o Windows não roda `pnpm` nem o ESLint. (e) Cópia de trabalho criada só para conferir
(`git worktree`) não fica no repositório: quem criou remove, e a sobra é limpa pelo Claude Code na
máquina, por prompt.
