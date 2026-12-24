# Landing Page Institucional — Especificação da Stack

Especificação da stack da **Landing Page Institucional** entregue a cada cliente do QiON
(serviço descrito em `docs/proposta_comercial.md` § 2, `docs/contrato_prestacao_servicos.md`
cláusulas 2.1.c / 5.j / Anexo I.3, e Fases 2.2 / 2.3 de `docs/plano_acao_unificado_implantacao.md`).

**Para quem:** quem for implantar a Landing Page de um novo cliente — criação do repositório,
ajuste de branding/copy/domínio e conexão ao Cloudflare Pages.

**Repositório-modelo:** `C:\Dev\landing-page-modelo` (repositório `ACAMODESTO/landing-page-modelo`,
privado) é o casco neutro desta stack, sem conteúdo da QiON nem de cliente: estrutura técnica,
regras de governança, textos legais com marcadores e verificadores. Todo site novo é fundado a
partir dele (`README.md` do modelo, § "Repositório-modelo e fundação"), e o `pnpm check:modelo`
reprova o site derivado em que tenha sobrado marcador ou valor de exemplo. Cada afirmação técnica
abaixo está ancorada no que existe e funciona no modelo (`README.md`, `package.json`,
`vite.config.ts`, `.nvmrc`, `client/public/_redirects`, `scripts/`).

**Implementação de referência:** `C:\Dev\qion-site` (repositório `ACAMODESTO/qion-site`, o site
institucional do próprio QiON) é a implementação **real e funcional** desta stack no ar — não uma
maquete. O modelo foi extraído dele, e ele passou a ser tratado como derivado do modelo, igual aos
sites de clientes. Não há "cliente" no caso do site do QiON, então ele não segue o padrão de
nomenclatura `github.com/<cliente>/landing-page` (ver § Titularidade e repositório).

---

## Governança — com verificador automático

`docs/padroes_canonicos.md` § 5 estabelece o princípio supremo de governança do QiON: *"o documento
define a intenção; o verificador define a verdade"* — uma regra só é canônica de fato quando vira
checagem executável (`scripts/check_*_conformance.py`); sem isso, é recomendação.

**A stack da Landing Page agora tem verificador automático real.** O modelo tem ESLint configurado
(`eslint.config.js`, flat config, ESLint 9+/10 — TypeScript via `typescript-eslint`, React via
`eslint-plugin-react`/`eslint-plugin-react-hooks`, acessibilidade via `eslint-plugin-jsx-a11y`, sem
conflito com Prettier via `eslint-config-prettier`), executado via `pnpm lint`. Portanto, este
documento se declara **com verificador automático** — a mesma categoria que `docs/padroes_canonicos.md`
§ 5 usa para as regras com checagem executável real. O passo a passo de execução (sequência de gates,
o que cada um cobre, Definition of Done) está em `docs/protocolo_conferencia_landing_page.md`, no
repositório de cada site (vem do modelo).

---

## Stack canônica

| Camada | Tecnologia | Versão de referência (`landing-page-modelo`) |
|---|---|---|
| UI | React | 19 |
| Linguagem | TypeScript | 5.6.3 (`tsc --noEmit` como gate) |
| Build tool | Vite | 7 |
| Estilização | Tailwind CSS | 4 |
| Componentes | Próprios, em `client/src/components/` — sem biblioteca de componentes | — |
| Ícones | lucide-react | 0.453 |
| Roteamento | Wouter (client-side leve) | 3.3.5 |
| Gerenciador de pacotes | pnpm | 10.4.1 |
| Runtime | Node | 22 (`.nvmrc`) |

**Pinagem obrigatória:**

- **Node** pinado via `.nvmrc` (`22`). O `package.json` aceita `>=22.12.0` (`engines.node`, igual no
  modelo e nos sites derivados); a Landing Page de produção fixa Node 22 (`NODE_VERSION`).
- **Componente pronto de biblioteca** (shadcn/ui ou outra) não faz parte da stack: entra só como
  mudança de governança, porque muda o `package.json` (§2.3 de
  `docs/protocolo_governanca_versionamento_landing_page.md`, no repositório do site).
- **pnpm** pinado via campo `packageManager` em `package.json`
  (`"packageManager": "pnpm@10.4.1+sha512..."`). **Não confiar em detecção automática** — o build
  system v3 do Cloudflare Pages **não lê** a versão do pnpm do `pnpm-lock.yaml`; ela precisa ser
  fixada explicitamente (ver § Convenções de deploy).

---

## Estrutura de referência

Baseada na estrutura real do `landing-page-modelo` (diretório `client/` + `server/`), não na
estrutura antiga que constava em `docs/plano_acao_unificado_implantacao.md` § 2.3:

```
landing-page/
  client/
    index.html
    public/
      assets/        # imagens da página; fonts/ com as fontes .woff2 e a licença (OFL.txt)
      _redirects
    src/
      components/    # componentes próprios (sem biblioteca)
      legal/         # dados da empresa (legal.config.ts) e textos legais
      pages/         # Home, NotFound, Privacidade, Termos
      App.tsx
      main.tsx
      index.css
  server/            # Express opcional — só para `pnpm start` local/self-host, NÃO usado no Cloudflare Pages
  scripts/           # verificadores do `pnpm run verify` e ativação dos hooks
  .githooks/         # pre-push que recusa push na `main` (modo 100755)
  docs/              # protocolos, runbook e prompts deste repositório
  .nvmrc
  package.json       # "packageManager" pinado
  vite.config.ts     # root: client/, build.outDir: dist/public
  tsconfig.json
```

A estrutura de referência já vem preparada para também servir um backend leve. Por isso ela tem
`server/` (Express) na raiz, mesmo quando o backend não é usado em
produção. **`server/` existe só** para permitir rodar a Landing Page como app Node standalone fora do
Cloudflare Pages (self-host alternativo, via `pnpm start`). No fluxo padrão (Cloudflare Pages), só o
conteúdo de `dist/public` é publicado — o `dist/index.js` (bundle do Express) é ignorado.

---

## Convenções de deploy (Cloudflare Pages)

| Configuração | Valor |
|---|---|
| Comando de build | `pnpm build` |
| Diretório de saída | `dist/public` |
| Diretório raiz | raiz do repositório |
| Branch de produção | `main` |

- **`pnpm build`** gera a saída em **`dist/public`** (`qion-site` `README.md` § "Build e deploy",
  `package.json` script `build`, `vite.config.ts` `build.outDir`). O comando roda `vite build`
  (frontend → `dist/public`) e também empacota o Express opcional em `dist/index.js` via `esbuild` —
  só `dist/public` é publicado. Não usar o gerenciador `npm`; o projeto é pnpm-only (ver § Stack
  canônica).
- **`client/public/_redirects`** com a linha exata `/* /index.html 200` é **obrigatório**. Sem essa
  regra, o roteamento client-side (Wouter) faz o Cloudflare Pages devolver o **404 nativo da
  plataforma** para qualquer caminho fora de `/` — inclusive o fallback `NotFound` da própria
  aplicação. O arquivo é copiado para `dist/public/` no build e servido como estático. (Adicionado a
  `qion-site` no commit `a8c6e99`.)
- **Variáveis de ambiente de build a fixar explicitamente no painel do Cloudflare Pages:**
  - `NODE_VERSION` — ler de `.nvmrc` (`22`).
  - `PNPM_VERSION` — ler da versão em `packageManager` no `package.json` (`10.4.1`).

  O build system v3 do Cloudflare Pages não detecta a versão do pnpm automaticamente pelo lockfile;
  sem `PNPM_VERSION` fixado, o build pode rodar com uma versão de pnpm divergente da de
  desenvolvimento.
- **Conexão do projeto Pages ao repositório** é ação manual de OAuth do GitHub do cliente no painel
  do Cloudflare — fora do escopo de qualquer prompt. **Atenção ao fluxo de criação:** a tela inicial
  do Cloudflare ("Create an app" → "Continue with GitHub") direciona por padrão para o fluxo
  unificado **Workers**, que pede `Deploy command: npx wrangler deploy`, cria um API token
  automaticamente e **não expõe nenhum campo de "Build output directory"** — incompatível com um site
  estático desta stack (sem `wrangler.toml`/`wrangler.jsonc`, sem `wrangler` como dependência). O
  fluxo correto é o link **"Need to use the legacy Pages workflow? Continue to Pages"** no rodapé
  dessa mesma tela: só esse fluxo clássico do Pages expõe o campo de diretório de saída
  (`dist/public`) e reaproveita a conexão do GitHub App já autorizada, sem token manual.
- **Runbook de execução real publicado:** `https://claude.ai/code/artifact/1d802a8b-568b-43d9-a1a7-b29ef0367a5d`
  documenta uma execução real de deploy desta stack no Cloudflare Pages, com achados reaproveitáveis
  como o fluxo Workers×Pages acima e o Domain Connect de registrador (ver § "Pré-requisitos de DNS
  antes do Custom Domain"). Ressalva: o conteúdo desse runbook ainda é específico de `qion.site` —
  generalizá-lo para qualquer cliente é pendência separada, fora deste documento.
- **Prévia por Pull Request:** o Cloudflare Pages publica uma URL de prévia para cada Pull Request
  aberta no próprio repositório; PR vinda de fork não ganha prévia. Como o designer trabalha com
  permissão de escrita e sem fork (§ Titularidade e repositório), toda PR de conteúdo tem prévia, e
  o designer e o cliente conferem a página nela antes do merge. Conferir no projeto Pages que a
  prévia está ligada para as branches que não são de produção. A URL de prévia é pública por padrão:
  quem tiver o link vê conteúdo ainda não aprovado.
- **Análise do Cloudflare (Web Analytics) desligada** para o domínio do site, na conta do cliente
  (Analytics & Logs → Web Analytics): ligada, ela injeta no site o script
  `static.cloudflareinsights.com/beacon.min.js`, que a Política de Privacidade do modelo diz não
  existir. A conferência no ar é feita com um navegador: o script só aparece com user-agent de
  navegador.

---

## Gerenciamento de segredos de produção

Regras de segredos para qualquer landing page desta stack (não específicas de `qion-site`):

- **Variáveis `VITE_*` são expostas no bundle do navegador.** O Vite incorpora, em tempo de build,
  todo `import.meta.env.VITE_*` no JavaScript servido ao cliente — nunca colocar token, chave privada
  ou credencial de backend em uma variável com esse prefixo.
- **Segredos reais vão exclusivamente no painel Cloudflare Pages** → `Settings` → `Environment
  Variables`, marcando a opção **"Encrypt"** quando disponível. Nunca em arquivo versionado, nem em
  `.env` commitado.
- **`env.example.template` (ou equivalente) é só documentação** — nunca contém valor real, só
  metadados públicos ilustrativos e a lista de variáveis a configurar.
- **Implementação de referência:** `qion-site` já segue essa política —
  `env.example.template` (documenta variáveis públicas opcionais, nenhuma obrigatória hoje, e lista
  explicitamente as variáveis excluídas por segurança) e `README.md` § "Configuração de ambiente"
  (regra de nunca colocar segredo em `VITE_*`, segredos só no gerenciador de secrets da plataforma).

---

## Convenção de domínio

A Landing Page ocupa o **domínio raiz** do cliente (ex.: `clinicaexemplo.com.br`) ou o `www.`;
o produto QiON ocupa o subdomínio **`app.`** (ex.: `app.clinicaexemplo.com.br`), roteado via
Cloudflare for SaaS (Custom Hostnames). Ambos vivem na **mesma zona Cloudflare do cliente** — não há
reapontamento de nameservers entre os dois projetos.

---

## Pré-requisitos de DNS antes do Custom Domain

Antes de associar o domínio do cliente ao projeto Pages, verificar se o **registrador do domínio**
não deixou registros DNS pré-provisionados ocupando a zona. Registradores com **"quick connect" /
website builder** (GoDaddy, Wix, Squarespace Domains, etc.) frequentemente provisionam de forma
automática, via **Domain Connect**, um conjunto de registros (tipicamente 2 A records + 1 CNAME
`_domainconnect`) apontando para um placeholder do construtor de sites gratuito do próprio
registrador. Enquanto esses registros existirem, a associação do **Custom Domain** no projeto Pages
fica bloqueada.

Resolução, nesta ordem:

1. **Desconectar o website builder / quick-connect direto na conta do registrador.** Não basta apagar
   os registros no Cloudflare: enquanto o serviço estiver ativo no registrador, o Domain Connect pode
   recriá-los.
2. Remover no DNS (Cloudflare) os registros conflitantes que sobraram.
3. Só então associar o Custom Domain no projeto Pages.

Isto é genérico para qualquer domínio de cliente com construtor de sites / "quick connect" ativo no
registrador — deve ser checado como pré-requisito antes da fase de domínio customizado em todo
onboarding.

---

## Titularidade e repositório

- Repositório **`github.com/<cliente>/landing-page`**, de **titularidade jurídica do cliente**
  (`docs/contrato_prestacao_servicos.md` cláusula 9.5, Anexo I.3, Anexo IV.1.f;
  `docs/proposta_comercial.md` § 3.4). O cliente escolhe onde ele fica: numa **organização** do
  GitHub ou na sua **conta pessoal**. A escolha é sempre do cliente, não da QiON.
- **Organização:** o QiON é convidado como **colaborador externo com permissão `Maintain`**
  (`docs/contrato_prestacao_servicos.md` Anexo IV.2.d).
- **Conta pessoal:** não existem papéis por colaborador. O QiON é convidado como colaborador, com o
  acesso de escrita fixo da conta, sem acesso às configurações do repositório: as ações de
  configuração (proteção da `main`, conexão com o Cloudflare Pages) ficam com o dono da conta.
- **Designer:** entra com convite próprio e permissão de escrita (`Write` numa organização;
  colaborador numa conta pessoal), sem fork. O cliente dá ciência no Termo de Aceite
  (`docs/contrato_prestacao_servicos.md` Anexo IV.2.e) do usuário do designer no GitHub, da
  permissão de escrita e da retirada desse acesso no fim do contrato. O designer nunca digita
  comandos git nem executa prompt canônico: o conteúdo dele é publicado pelo Claude Code local,
  pelo runbook de push de conteúdo do repositório do site, e as mudanças de governança são da
  equipe da QiON, por prompt canônico.
- **`main` protegida** por branch protection (exige PR + review). O QiON desenvolve em branches
  `feature/*` / `feat/*` e abre PRs para `main` (`docs/proposta_comercial.md` § 4 — Do QiON).
  Nos dois casos, em repositório privado no plano Free a proteção da `main` fica "Not enforced":
  no GitHub a regra é disciplinar; na máquina do designer e da equipe, o hook `.githooks/pre-push`
  que vem do modelo recusa o push para a `main`.
- Modelo de repositório **decidido**: repositório próprio do cliente. A alternativa "monorepo
  `qion-landings/<slug>` sob governança do QiON", que constava como opção em aberto no plano de ação,
  **não se aplica** — o contrato fixa repositório próprio por cliente.
- **Exceção:** o próprio site institucional do QiON (`ACAMODESTO/qion-site`) não segue o padrão de
  nome `github.com/<cliente>/landing-page` por não ter "cliente" — é o QiON. Ele entra neste
  documento só como referência de implementação real, não como modelo de nomenclatura.

---

## Pipeline de conformidade

**Estado atual: com verificador automático** (`pnpm lint`, ver § Governança).

Gates executáveis do `landing-page-modelo`, na ordem em que o `pnpm run verify` os roda:

| Gate | Comando | O que cobre |
|---|---|---|
| Formatação | `pnpm format:check` | Prettier (`.prettierrc`) |
| Lint | `pnpm lint` | ESLint (`eslint.config.js`) — regras de JS/TS, React, hooks e acessibilidade |
| Tipos | `pnpm check` | `tsc --noEmit` — TypeScript sem erro |
| Conformidade | `pnpm check:conformidade` | Imagens (peso, formato, metadados, uso), `alt`, `aria-controls` e fontes |
| Textos legais | `pnpm check:legal` | Dados da empresa, Política de Privacidade, Termos de Uso, sem recurso externo |
| Modelo | `pnpm check:modelo` | No modelo, nada da QiON nem de cliente; no derivado, nenhum marcador ou valor de exemplo; hooks em `100755` |
| Build | `pnpm build` | Vite build + bundle do Express sem erro |
| Contraste | `pnpm check:contraste` | Contraste medido no navegador (axe), nas rotas do site |

`pnpm run verify` roda os oito gates acima em sequência automática. O `check:contraste` abre o
Microsoft Edge ou o Google Chrome já instalado na máquina (requisito de quem roda o `verify`; em
outra máquina, `CHECK_CONTRASTE_NAVEGADOR` aponta o executável). Antes de abrir um PR, rodar
pelo menos `pnpm run verify` (`docs/protocolo_conferencia_landing_page.md`, no repositório do
site). Site derivado fundado antes de um verificador entrar no modelo recebe o verificador por
réplica, por prompt canônico.

---

## Ferramenta obrigatória do designer: Claude Design

A identidade visual e o design system de cada cliente são produzidos pelo designer no **Claude
Design**, em um projeto por cliente: o manual de identidade visual (Prompt 1) e o design system com
página de referência (Prompt 2) do Manual do Designer QiON (`docs/manual_designer_landing_page.md`,
no `landing-page-modelo` e em cada site derivado), cada um aprovado pelo cliente por escrito antes
da etapa seguinte. Nenhum outro editor ou gerador de sites entra no fluxo: o código
da Landing Page vive só no repositório do cliente, e toda mudança nele, inclusive a manutenção de
conteúdo feita pelo designer, é publicada pelo Claude Code local, conforme o `CLAUDE.md` do
repositório (decisão de Augusto, 28/09/2026).

---

## Onboarding resumido por cliente

Lista curta — o runbook completo é derivado do `docs/plano_acao_unificado_implantacao.md`
(Fases 1.10–1.12 e 2.1–2.3) e do checklist por cliente (`docs/plano_acao_unificado_implantacao.md`
§ 2.4).

1. Criar o repositório `github.com/<cliente>/landing-page` (cliente cria, numa organização ou na
   conta pessoal; QiON e designer convidados conforme § Titularidade e repositório) e fundá-lo a
   partir do `landing-page-modelo`, trocando os marcadores e valores de exemplo pelos dados do
   cliente.
2. Ajustar branding, copy e domínio a partir da identidade visual e do design system aprovados pelo
   cliente no Claude Design (ver § Ferramenta obrigatória do designer: Claude Design): assets em
   `client/public/assets/`, textos nos componentes de `client/src/`, domínio nas constantes e no
   `index.html`.
3. Seguir as convenções de deploy da § acima: `pnpm build` → `dist/public`, `_redirects` presente,
   `NODE_VERSION` / `PNPM_VERSION` fixados no painel.
4. Conectar o repositório ao projeto Cloudflare Pages do cliente (OAuth manual do GitHub do cliente,
   fora do escopo de qualquer prompt).
5. Antes de apontar o domínio: checar se o registrador não deixou registros de **Domain Connect /
   quick-connect / website builder** ocupando a zona (ver § Pré-requisitos de DNS antes do Custom
   Domain) — desconectar o serviço no registrador e limpar os registros conflitantes primeiro. Só
   então apontar o domínio raiz (ou `www.`) do cliente para o projeto Pages, na mesma zona Cloudflare
   que serve `app.<cliente>` (produto QiON).
6. Criar a **Redirect Rule** de canonicalização `www.<cliente>` → **301** para o domínio raiz (ou o
   inverso, conforme o domínio canônico escolhido no item 2).
7. Validar com `pnpm run verify` local e conferir que rotas fora de `/` retornam o `NotFound` da
   aplicação (não o 404 nativo do Cloudflare Pages).
